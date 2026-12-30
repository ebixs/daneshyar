"""
ورود با رمز و دسترسی‌ها (فاز ۱۴، D-84).

نقش‌ها (D-40 + D-84):
  کارشناس    همه‌ی پرونده‌ها را می‌بیند؛ فقط پرونده‌هایی را تغییر می‌دهد که کارشناس جذب
             یا کارشناس ستادی‌شان است.
  مالی       همه را می‌بیند؛ «تأیید مالی» پرونده/کنسلی و ثبت قرارداد و اقساط.
  مدیر       همه را می‌بیند و تغییر می‌دهد؛ «تأیید مدیر»؛ تنظیمات (نمایندگی، فهرست مدارک).
  دسترسی_کل  همه‌چیز، به‌علاوه‌ی مدیریت کاربران و پشتیبان‌گیری.

توکن: امضای HMAC-SHA256 روی {uid, exp} (بدون کتابخانه‌ی جانبی)، اعتبار ۱۲ ساعت.
کلید امضا: متغیر SECRET_KEY، وگرنه فایل `.secret_key` کنار backend (خودکار ساخته
می‌شود و در .gitignore است).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from contextvars import ContextVar
from pathlib import Path
from typing import Optional

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from . import models
from .database import get_db

ROLES = ("کارشناس", "مالی", "مدیر", "دسترسی_کل", "مهندس_ناظر")  # D-128: کارشناس ستادی نقش نیست؛ D-185: + مهندس ناظر (فقط خواندنی)
READONLY_ROLES = ("مهندس_ناظر",)  # D-185/D-186: به اندازه‌ی «مدیر» می‌بیند، هیچ تغییری نمی‌دهد
READONLY_AS = "مدیر"  # D-186: دامنه‌ی دیدنِ مهندس ناظر = دامنه‌ی مدیر (نه دسترسی کل)
READONLY_ALLOWED = ("/auth/change-password",)  # تنها نوشتنِ مجاز: رمز خودش
READONLY_MSG = "نقش «مهندس ناظر» فقط خواندنی است؛ هیچ تغییری در سامانه مجاز نیست"


def is_readonly(user) -> bool:
    return user is not None and getattr(user, "role", None) in READONLY_ROLES


ADMIN_ROLES = ("مدیر", "دسترسی_کل")  # همه‌ی پرونده‌ها را تغییر می‌دهند
TOKEN_TTL_SECONDS = 12 * 3600

current_user_id: ContextVar[Optional[int]] = ContextVar("current_user_id", default=None)


def _secret() -> bytes:
    env = os.getenv("SECRET_KEY")
    if env:
        return env.encode()
    path = Path(__file__).resolve().parents[1] / ".secret_key"
    if not path.exists():
        path.write_text(secrets.token_hex(32))
    return path.read_text().strip().encode()


_SECRET = _secret()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def make_token(user_id: int, ttl: int = TOKEN_TTL_SECONDS) -> str:
    body = _b64(json.dumps({"uid": user_id, "exp": int(time.time()) + ttl}).encode())
    sig = _b64(hmac.new(_SECRET, body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def read_token(token: str) -> Optional[int]:
    try:
        body, sig = token.split(".")
        expected = _b64(hmac.new(_SECRET, body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected):
            return None
        data = json.loads(_unb64(body))
        if data["exp"] < time.time():
            return None
        return int(data["uid"])
    except (ValueError, KeyError, json.JSONDecodeError):
        return None


# ---------------------------------------------------------------- محدودیت تلاش ناموفق

_FAILS: dict[str, list[float]] = {}
MAX_FAILS, LOCK_SECONDS = 5, 300


def login_locked(username: str) -> bool:
    recent = [t for t in _FAILS.get(username, []) if time.time() - t < LOCK_SECONDS]
    _FAILS[username] = recent
    return len(recent) >= MAX_FAILS


def login_failed(username: str) -> None:
    _FAILS.setdefault(username, []).append(time.time())


def login_ok(username: str) -> None:
    _FAILS.pop(username, None)


# ---------------------------------------------------------------- وابستگی‌ها

async def require_user(request: Request, db: Session = Depends(get_db)) -> models.User:
    # async عمداً: contextvar باید در context خود درخواست ست شود تا endpoint های sync
    # (که در threadpool با کپی همین context اجرا می‌شوند) کاربر را ببینند.
    header = request.headers.get("Authorization", "")
    token = header[7:] if header.startswith("Bearer ") else request.query_params.get("token", "")
    uid = read_token(token) if token else None
    from starlette.concurrency import run_in_threadpool  # D-178: کار دیتابیس روی event loop نه
    user = await run_in_threadpool(db.get, models.User, uid) if uid else None
    if not user or not user.active:
        raise HTTPException(401, "ابتدا وارد سامانه شوید", headers={"WWW-Authenticate": "Bearer"})
    # D-185: مهندس ناظر — هر درخواستِ تغییر (POST/PUT/PATCH/DELETE) همین‌جا رد می‌شود
    if user.role in READONLY_ROLES and request.method not in ("GET", "HEAD", "OPTIONS") \
            and not request.url.path.endswith(READONLY_ALLOWED):
        raise HTTPException(403, READONLY_MSG)
    current_user_id.set(user.id)
    request.state.user = user
    return user


# ---------------------------------------------------------------- D-117: دسترسی هر کاربر
# پیش‌فرض هر دسترسی از روی نقش؛ «دسترسی کل» برای هر کاربر می‌تواند جدا روشن/خاموش کند (User.permissions).
# مدیریت کاربران، پشتیبان، ورود از اکسل و حذف کامل همیشه فقط دسترسی کل/مالک است و قابل واگذاری نیست.
PERM_DEFS = [
    # D-127: کارشناس جذب و ستادی به‌طور پیش‌فرض فقط دانشجوهای خودشان را می‌بینند
    ("view_all", "دیدن همه‌ی پرونده‌ها، لیست‌های سنجش، کنسلی/راکد و گزارش‌ها (نه فقط دانشجوهای خودش)", ("مالی", "مدیر")),
    ("edit_own_cases", "تغییر پرونده‌ی دانشجوهای خودش (ثبت، ویرایش، مدارک، اطلاعات فردی، سنجش؛ کارشناس ستادی: کارشناس جذب هم)", ("کارشناس", "مدیر")),
    ("edit_all_cases", "تغییر همه‌ی پرونده‌ها (نه فقط دانشجوهای خودش)", ("مدیر",)),
    ("finance", "قرارداد و اقساط همه‌ی پرونده‌ها + تأیید مالی", ("مالی",)),
    ("approve_manager", "تأیید مدیر (پرونده و کنسلی)", ("مدیر",)),
    ("withdraw_decide", "تأیید کنسلی/راکد و برگشت از آن‌ها (و برگشت فارغ‌التحصیلِ اشتباهی به خدمات)", ("مدیر",)),
    ("wosool", "وصول مطالبات (پردازش، خروجی، داشبورد)", ("مالی", "مدیر")),
    ("settings", "تنظیمات: دانشگاه‌ها، نمایندگی‌ها، فهرست مدارک، منابع اطلاعیه", ("مدیر",)),
    ("audit", "دیدن گزارش فعالیت کاربران", ("مدیر",)),
    ("archive_view", "دیدن بایگانی و داده‌های قبلی", ("مدیر",)),
    ("sanjesh_delete_list", "حذف کل یک لیست سنجش", ("مدیر",)),
    ("feedback_manage", "دیدن و پاسخ به گزارش‌های اشکال همه", ("مدیر",)),
]
PERM_KEYS = [k for k, _, _ in PERM_DEFS]


def role_default(role: str, key: str) -> bool:
    if role == "دسترسی_کل":
        return True
    return any(k == key and role in roles for k, _, roles in PERM_DEFS)


def can(user, key: str) -> bool:
    if user is None:
        return False
    if user.role == "دسترسی_کل":
        return True
    ov = (user.permissions or {}).get(key) if isinstance(user.permissions, dict) else None
    role = READONLY_AS if user.role in READONLY_ROLES else user.role  # D-186: ناظر = دیدنِ مدیر؛ تغییر را require_user رد می‌کند
    return bool(ov) if ov is not None else role_default(role, key)


def effective_perms(user) -> dict:
    return {k: can(user, k) for k in PERM_KEYS}


def require_perm(key: str):
    label = next((l for k, l, _ in PERM_DEFS if k == key), key)

    def dep(user: models.User = Depends(require_user)) -> models.User:
        if not can(user, key):
            raise HTTPException(403, f"این کار برای شما فعال نیست ({label}); دسترسی کل می‌تواند از «تنظیمات ← کاربران» فعالش کند")
        return user
    return dep


def require_roles(*roles: str):
    def dep(request: Request, user: models.User = Depends(require_user)) -> models.User:
        if user.role in READONLY_ROLES and request.method in _READ and READONLY_AS in roles:  # D-186: هرجا مدیر می‌بیند
            return user
        if user.role not in roles and user.role != "دسترسی_کل":
            raise HTTPException(403, f"این کار فقط برای نقش {' / '.join(roles)} مجاز است")
        return user
    return dep


def require_owner(user: models.User = Depends(require_user)) -> models.User:
    """D-94: فقط مالک سامانه (راه‌اندازِ اول)، نه هر «دسترسی کل»."""
    if not user.is_owner:
        raise HTTPException(403, "این کار فقط برای مالک سامانه مجاز است")
    return user


def ensure_owner(db) -> None:
    """دیتابیس قدیمی: مالک = کسی که سامانه را راه‌اندازی کرد (SYSTEM_SETUP)، وگرنه اولین «دسترسی کل»."""
    if db.query(models.User).filter(models.User.is_owner.is_(True)).first():
        return
    setup = db.query(models.AuditLog).filter_by(action="SYSTEM_SETUP").order_by(models.AuditLog.id).first()
    owner = db.get(models.User, setup.entity_id) if setup else None
    if owner is None or owner.deleted_at is not None:
        owner = (db.query(models.User).filter(models.User.role == "دسترسی_کل", models.User.deleted_at.is_(None))
                 .order_by(models.User.id).first())
    if owner is not None:
        owner.is_owner = True
        db.commit()


# ---------------------------------------------------------------- D-127: دامنه‌ی هر کاربر
# «دانشجوهای خودش» = کارشناس جذب یا کارشناس ستادیِ پرونده است، یا دانشگاهِ پرونده/ردیف سنجش در فهرست
# دانشگاه‌هایی است که در «تنظیمات ← کاربران» به او سپرده شده (کارشناس ستادیِ آن دانشگاه‌ها).

def _ukey(name) -> str:
    from .services import uni_key
    return uni_key(name or "")


def current_user_obj(db):
    """کاربرِ همین درخواست (از current_user_id) یا None."""
    uid = current_user_id.get()
    return db.get(models.User, uid) if uid else None


def user_uni_keys(user) -> set:
    """D-128: دانشگاه‌هایی که در «تنظیمات ← دانشگاه‌ها» این کارشناس، کارشناس ستادیِ آن‌هاست."""
    from sqlalchemy.orm import object_session
    db = object_session(user)
    if db is None or not getattr(user, "id", None):
        return set()
    U = models.University  # D-138: کارشناس ستادی اول، دوم یا سوم
    return {_ukey(n) for (n,) in db.query(U.name).filter(
        (U.staff_officer_id == user.id) | (U.staff_officer2_id == user.id) | (U.staff_officer3_id == user.id))}


def case_uni_keys(case) -> set:
    keys = {_ukey(sp.accepted_university) for sp in (case.service_periods or []) if sp.accepted_university}
    from .services import SCHOOL_LEVELS, SCHOOLS_NAME
    if case.level in SCHOOL_LEVELS:  # D-139: دیپلم و مهارت زیر «مدارس»
        keys.add(_ukey(SCHOOLS_NAME))
    from sqlalchemy.orm import object_session
    db = object_session(case)
    if db is not None and case.id:
        for uni, acc in db.query(models.SanjeshEntry.university, models.SanjeshEntry.accepted_university).filter(
                models.SanjeshEntry.case_id == case.id):
            keys |= {_ukey(x) for x in (uni, acc) if x}
    return keys - {""}


def in_scope(user, case) -> bool:
    if user is None or case is None:
        return False
    if user.id in (case.advisor_id, case.staff_officer_id):
        return True
    mine = user_uni_keys(user)
    return bool(mine and (mine & case_uni_keys(case)))


def entry_in_scope(user, entry) -> bool:
    if user is None or entry is None:
        return False
    if entry.advisor_id == user.id:
        return True
    if entry.case_id and entry.case is not None and in_scope(user, entry.case):
        return True
    mine = user_uni_keys(user)
    return bool(mine and mine & {_ukey(x) for x in (entry.university, entry.accepted_university) if x})


def can_view_case(user, case) -> bool:
    return can(user, "view_all") or can(user, "edit_all_cases") or in_scope(user, case)


def can_view_entry(user, entry) -> bool:
    return can(user, "view_all") or can(user, "edit_all_cases") or entry_in_scope(user, entry)


def can_edit_entry(user, entry) -> bool:
    """ردیف سنجش: مثل قبل برای کسانی که همه را می‌بینند؛ بقیه فقط ردیف‌های خودشان."""
    return can(user, "view_all") or can(user, "edit_all_cases") or (can(user, "edit_own_cases") and entry_in_scope(user, entry))


def assert_can_view(user, case) -> None:
    if not can_view_case(user, case):
        raise HTTPException(403, "این پرونده مال کارشناس دیگری است؛ اگر لازم است، دسترسی کل از «تنظیمات ← کاربران» دسترسی بدهد")


def can_edit_case(user: models.User, case: models.Case, area: str = "") -> bool:
    if can(user, "edit_all_cases"):
        return True
    if area == "finance" and can(user, "finance"):
        return True
    return can(user, "edit_own_cases") and in_scope(user, case)


def assert_can_edit(user: models.User, case: models.Case, area: str = "") -> None:
    if not can_edit_case(user, case, area):
        raise HTTPException(
            403,
            "فقط کارشناس جذب یا کارشناس ستادیِ این پرونده (و مدیر) می‌تواند آن را تغییر دهد",
        )


_READ = {"GET", "HEAD", "OPTIONS"}


def case_guard(request: Request, user: models.User = Depends(require_user), db: Session = Depends(get_db)) -> None:
    """برای همه‌ی مسیرهای /cases/{case_id}/... و /service-periods/{id}/...: تغییر فقط با دسترسی."""
    path = request.url.path
    if request.method not in _READ and path.endswith(("/approve-finance", "/approve-manager")):
        return  # نقشِ تأییدکننده داخل خود endpoint بررسی می‌شود
    case = None
    if "case_id" in request.path_params:
        case = db.get(models.Case, int(request.path_params["case_id"]))
    elif "service_period_id" in request.path_params:
        sp = db.get(models.ServicePeriod, int(request.path_params["service_period_id"]))
        case = sp.case if sp is not None and hasattr(sp, "case") else (db.get(models.Case, sp.case_id) if sp else None)
    if case is None:
        return  # 404 را خود endpoint می‌دهد
    if request.method in _READ:
        assert_can_view(user, case)  # D-127
        return
    area = "finance" if "/contracts" in path else ""
    assert_can_edit(user, case, area)


def manager_writes(request: Request, user: models.User = Depends(require_user)) -> None:
    """تنظیمات (نمایندگی، فهرست مدارک، منبع اطلاعیه): دیدن برای همه، تغییر فقط مدیر/دسترسی‌کل."""
    if request.method not in _READ and not can(user, "settings"):
        raise HTTPException(403, "تغییر تنظیمات فقط برای مدیر یا دسترسی کل مجاز است")


# D-113: جدول دسترسی‌ها — همان قانون‌هایی که بالا و در routerها اجرا می‌شود، برای نمایش به کاربران.
# مقدار هر نقش: "yes" | "own" (فقط دانشجوهایی که کارشناس جذب یا ستادی‌شان است، یا دانشگاهشان به او سپرده شده — D-127) | "request" (درخواست، با تأیید مدیر) | "no"
ROLES_ORDER = ("کارشناس", "مالی", "مدیر", "دسترسی_کل")
PERMISSIONS = [
    ("پرونده‌ها و سنجش", [
        ("دیدن همه‌ی پرونده‌ها، لیست سنجش و پروفایل‌ها", "own", "yes", "yes", "yes"),
        ("ثبت‌نام جدید و تشکیل پرونده", "yes", "yes", "yes", "yes"),
        ("ویرایش اطلاعات فردی، دوره‌ی خدمت، ترم، کارشناس جذب و فارغ‌التحصیلی", "own", "no", "yes", "yes"),
        ("ثبت و ویرایش ردیف سنجش، نتیجه و انتقال به خدمات", "own", "yes", "yes", "yes"),
        ("حذف کل یک لیست سنجش", "no", "no", "yes", "yes"),
    ]),
    ("مدارک و فایل‌ها", [
        ("بارگذاری مدارک، عکس، قرارداد امضاشده، فرم ثبت‌نام، تعهدنامه و مدرک فارغ‌التحصیلی؛ حذف فایل اشتباه", "own", "no", "yes", "yes"),
        ("دیدن و دانلود فایل‌های دانشجو", "own", "yes", "yes", "yes"),
        ("ساخت فرم ثبت‌نام و تعهدنامه مدارک (Word)", "own", "no", "yes", "yes"),
        ("«باز کردن» مستقیم فایل با Word/Excel (فقط روی کامپیوتر سرور)", "yes", "yes", "yes", "yes"),
    ]),
    ("مالی و قرارداد", [
        ("ثبت قرارداد، اقساط و ساخت فایل قرارداد", "own", "yes", "yes", "yes"),
        ("تأیید مالی پرونده", "no", "yes", "no", "yes"),
        ("تأیید مدیر پرونده", "no", "no", "yes", "yes"),
        ("وصول مطالبات: پردازش اکسل، خروجی و داشبورد", "no", "yes", "yes", "yes"),
    ]),
    ("کنسلی و راکد", [
        ("دیدن صفحه‌های کنسلی و راکد", "own", "yes", "yes", "yes"),
        ("درخواست کنسلی / انصراف / راکد", "request", "request", "yes", "yes"),
        ("تأیید درخواست و برگشت به خدمات یا سنجش", "no", "no", "yes", "yes"),
    ]),
    ("مدیریت سامانه", [
        ("گزارش و خروجی اکسل", "own", "yes", "yes", "yes"),
        ("فرستادن گزارش اشکال / پیشنهاد", "yes", "yes", "yes", "yes"),
        ("دیدن و رسیدگی به گزارش‌های همه‌ی کاربران", "no", "no", "yes", "yes"),
        ("تنظیمات: دانشگاه‌ها، نمایندگی‌ها، فهرست مدارک، مهر و امضا", "no", "no", "yes", "yes"),
        ("گزارش فعالیت (چه کسی چه کرد)", "no", "no", "yes", "yes"),
        ("بایگانی و داده‌های قبلی (دیدن)", "no", "no", "yes", "yes"),
        ("ورود از اکسل، بارگذاری در بایگانی، اتصال پوشه‌های قدیمی", "no", "no", "no", "yes"),
        ("ساخت، ویرایش و حذف کاربران", "no", "no", "no", "yes"),
        ("پشتیبان‌گیری", "no", "no", "no", "yes"),
        ("حذف کامل دانشجو از سامانه", "no", "no", "no", "owner"),
    ]),
]

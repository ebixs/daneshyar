"""ورود، خروج و راه‌اندازی اولیه (D-84)."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import auth, models, schemas, services
from ..database import get_db
from ..security import PasswordTooLong, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginIn(BaseModel):
    username: str
    password: str


class SetupIn(BaseModel):
    full_name: str = Field(min_length=2)
    username: str = Field(min_length=2)
    password: str = Field(min_length=6, max_length=72)


class ChangePasswordIn(BaseModel):
    old_password: str
    new_password: str = Field(min_length=6, max_length=72)


def _session(user: models.User) -> dict:
    return {"token": auth.make_token(user.id), "user": schemas.UserOut.model_validate(user, from_attributes=True)}


@router.get("/status")
def status(db: Session = Depends(get_db)):
    """اولین اجرا: اگر هیچ کاربری نیست، صفحه‌ی «راه‌اندازی» نشان داده می‌شود."""
    return {"needs_setup": db.query(models.User).count() == 0}


@router.post("/setup")
def setup(payload: SetupIn, db: Session = Depends(get_db)):
    """فقط وقتی هیچ کاربری نیست: اولین کاربر با نقش «دسترسی کل» ساخته می‌شود."""
    if db.query(models.User).count():
        raise HTTPException(409, "سامانه قبلاً راه‌اندازی شده است؛ وارد شوید")
    try:
        pw = hash_password(payload.password)
    except PasswordTooLong as e:
        raise HTTPException(422, str(e))
    user = models.User(full_name=payload.full_name, username=payload.username, role="دسترسی_کل", password_hash=pw, is_owner=True)
    db.add(user)
    db.flush()
    auth.current_user_id.set(user.id)
    services.log_action(db, user_id=user.id, entity_type="users", entity_id=user.id, action="SYSTEM_SETUP")
    db.commit()
    db.refresh(user)
    return _session(user)


@router.post("/login")
def login(payload: LoginIn, db: Session = Depends(get_db)):
    username = payload.username.strip()
    if auth.login_locked(username):
        raise HTTPException(429, "چند بار رمز اشتباه وارد شد؛ ۵ دقیقه‌ی دیگر دوباره امتحان کنید")
    user = db.query(models.User).filter_by(username=username).first()
    if not user or not verify_password(payload.password, user.password_hash):
        auth.login_failed(username)
        raise HTTPException(401, "نام کاربری یا رمز عبور اشتباه است")
    if not user.active:
        raise HTTPException(403, "این کاربر غیرفعال شده است؛ با مدیر سامانه تماس بگیرید")
    auth.login_ok(username)
    auth.current_user_id.set(user.id)
    services.log_action(db, user_id=user.id, entity_type="users", entity_id=user.id, action="LOGIN")
    db.commit()
    return _session(user)


@router.get("/me", response_model=schemas.UserOut)
def me(user: models.User = Depends(auth.require_user)):
    return user


@router.post("/change-password")
def change_password(payload: ChangePasswordIn, user: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    if not verify_password(payload.old_password, user.password_hash):
        raise HTTPException(400, "رمز فعلی درست نیست")
    try:
        user.password_hash = hash_password(payload.new_password)
    except PasswordTooLong as e:
        raise HTTPException(422, str(e))
    services.log_action(db, user_id=user.id, entity_type="users", entity_id=user.id, action="PASSWORD_CHANGED")
    db.commit()
    return {"ok": True}


# D-117: ردیف‌های جدول ← کلید دسترسی (برای ستون «دسترسی من» با تنظیمات خاص هر کاربر)
_ROW_KEY = {
    "ویرایش اطلاعات فردی، دوره‌ی خدمت، ترم، کارشناس جذب و فارغ‌التحصیلی": "edit",
    "دیدن همه‌ی پرونده‌ها، لیست سنجش و پروفایل‌ها": "view", "دیدن و دانلود فایل‌های دانشجو": "view",
    "دیدن صفحه‌های کنسلی و راکد": "view", "گزارش و خروجی اکسل": "view", "بارگذاری مدارک، عکس، قرارداد امضاشده، فرم ثبت‌نام، تعهدنامه و مدرک فارغ‌التحصیلی؛ حذف فایل اشتباه": "edit",
    "ساخت فرم ثبت‌نام و تعهدنامه مدارک (Word)": "edit", "ثبت قرارداد، اقساط و ساخت فایل قرارداد": "contract", "تأیید مالی پرونده": "finance",
    "تأیید مدیر پرونده": "approve_manager", "وصول مطالبات: پردازش اکسل، خروجی و داشبورد": "wosool",
    "تأیید درخواست و برگشت به خدمات یا سنجش": "withdraw_decide", "حذف کل یک لیست سنجش": "sanjesh_delete_list",
    "تنظیمات: دانشگاه‌ها، نمایندگی‌ها، فهرست مدارک، مهر و امضا": "settings", "گزارش فعالیت (چه کسی چه کرد)": "audit",
    "بایگانی و داده‌های قبلی (دیدن)": "archive_view", "دیدن و رسیدگی به گزارش‌های همه‌ی کاربران": "feedback_manage",
}


def _mine(me, label, role_value):
    k = _ROW_KEY.get(label)
    if auth.is_readonly(me):  # D-186: فقط آنچه مدیر «می‌بیند»؛ هیچ تغییری
        seeing = k == "view" or label.startswith("دیدن") or "(دیدن)" in label or k in ("audit", "archive_view")
        return ("yes" if auth.can(me, k) or k == "view" else "no") if seeing else "no"
    if me.role == "دسترسی_کل" or not k:
        return role_value
    if k == "view":  # D-127
        return "yes" if (auth.can(me, "view_all") or auth.can(me, "edit_all_cases")) else "own"
    if k in ("edit", "contract"):
        if auth.can(me, "edit_all_cases") or (k == "contract" and auth.can(me, "finance")):
            return "yes"
        return "own" if auth.can(me, "edit_own_cases") else "no"
    return "yes" if auth.can(me, k) else "no"


@router.get("/permissions")
def permissions(me: models.User = Depends(auth.require_user)):
    """D-113: جدول دسترسی هر نقش (برای «دسترسی‌های من» و تنظیمات)؛ D-117: «mine» = دسترسی واقعی همین کاربر."""
    return {"roles": list(auth.ROLES_ORDER), "my_role": me.role, "is_owner": bool(me.is_owner),
            "groups": [{"title": t, "rows": [{"label": r[0], "values": dict(zip(auth.ROLES_ORDER, r[1:])),
                                              "mine": _mine(me, r[0], dict(zip(auth.ROLES_ORDER, r[1:])).get(me.role, "no"))} for r in rows]}
                       for t, rows in auth.PERMISSIONS]}

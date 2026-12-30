"""
D-197: اکسل «سامانه دانشیار» — آینه‌ی یک‌طرفه‌ی سامانه.

اکسل‌های قبلی موسسه فقط برای ورود داده‌ی اولیه بودند؛ از این به بعد مبنا سامانه است و اکسل فقط خروجی است:
- یک فایل: «<بایگانی>/_اکسل/سامانه دانشیار.xlsx» با شیت‌های
  «راهنما»، «خدمات»، «فارغ‌التحصیل‌ها»، یک شیت برای هر لیست سنجش، «کد داوطلبان»، «کنسلی و انصراف»، «راکد».
- هر commit که شخص، پرونده، دوره‌ی خدمت، ترم، مدرک، ردیف/لیست سنجش، کنسلی/راکد یا کاربر را عوض کند در صف
  `excel_outbox` می‌نشیند (رویداد SQLAlchemy). نخ پس‌زمینه چند ثانیه بعد **کل فایل را از روی سامانه از نو می‌سازد**؛
  پس اکسل همیشه دقیقاً همان سامانه است (نه جابه‌جا شدن ردیف‌ها، نه شیت تکراری، نه خواندن تغییر دستی).
- تغییر دستی در این فایل با بازسازی بعدی از بین می‌رود (در شیت «راهنما» نوشته شده).
- ذخیره‌ی امن (فایل موقت + جایگزینی)؛ هر روز پیش از اولین بازنویسی یک نسخه در «_اکسل/_پشتیبان» (۳۰ تای آخر).
  اگر فایل در Excel باز باشد، صف می‌ماند و بعد از بستن فایل نوشته می‌شود.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import event, text
from sqlalchemy.orm import Session

from . import models
from .config import FILES_ROOT, SETTINGS_DIR

EXCEL_DIR_NAME = "_اکسل"
BACKUP_DIR_NAME = "_پشتیبان"
MIRROR_NAME = "سامانه دانشیار.xlsx"
STATE_FILE = SETTINGS_DIR / "_اکسل_وضعیت.json"
ENABLED = os.getenv("EXCEL_WRITEBACK", "1") != "0"
_LOCK = threading.Lock()  # فقط یک نوشتن هم‌زمان
_WAKE = threading.Event()

LEVEL_TEXT = {"01": "دیپلم", "07": "مهارت", "02": "کاردانی", "03": "کارشناسی ناپیوسته", "04": "کارشناسی ارشد",
              "05": "کاردانی و کارشناسی", "06": "کارشناسی پیوسته"}
CASE_STATUS = {"SANJESH": "در سنجش", "ACTIVE": "در حال خدمت", "GRADUATED": "فارغ‌التحصیل", "CANCELLED": "کنسلی / انصراف",
               "DORMANT": "راکد"}
WATCHED = (models.Person, models.Case, models.ServicePeriod, models.TermRecord, models.SanjeshEntry, models.SanjeshPeriod,
           models.Withdrawal, models.Document, models.Graduation, models.Cancellation, models.User)


def excel_dir() -> Path:
    return FILES_ROOT / EXCEL_DIR_NAME


def mirror_path() -> Path:
    return excel_dir() / MIRROR_NAME


# ================================================================ ۱. صف تغییرها (رویداد commit)

def _collect(session: Session, flush_context=None) -> None:
    if session.info.get("no_excel"):
        return
    for obj in list(session.new) + list(session.dirty) + list(session.deleted):
        if isinstance(obj, WATCHED):
            bag = session.info.setdefault("excel_touch", {})
            kind = type(obj).__name__
            bag[kind] = bag.get(kind, 0) + 1


def _after_commit(session: Session) -> None:
    bag = session.info.pop("excel_touch", None)
    if not bag or session.info.get("no_excel"):
        return
    try:
        with session.get_bind().begin() as conn:
            conn.execute(text("INSERT INTO excel_outbox (payload, created_at, attempts) VALUES (:p, :t, 0)"),
                         {"p": json.dumps(bag, ensure_ascii=False), "t": datetime.now(timezone.utc)})
    except Exception:  # noqa: BLE001 — صف اکسل هیچ‌وقت نباید کار اصلی را خراب کند
        return
    _WAKE.set()


def _after_rollback(session: Session) -> None:
    session.info.pop("excel_touch", None)


def install_hooks(session_factory) -> None:
    event.listen(session_factory, "after_flush", _collect)
    event.listen(session_factory, "after_commit", _after_commit)
    event.listen(session_factory, "after_soft_rollback", lambda s, prev: _after_rollback(s))


# ================================================================ ۲. ساختن فایل از روی سامانه

def _phone(p) -> str:
    return (p.phone_mobile or p.phone_landline or "") if p else ""


def _advisor(case) -> str:
    if case.advisor is not None:
        return case.advisor.full_name
    return case.agency.name if case.agency is not None else ""


def _latest_sp(case):
    return max(case.service_periods, key=lambda s: s.id) if case.service_periods else None


def _code(case) -> str:
    return case.institute_code or case.agency_code or ""


def _sheet_name(title: str, used: set) -> str:
    base = re.sub(r"[\\/*?:\[\]]", " ", " ".join(str(title or "").split()))[:31].strip() or "شیت"
    name, n = base, 2
    while name in used:
        suffix = f" ({n})"
        name = base[:31 - len(suffix)] + suffix
        n += 1
    used.add(name)
    return name


def _students(cases) -> list[list]:
    rows = []
    for c in cases:
        p, sp = c.person, _latest_sp(c)
        terms = "، ".join(t.term_label for t in (sp.term_records if sp else []) if t.unit_selection_status == "انجام‌شد")
        rows.append([f"{p.first_name or ''} {p.last_name or ''}".strip(), p.first_name, p.last_name, _code(c), p.national_id,
                     sp.university_student_id if sp else None, p.birth_date, _phone(p),
                     sp.accepted_university if sp else None, sp.entry_year if sp else None, sp.entry_term if sp else None,
                     LEVEL_TEXT.get(sp.level if sp else c.level, c.level), LEVEL_TEXT.get(c.level, c.level),
                     sp.major if sp else None,
                     sp.education_system if sp and sp.education_system not in (None, "ندارد") else None,
                     _advisor(c), c.staff_officer.full_name if c.staff_officer else None,
                     sp.status if sp else CASE_STATUS.get(c.status), terms or None])
    rows.sort(key=lambda r: (str(r[9] or ""), r[10] or "", r[0]))
    return rows


STUDENT_HEAD = ["نام و نام خانوادگی", "اسم", "فامیل", "کد موسسه", "کد ملی", "شماره دانشجویی", "تاریخ تولد", "شماره تماس",
                "دانشگاه", "سال ورود", "ورودی", "مقطع دوره", "مقطع قرارداد", "رشته", "نظام آموزشی", "کارشناس",
                "کارشناس ستادی", "وضعیت دوره", "ترم‌های انتخاب واحدشده"]
SANJESH_HEAD = ["نام و نام خانوادگی", "کد ملی", "کد موسسه", "شماره تماس", "شماره شناسنامه", "سال تولد", "مقطع",
                "نظام آموزشی", "رشته", "دانشگاه (قبولی / انتخابی)", "نتیجه", "شماره پرونده سنجش", "شماره پیگیری سنجش",
                "ثبت‌نام", "کارشناس", "منتقل به خدمات", "وضعیت پرونده"]
REG = {"انجام_شد": "انجام شد", "کنسل_کرده": "کنسل کرده", "در_انتظار": "در انتظار"}


def _sanjesh(db: Session, period) -> list[list]:
    from . import services
    rows = []
    for e in sorted((x for x in period.entries if not x.withdrawn_id), key=lambda x: x.id):
        case = e.case if e.case_id else None
        person = e.person if e.person_id else (case.person if case else None)
        sides = services.sanjesh_sides(e)
        ids = {"ak": (e.file_no_ak, e.tracking_no_ak), "pv": (e.file_no_pv, e.tracking_no_pv)}
        for s in sides:
            fno, tno = ids.get(s["side"], (e.file_no, e.tracking_no))
            system = s["system"] if s["system"] not in (None, "ندارد", "همین ثبت‌نام") else None
            result = " / ".join(x for x in (s["result"], s["result2"]) if x) or None
            rows.append([e.full_name, e.national_id, _code(case) if case else None, e.phone,
                         e.id_number or (person.id_number if person else None), e.birth_year,
                         LEVEL_TEXT.get(s["level"] or e.level, e.level), system, "، ".join(s["majors"] or []) or None,
                         s["accepted_university"] or e.university, result, (fno or "").strip() or None,
                         (tno or "").strip() or None, "کنسل کرده (رفت به سنجش بعدی)" if e.moved_on else REG.get(e.registration_status, e.registration_status),
                         e.advisor.full_name if e.advisor else None, "بله" if e.transferred_period_id else None,
                         CASE_STATUS.get(case.status) if case else None])
    return rows


ARCHIVE_HEAD = ["کد داوطلب", "نام و نام خانوادگی", "کد ملی", "سال کد", "مقطع", "وضعیت پرونده", "کارشناس",
                "شناسنامه", "کارت ملی", "پایان خدمت", "مدرک تحصیلی", "عکس پرسنلی", "کدهای قبلی"]
ARCHIVE_DOCS = ["شناسنامه", "کارت ملی", "پایان خدمت / معافیت", "مدرک تحصیلی", "عکس پرسنلی"]


def _archive(cases) -> list[list]:
    rows = []
    for c in cases:
        code = _code(c)
        if not code:
            continue
        p = c.person
        have = {d.doc_type for d in c.documents if d.status in ("UPLOADED", "VERIFIED") and d.file_path}
        year = code[:4] if code[:4].isdigit() else None
        rows.append([code, f"{p.first_name or ''} {p.last_name or ''}".strip(), p.national_id, year,
                     LEVEL_TEXT.get(c.level, c.level), CASE_STATUS.get(c.status, c.status), _advisor(c),
                     *["دارد" if t in have else None for t in ARCHIVE_DOCS], "، ".join(c.previous_codes or []) or None])
    rows.sort(key=lambda r: r[0])
    return rows


SPACE_HEAD = ["نام و نام خانوادگی", "کد موسسه", "کد ملی", "مقطع", "رشته", "شماره تماس", "شماره شناسنامه", "سال تولد",
              "از لیست", "دلیل / توضیح", "تاریخ ثبت", "کارشناس"]


def _spaces(db: Session, space: str) -> list[list]:
    from .routers.withdrawals import _out
    status = "CANCELLED" if space == "cancel" else "DORMANT"
    rows, seen = [], set()
    for w in (db.query(models.Withdrawal).filter(models.Withdrawal.status == "APPROVED")
              .order_by(models.Withdrawal.id.desc()).all()):
        if (w.space or "cancel") != space or (w.case_id and w.case and w.case.status != status):
            continue
        key = w.person_id or w.full_name
        if key in seen:
            continue
        seen.add(key)
        i = _out(db, w)
        rows.append([i.get("full_name"), i.get("code"), i.get("national_id"), LEVEL_TEXT.get(i.get("level") or "") or i.get("level_text"),
                     i.get("major"), i.get("phone"), i.get("id_number"), i.get("birth_year"), i.get("from_list"),
                     i.get("reason"), i.get("withdraw_date"), i.get("advisor")])
    from .services import birth_year_of
    for c in db.query(models.Case).filter(models.Case.status == status).all():  # بدون درخواست ثبت‌شده (داده‌ی قدیمی)
        if c.person_id in seen:
            continue
        seen.add(c.person_id)
        p, sp = c.person, _latest_sp(c)
        old = db.query(models.Cancellation).filter_by(case_id=c.id).order_by(models.Cancellation.id.desc()).first()
        rows.append([f"{p.first_name or ''} {p.last_name or ''}".strip(), _code(c), p.national_id, LEVEL_TEXT.get(c.level, c.level),
                     sp.major if sp else None, _phone(p), p.id_number, birth_year_of(p.birth_date), "لیست خدمات",
                     old.cancel_reason if old else None, old.cancel_date if old else None, _advisor(c)])
    return rows


def build(db: Session):
    """کل کتاب کار از روی سامانه."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    from . import services
    head_font, head_fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="305496")
    wb = Workbook()
    used: set = set()
    counts = {}

    def sheet(title, header, rows):
        ws = wb.create_sheet(_sheet_name(title, used))
        ws.sheet_view.rightToLeft = True
        ws.append(["ردیف", *header])
        for i, r in enumerate(rows, 1):
            ws.append([i, *["" if v is None else v for v in r]])
        for c in ws[1]:
            c.font, c.fill = head_font, head_fill
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        for col in range(1, len(header) + 2):
            letter = get_column_letter(col)
            longest = max((len(str(ws.cell(r, col).value or "")) for r in range(1, min(ws.max_row, 400) + 1)), default=6)
            ws.column_dimensions[letter].width = min(max(longest + 2, 7), 45)
            for r in range(2, ws.max_row + 1):  # کد ملی و کدها متن بمانند (صفر اول نیفتد)
                v = ws.cell(r, col).value
                if isinstance(v, str) and v.isdigit():
                    ws.cell(r, col).number_format = "@"
        ws.freeze_panes = "B2"
        if rows:
            ws.auto_filter.ref = f"A1:{get_column_letter(len(header) + 1)}{ws.max_row}"
        counts[ws.title] = len(rows)
        return ws

    guide = wb.active
    guide.title = _sheet_name("راهنما", used)
    guide.sheet_view.rightToLeft = True

    cases = db.query(models.Case).filter(models.Case.person_id.isnot(None)).all()
    sheet("خدمات", STUDENT_HEAD, _students([c for c in cases if c.status == "ACTIVE"]))
    sheet("فارغ‌التحصیل‌ها", STUDENT_HEAD, _students([c for c in cases if c.status == "GRADUATED"]))
    periods = db.query(models.SanjeshPeriod).order_by(models.SanjeshPeriod.id.desc()).all()
    for per in periods:
        sheet(per.title, SANJESH_HEAD, _sanjesh(db, per))
    sheet("کد داوطلبان", ARCHIVE_HEAD, _archive(cases))
    sheet("کنسلی و انصراف", SPACE_HEAD, _spaces(db, "cancel"))
    sheet("راکد", SPACE_HEAD, _spaces(db, "dormant"))

    now = services.now_tehran()
    y, m, d = services.today_jalali()
    lines = [["اکسل «سامانه دانشیار»"],
             [f"آخرین بازسازی: {y:04d}/{m:02d}/{d:02d} ساعت {now:%H:%M}"],
             ["این فایل را خود سامانه از روی اطلاعات سامانه می‌سازد و بعد از هر تغییر در سامانه از نو می‌نویسد."],
             ["دستی در آن چیزی ننویسید: تغییر دستی با بازسازی بعدی پاک می‌شود. هر اصلاحی را در خود سامانه انجام دهید."],
             [], ["شیت", "تعداد ردیف"], *[[k, v] for k, v in counts.items()]]
    for r in lines:
        guide.append(r)
    guide["A1"].font = Font(bold=True, size=14)
    for c in guide[6]:
        c.font, c.fill = head_font, head_fill
    guide.column_dimensions["A"].width = 95
    guide.column_dimensions["B"].width = 14
    return wb, counts


# ================================================================ ۳. ذخیره و نخ پس‌زمینه

def _state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _save_state(st: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")


def mark_synced(paths) -> None:  # سازگاری با فراخوان‌های قدیمی؛ دیگر از اکسل چیزی خوانده نمی‌شود
    return None


def target_files() -> list[Path]:
    p = mirror_path()
    return [p] if p.is_file() else []


def _backup(path: Path) -> None:
    if not path.is_file():
        return
    bdir = excel_dir() / BACKUP_DIR_NAME
    bdir.mkdir(parents=True, exist_ok=True)
    from .services import today_jalali_str
    dest = bdir / f"{path.stem} {today_jalali_str().replace('/', '-')}{path.suffix}"
    if not dest.exists():
        shutil.copy2(path, dest)
    olds = sorted((p for p in bdir.iterdir() if p.stem.startswith(path.stem)), key=lambda p: p.stat().st_mtime)
    for p in olds[:-30]:
        p.unlink(missing_ok=True)


def _save(wb) -> None:
    """ذخیره‌ی امن: اول فایل موقت، بعد جایگزینی. اگر فایل در Excel باز است، PermissionError."""
    path = mirror_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    _backup(path)
    fd, tmp = tempfile.mkstemp(prefix="~$rd_", suffix=path.suffix, dir=str(path.parent))
    os.close(fd)
    try:
        wb.save(tmp)
        from .safe_replace import replace as _replace  # D-190: قفلِ لحظه‌ایِ ویندوز
        _replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def process(db_factory, pull: bool = False, force: bool = False) -> dict:
    """اگر تغییری در صف است (یا فایل نیست، یا force)، فایل از نو ساخته می‌شود. pull دیگر کاری نمی‌کند (D-197)."""
    rep = {"processed": 0, "written": [], "log": [], "error": None, "pulled": None, "sheets": None}
    with _LOCK:
        db = db_factory()
        db.info["no_excel"] = True
        try:
            ids = [i for (i,) in db.execute(text("SELECT id FROM excel_outbox WHERE done_at IS NULL ORDER BY id")).fetchall()]
            if ids or force or not mirror_path().is_file():
                wb, counts = build(db)
                _save(wb)  # PermissionError اگر فایل در Excel باز است → صف می‌ماند
                rep["written"].append(MIRROR_NAME)
                rep["sheets"] = counts
                rep["log"].append(f"«{MIRROR_NAME}» از نو ساخته شد: " + "، ".join(f"{k} {v}" for k, v in counts.items()))
            if ids:
                db.execute(text(f"UPDATE excel_outbox SET done_at = :t WHERE id IN ({','.join(str(int(i)) for i in ids)})"),
                           {"t": datetime.now(timezone.utc)})
                rep["processed"] = len(ids)
            db.commit()
            st = _state()
            st["_last_ok"] = time.time()
            st.pop("_error", None)
            _save_state(st)
        except PermissionError:
            db.rollback()
            rep["error"] = f"فایل «{MIRROR_NAME}» روی یکی از کامپیوترها باز است؛ بعد از بستن آن، خودکار به‌روز می‌شود."
        except Exception as e:  # noqa: BLE001
            db.rollback()
            rep["error"] = f"{type(e).__name__}: {e}"
        finally:
            if rep["error"]:
                st = _state()
                st["_error"] = rep["error"]
                st["_error_at"] = time.time()
                _save_state(st)
                try:
                    db.execute(text("UPDATE excel_outbox SET attempts = attempts + 1 WHERE done_at IS NULL"))
                    db.commit()
                except Exception:  # noqa: BLE001
                    db.rollback()
            db.close()
    return rep


def status(db: Session) -> dict:
    st = _state()
    pending = db.execute(text("SELECT COUNT(*) FROM excel_outbox WHERE done_at IS NULL")).scalar() or 0
    p = mirror_path()
    files = [{"name": p.name, "modified": datetime.fromtimestamp(p.stat().st_mtime, timezone.utc), "changed_outside": False}] \
        if p.is_file() else []
    return {"enabled": ENABLED, "folder": str(excel_dir()), "file": MIRROR_NAME, "files": files, "pending": pending,
            "last_ok": datetime.fromtimestamp(st["_last_ok"], timezone.utc) if st.get("_last_ok") else None,
            "error": st.get("_error"), "error_at": datetime.fromtimestamp(st["_error_at"], timezone.utc) if st.get("_error_at") else None}


def start_worker(db_factory) -> None:
    """نخ پس‌زمینه: چند ثانیه بعد از هر تغییر فایل را از نو می‌سازد؛ اگر فایل باز بود هر ۳۰ ثانیه دوباره."""
    if not ENABLED:
        return

    def loop():
        while True:
            woke = _WAKE.wait(timeout=30)
            _WAKE.clear()
            if woke:
                time.sleep(5)  # چند تغییر پشت سر هم یک‌جا نوشته شود
            try:
                process(db_factory)
            except Exception:  # noqa: BLE001
                pass

    threading.Thread(target=loop, name="excel-mirror", daemon=True).start()

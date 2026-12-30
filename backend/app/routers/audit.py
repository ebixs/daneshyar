"""گزارش فعالیت (audit_log) و پشتیبان‌گیری (D-84)."""
import shutil
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from .. import auth, models, services
from ..database import DATABASE_URL, engine, get_db

router = APIRouter(tags=["audit"])

ACTION_LABELS = {
    "SYSTEM_SETUP": "راه‌اندازی سامانه", "LOGIN": "ورود", "PASSWORD_CHANGED": "تغییر رمز",
    "PASSWORD_RESET_BY_ADMIN": "بازنشانی رمز", "USER_CREATED": "ساخت کاربر", "USER_UPDATED": "ویرایش کاربر",
    "CASE_CREATED": "تشکیل پرونده", "CASE_DELETED": "حذف پرونده‌ی اضافه (تکراری)", "DORMANT": "راکد شد", "RESTORED_FROM_DORMANT": "برگشت از راکد", "RESTORED_FROM_CANCEL": "برگشت از کنسلی", "WITHDRAW_REQUESTED": "درخواست کنسلی / راکد", "WITHDRAW_APPROVED": "تأیید کنسلی / راکد", "WITHDRAW_REJECTED": "رد درخواست کنسلی / راکد", "WITHDRAW_RESTORED": "برگشت به خدمات / سنجش", "UNIVERSITY_ADDED": "افزودن دانشگاه", "UNIVERSITY_UPDATED": "ویرایش دانشگاه", "UNIVERSITY_REMOVED": "حذف دانشگاه", "SANJESH_PERIOD_DELETED": "حذف لیست سنجش", "CASE_UPDATED": "ویرایش پرونده", "CODE_ASSIGNED": "صدور کد موسسه",
    "FOLDER_CREATED": "ساخت پوشه", "FOLDER_SET": "ثبت مسیر پوشه", "FINANCE_APPROVAL": "تأیید مالی",
    "MANAGER_APPROVAL": "تأیید مدیر", "FINANCE_APPROVAL_APPROVAL": "تأیید مالی کنسلی",
    "MANAGER_APPROVAL_APPROVAL": "تأیید مدیر کنسلی", "CONTRACT_CREATED": "ثبت قرارداد", "CONTRACT_DELETED": "حذف قرارداد و اقساط (اشتباه ثبت شده)", "CONTRACT_RESUME_CHANGED": "تغییر تاریخ ادامه‌ی اقساط بعد از تنفس",
    "DOCUMENT_UPLOADED": "بارگذاری مدرک", "DOCUMENT_STATUS_CHANGED": "تغییر وضعیت مدرک", "GRADUATED": "فارغ‌التحصیلی",
    "CANCELLED": "کنسلی", "SERVICE_PERIOD_STARTED": "شروع دوره‌ی خدمت", "TERM_UPDATED": "ثبت ترم",
    "PERSON_UPDATED": "ویرایش اطلاعات فردی", "NATIONAL_ID_SET": "ثبت کد ملی واقعی (به‌جای کد موقت)", "CODE_CORRECTED": "اصلاح کد موسسه‌ی اشتباه", "CONTRACT_NO_SYNCED": "شماره‌ی قرارداد با کد اصلاح‌شده یکی شد", "PEOPLE_MERGED": "ادغام دو ثبت تکراری یک نفر", "SANJESH_PERIODS_MERGED": "ادغام دو لیست سنجش تکراری", "SANJESH_CASE_FORMED": "تشکیل پرونده از لیست سنجش", "PERSON_FROM_SANJESH": "اطلاعات فردی از ردیف سنجش", "CONTRACT_CHANGED": "تغییر نوع قرارداد", "VERIFIED": "تأیید از روی مدرک اصلی", "SANJESH_CASE_CONTINUED": "ادامه با پرونده‌ی قبلی از لیست سنجش", "SERVICE_PERIOD_CLOSED": "بستن دوره‌ی خدمت با دلیل", "SERVICE_PERIOD_DELETED": "حذف دوره‌ی خدمت", "SANJESH_CASE_UNLINKED": "جدا کردن ردیف سنجش از پرونده‌ی شخص دیگر (کد تکراری)", "SANJESH_ENTRY_UPDATED": "ویرایش ردیف سنجش",
    "DOCUMENT_GENERATED": "تولید سند", "IMPORT": "ورود از اکسل",
    "USER_DELETED": "حذف کاربر", "STAFF_OFFICER_REMOVED": "برداشتن کارشناس ستادی", "PERSON_PURGED": "حذف کامل دانشجو",
    "TRANSFERRED_TO_SERVICES": "انتقال به لیست خدمات", "FOLDER_LINKED": "اتصال پوشه‌ی قدیمی",
    "DOCUMENTS_SCANNED": "شناسایی مدارک پوشه‌ها",
    "FILE_UPLOADED": "بارگذاری فایل", "FILE_DELETED": "حذف فایل اشتباه", "CASE_NOTE": "توضیح پرونده", "CASE_LETTER_ADDED": "افزودن عکس نامه", "SANJESH_NOTE": "توضیح ردیف سنجش", "SANJESH_MOVED_NEXT": "انتقال به سنجش بعدی", "SANJESH_MOVE_UNDONE": "لغو انتقال به سنجش بعدی", "WITHDRAW_LETTER_ADDED": "افزودن نامه‌ی کنسلی/راکد", "WITHDRAW_LETTER_DELETED": "حذف نامه‌ی کنسلی/راکد", "WITHDRAW_LETTER_ROTATED": "چرخاندن عکس نامه‌ی کنسلی/راکد", "DOCUMENT_FILE_DELETED": "حذف فایل مدرک", "GRADUATION_UNDONE": "برگشت از فارغ‌التحصیلی به خدمات", "GRADUATION_CERT_UPLOADED": "بارگذاری مدرک فارغ‌التحصیلی", "FILE_DOWNLOADED": "دیدن / دانلود فایل", "FILE_OPENED": "باز کردن فایل روی سرور",
    "FEEDBACK_SENT": "ارسال گزارش اشکال / پیشنهاد", "FEEDBACK_RESOLVED": "رسیدگی به گزارش کاربر",
    "SERVICE_PERIOD_UPDATED": "ویرایش دوره‌ی خدمت", "AGENCY_UPDATED": "ویرایش نمایندگی", "AGENCY_DELETED": "حذف نمایندگی",
    "WOSOOL_RUN": "پردازش وصول مطالبات", "WOSOOL_DOWNLOADED": "دانلود خروجی وصول", "WOSOOL_DELETED": "حذف پردازش وصول", "WOSOOL_DUES_REPORT": "گزارش سررسید از وصول", "WOSOOL_PERSON_UPDATED": "تغییر کارشناس / وضعیت / توضیح در وصول",
}


def _subject(db: Session, cache: dict, et: str, eid: int) -> Optional[dict]:
    """D-113: این کار روی پرونده‌ی چه کسی بود (نام دانشجو + کد موسسه) — برای گزارش فعالیت."""
    key = (et, eid)
    if key in cache:
        return cache[key]
    case = person = None
    try:
        if et == "cases":
            case = db.get(models.Case, eid)
        elif et in ("documents", "contracts", "service_periods", "graduations", "cancellations", "withdrawals"):
            M = {"documents": models.Document, "contracts": models.Contract, "service_periods": models.ServicePeriod,
                 "graduations": models.Graduation, "cancellations": models.Cancellation, "withdrawals": models.Withdrawal}[et]
            obj = db.get(M, eid)
            if obj is not None and getattr(obj, "case_id", None):
                case = db.get(models.Case, obj.case_id)
            elif obj is not None and getattr(obj, "person_id", None):
                person = db.get(models.Person, obj.person_id)
        elif et == "people":
            person = db.get(models.Person, eid)
        elif et == "sanjesh_entries":
            e = db.get(models.SanjeshEntry, eid)
            if e is not None:
                cache[key] = {"name": e.full_name, "code": None, "case_id": e.case_id}
                return cache[key]
    except Exception:
        case = person = None
    if case is not None:
        person = case.person
    out = None
    if person is not None:
        out = {"name": f"{person.first_name} {person.last_name}".strip(),
               "code": (case.institute_code or case.agency_code) if case is not None else None,
               "case_id": case.id if case is not None else None}
    cache[key] = out
    return out


def _rows(db: Session, q) -> list[dict]:
    users = {u.id: u.full_name for u in db.query(models.User).all()}
    cache: dict = {}
    out = []
    for r in q:
        out.append({
            "subject": _subject(db, cache, r.entity_type, r.entity_id),
            "id": r.id, "user_id": r.user_id, "user_name": users.get(r.user_id, "سیستم"),
            "entity_type": r.entity_type, "entity_id": r.entity_id, "action": r.action,
            "action_label": ACTION_LABELS.get(r.action, r.action), "detail": r.detail,
            "created_at": services.from_utc(r.created_at),
        })
    return out


def _filtered(db: Session, user_id, entity_type, action, date_from, date_to, case_id):
    A = models.AuditLog
    q = db.query(A)
    if user_id:
        q = q.filter(A.user_id == user_id)
    if entity_type:
        q = q.filter(A.entity_type == entity_type)
    if action:
        q = q.filter(A.action == action)
    # تاریخ شمسی «۱۴۰۵/۰۸/۰۳» (ساعت تهران)
    for val, op in ((date_from, "from"), (date_to, "to")):
        if not val:
            continue
        try:
            y, m, d = (int(x) for x in str(val).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")).split("/"))
            g = services.jalali_to_gregorian(y, m, d)
        except ValueError:
            raise HTTPException(422, "تاریخ نامعتبر؛ مثل ۱۴۰۵/۰۸/۰۳")
        start = datetime(*g) - timedelta(hours=3, minutes=30)
        q = q.filter(A.created_at >= start) if op == "from" else q.filter(A.created_at < start + timedelta(days=1))
    if case_id:
        case = db.get(models.Case, case_id)
        if case is not None:
            ids = lambda M: [i for (i,) in db.query(M.id).filter(M.case_id == case_id).all()]
            cond = (A.entity_type == "cases") & (A.entity_id == case_id)
            cond = cond | ((A.entity_type == "people") & (A.entity_id == case.person_id))
            for et, M in (("documents", models.Document), ("contracts", models.Contract), ("service_periods", models.ServicePeriod)):
                lst = ids(M)
                if lst:
                    cond = cond | ((A.entity_type == et) & (A.entity_id.in_(lst)))
            q = q.filter(cond)
    return q


@router.get("/audit.xlsx", dependencies=[Depends(auth.require_perm("audit"))])
def audit_xlsx(user_id: Optional[int] = None, action: Optional[str] = None, date_from: Optional[str] = None,
               date_to: Optional[str] = None, db: Session = Depends(get_db)):
    """D-113: خروجی اکسل گزارش فعالیت (حداکثر ۲۰٬۰۰۰ ردیف آخر با همان فیلترها)."""
    from .reports import _xlsx
    A = models.AuditLog
    rows = _rows(db, _filtered(db, user_id, None, action, date_from, date_to, None).order_by(A.id.desc()).limit(20000).all())
    data = []
    for r in rows:
        t = r["created_at"]  # ساعت تهران
        subj = r["subject"] or {}
        data.append([services.to_jalali_str(t) if t else "", t.strftime("%H:%M") if t else "",
                     r["user_name"], r["action_label"], subj.get("name") or "", subj.get("code") or "",
                     ", ".join(f"{k}: {v}" for k, v in (r["detail"] or {}).items()) if isinstance(r["detail"], dict) else str(r["detail"] or "")])
    return _xlsx("گزارش فعالیت", ["تاریخ", "ساعت", "کاربر", "کار", "دانشجو", "کد موسسه", "جزئیات"], data, [12, 7, 18, 24, 22, 14, 70])


@router.get("/audit", dependencies=[Depends(auth.require_perm("audit"))])
def list_audit(
    user_id: Optional[int] = None, entity_type: Optional[str] = None, action: Optional[str] = None,
    date_from: Optional[str] = None, date_to: Optional[str] = None, case_id: Optional[int] = None,
    page: int = 1, page_size: int = 50, db: Session = Depends(get_db),
):
    A = models.AuditLog
    q = _filtered(db, user_id, entity_type, action, date_from, date_to, case_id)
    total = q.count()
    rows = q.order_by(A.id.desc()).offset((max(page, 1) - 1) * page_size).limit(page_size).all()
    return {"items": _rows(db, rows), "total": total, "actions": ACTION_LABELS}


@router.get("/cases/{case_id}/history", dependencies=[Depends(auth.require_user)])
def case_history(case_id: int, db: Session = Depends(get_db)):
    """تاریخچه‌ی یک پرونده: خود پرونده + قرارداد، مدارک، دوره‌ها، فارغ‌التحصیلی و کنسلی‌اش."""
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    ids = lambda M: [i for (i,) in db.query(M.id).filter(M.case_id == case_id).all()]
    A = models.AuditLog
    pairs = [("cases", [case_id]), ("contracts", ids(models.Contract)), ("documents", ids(models.Document)),
             ("service_periods", ids(models.ServicePeriod)), ("graduations", ids(models.Graduation)),
             ("cancellations", ids(models.Cancellation)), ("people", [case.person_id])]
    cond = None
    for et, lst in pairs:
        if not lst:
            continue
        c = (A.entity_type == et) & (A.entity_id.in_(lst))
        cond = c if cond is None else (cond | c)
    rows = db.query(A).filter(cond).order_by(A.id.desc()).limit(300).all()
    return _rows(db, rows)


@router.get("/admin/backup", dependencies=[Depends(auth.require_roles("دسترسی_کل"))])
def backup():
    """پشتیبان کامل دیتابیس SQLite (یک فایل). برای PostgreSQL از pg_dump استفاده کنید."""
    stamp = services.today_jalali_str().replace("/", "-") + datetime.now().strftime("_%H%M")
    if DATABASE_URL.startswith("postgresql"):  # D-166
        from ..auto_backup import pg_dump_to
        dest = Path(tempfile.mkdtemp()) / f"daneshyar-backup-{stamp}.dump"
        try:
            pg_dump_to(dest)
        except RuntimeError as e:
            raise HTTPException(500, str(e))
        return FileResponse(dest, filename=dest.name, media_type="application/octet-stream")
    if not DATABASE_URL.startswith("sqlite"):
        raise HTTPException(400, "این نوع دیتابیس پشتیبان داخلی ندارد")
    dest = Path(tempfile.mkdtemp()) / f"daneshyar-backup-{stamp}.db"
    raw = engine.raw_connection()  # پشتیبان سازگار حتی وقتی سامانه در حال کار است
    try:
        import sqlite3

        target = sqlite3.connect(dest)
        raw.driver_connection.backup(target)
        target.close()
    finally:
        raw.close()
    return FileResponse(dest, filename=dest.name, media_type="application/octet-stream")



# ---------------------------------------------------------------- D-126: پشتیبان خودکار روزانه
@router.get("/admin/backup/auto", dependencies=[Depends(auth.require_roles("دسترسی_کل"))])
def auto_backup_status():
    from .. import auto_backup
    return auto_backup.status()


@router.post("/admin/backup/auto", dependencies=[Depends(auth.require_roles("دسترسی_کل"))])
def auto_backup_now():
    """همین حالا (در پس‌زمینه؛ بار اول با بایگانی بزرگ چند دقیقه طول می‌کشد)."""
    import threading

    from .. import auto_backup
    if auto_backup._LOCK.locked():
        raise HTTPException(409, "پشتیبان‌گیری همین حالا در حال انجام است")
    threading.Thread(target=auto_backup.run_backup, args=("دستی",), daemon=True).start()
    return {"started": True}

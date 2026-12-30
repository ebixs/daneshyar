from typing import Literal, Optional

from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import auth, models, schemas, services
from ..database import get_db

# D-132: ویرایش دوره‌ی خدمت (همه‌ی ستون‌ها، حتی وضعیت) فقط برای مدیر و دسترسی کل؛ کارشناس فقط دوره‌ی تازه باز می‌کند
period_admin = auth.require_roles("مدیر", "دسترسی_کل")

router = APIRouter(prefix="/cases/{case_id}/service-periods", tags=["service_periods"])

# D-161: دلیل بسته شدن دوره‌ی خدمت وقتی دوره‌ی تازه باز می‌شود (فقط فارغ‌التحصیلی نیست)
CLOSE_REASONS = ("فارغ‌التحصیل", "تغییر رشته", "تغییر دانشگاه", "تغییر قرارداد", "انصراف", "سایر")


def open_periods(db: Session, case_id: int, except_id: Optional[int] = None) -> list:
    q = db.query(models.ServicePeriod).filter_by(case_id=case_id, status="خدمات")
    return [sp for sp in q if sp.id != except_id]


def close_period(db: Session, case: models.Case, sp: models.ServicePeriod, reason: str, note: Optional[str], me) -> None:
    """D-161: دوره‌ی خدمتِ باز با دلیل بسته می‌شود. فارغ‌التحصیل ← مدرک ثبت می‌شود (بدون بستن کل پرونده، چون دوره‌ی
    تازه در همین پرونده باز می‌شود)؛ انصراف ← «انصراف»؛ بقیه ← «بسته‌شده» با دلیل."""
    from datetime import datetime, timezone
    if reason not in CLOSE_REASONS:
        raise HTTPException(422, "دلیل بستن دوره‌ی قبلی یکی از این‌هاست: " + "، ".join(CLOSE_REASONS))
    if reason == "سایر" and not (note or "").strip():
        raise HTTPException(422, "برای «سایر» توضیح بنویسید")
    old = sp.status
    sp.status = {"فارغ‌التحصیل": "فارغ‌التحصیل", "انصراف": "انصراف"}.get(reason, "بسته‌شده")
    sp.close_reason = reason + (f": {note.strip()}" if (note or "").strip() else "")
    sp.closed_at = datetime.now(timezone.utc)
    sp.row_version = (sp.row_version or 0) + 1
    if reason == "فارغ‌التحصیل":
        services.record_degree(db, case, sp)  # D-149
    services.log_action(db, user_id=getattr(me, "id", None), entity_type="service_periods", entity_id=sp.id,
                        action="SERVICE_PERIOD_CLOSED", detail={"status": f"{old} ← {sp.status}", "reason": sp.close_reason})


@router.post("", response_model=schemas.ServicePeriodOut)
def create_service_period(case_id: int, payload: schemas.ServicePeriodCreate, db: Session = Depends(get_db)):
    """
    D-63: هر دوره‌ی خدمت جدید (مثلاً کارشناسی بعد از کاردانیِ 05) یک ردیف
    جداست؛ دوره‌ی قبلی توسط endpoint فارغ‌التحصیلی (graduations) بسته می‌شود،
    نه اینجا.
    """
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")

    data = payload.model_dump()
    reason, note = data.pop("close_previous_reason", None), data.pop("close_previous_note", None)
    services.clean_responsibles(payload.level, data)  # D-139
    services.check_contract_covers(db, case, payload.level)  # D-112
    data["accepted_university"] = services.check_school_or_university(db, payload.level, data.get("accepted_university"))  # D-110/D-141
    opened = open_periods(db, case_id)
    if opened and not reason:
        raise HTTPException(409, "این پرونده دوره‌ی خدمتِ باز دارد؛ اول بگویید دوره‌ی قبلی به چه دلیلی بسته شود "
                                 "(فارغ‌التحصیل، تغییر رشته، تغییر دانشگاه، تغییر قرارداد، انصراف یا سایر)")
    me = auth.current_user_obj(db)
    for old_sp in opened:
        close_period(db, case, old_sp, reason, note, me)
    db.flush()
    # D-125: نظام آموزشی خالی ← نظام همان دانشگاه طرف قرارداد
    if (data.get("education_system") or "ندارد") == "ندارد":
        data["education_system"] = services.system_of_university(db, data["accepted_university"]) or data.get("education_system") or "ندارد"
    # D-125: پرونده‌ی «در سنجش» با باز شدن دوره‌ی خدمت وارد خدمات (فعال) می‌شود — همان قانون انتقال از سنجش (D-112)
    if case.status == "SANJESH":
        services.require_university_major(payload.level, data["accepted_university"], data.get("major"))
        case.status = "ACTIVE"
    sp = models.ServicePeriod(case_id=case_id, **data)
    db.add(sp)
    db.flush()
    db.refresh(case)
    services.assign_staff_officers(db, [case])  # D-127
    services.log_action(
        db, user_id=case.advisor_id, entity_type="service_periods", entity_id=sp.id,
        action="SERVICE_PERIOD_STARTED", detail={"level": payload.level, "year": payload.entry_year},
    )
    db.commit()
    db.refresh(sp)
    return sp


@router.get("", response_model=list[schemas.ServicePeriodOut])
def list_service_periods(case_id: int, db: Session = Depends(get_db)):
    """تاریخچه‌ی کامل دوره‌های خدمت این پرونده (D-63)."""
    return db.query(models.ServicePeriod).filter_by(case_id=case_id).all()


class ServicePeriodUpdate(BaseModel):
    entry_year: Optional[int] = Field(default=None, ge=1390, le=1499)
    entry_term: Optional[Literal["مهر", "بهمن"]] = None
    level: Optional[str] = Field(default=None, pattern=r"^0[1-7]$")
    education_system: Optional[schemas.EducationSystem] = None
    university_student_id: Optional[str] = None
    accepted_university: Optional[str] = None
    major: Optional[str] = None
    general_courses_responsible: Optional[str] = None  # D-139
    skill_responsible: Optional[str] = None  # D-139
    status: Optional[Literal["خدمات", "فارغ‌التحصیل", "انصراف", "بسته‌شده"]] = None
    status_reason: Optional[str] = None  # برای برگشت از فارغ‌التحصیلی / دلیل بستن
    row_version: Optional[int] = None  # D-165


@router.patch("/{period_id}", response_model=schemas.ServicePeriodOut)
def update_service_period(case_id: int, period_id: int, payload: ServicePeriodUpdate, db: Session = Depends(get_db),
                          me: models.User = Depends(period_admin)):
    """D-114/D-132: ویرایش دوره‌ی خدمت (مقطع، ورودی، نظام، دانشگاه، رشته، شماره دانشجویی، وضعیت) — فقط مدیر و دسترسی کل،
    تا اشتباه کارشناس را اصلاح کنند. وضعیت با همان قانون‌های سامانه هماهنگ است:
    «فارغ‌التحصیل» ← فارغ‌التحصیلی کامل پرونده (کپی پوشه)، «خدمات» برای پرونده‌ی فارغ‌التحصیل ← برگشت به خدمات،
    «انصراف» فقط از «کنسلی / انصراف» (پوشه و لیست‌ها هم باید جابه‌جا شوند)."""
    case = db.get(models.Case, case_id)
    sp = db.get(models.ServicePeriod, period_id)
    if not case or not sp or sp.case_id != case_id:
        raise HTTPException(404, "دوره‌ی خدمت پیدا نشد")
    data = payload.model_dump(exclude_unset=True)
    services.check_version(sp, data.pop("row_version", None), "این دوره‌ی خدمت")  # D-165
    new_status = data.pop("status", None)
    status_reason = data.pop("status_reason", None)
    full = me.role == "دسترسی_کل"  # D-161: دسترسی کل هر چیزی را بدون دلیل و بدون قفل‌های معمول اصلاح می‌کند
    if new_status == sp.status:
        new_status = None
    if new_status in ("انصراف", "بسته‌شده") and not full:
        raise HTTPException(409, "برای انصراف از دکمه‌ی «کنسلی / انصراف» بالای پرونده استفاده کنید تا پوشه و لیست‌ها هم درست جابه‌جا شوند")
    level_note = None
    if "level" in data and data["level"] and data["level"] != sp.level:
        level_note = _fix_case_level(db, case, sp, data, force=full)  # D-135: اصلاح مقطع توسط مدیر/دسترسی کل
    if "accepted_university" in data:
        data["accepted_university"] = services.check_school_or_university(
            db, data.get("level") or sp.level, (data["accepted_university"] or "").strip() or None, sp.accepted_university)
    for k in ("major", "university_student_id"):
        if k in data:
            data[k] = (data[k] or "").strip() or None
    level = data.get("level") or sp.level
    services.clean_responsibles(level, data)  # D-139
    if level != sp.level:  # مقطع عوض شد: مسئولِ نامربوط پاک می‌شود
        for k in ("general_courses_responsible", "skill_responsible"):
            data.setdefault(k, getattr(sp, k))
        services.clean_responsibles(level, data)
    if (sp.status == "خدمات" or new_status == "خدمات") and not full:  # D-112: در لیست خدمات، دانشگاه و رشته خالی نمی‌شود
        uni = data.get("accepted_university", sp.accepted_university)
        major = data.get("major", sp.major)
        if ("accepted_university" in data or "major" in data):
            services.require_university_major(level, uni, major)
    before = {k: getattr(sp, k) for k in data}
    for k, v in data.items():
        if v is not None or k in ("university_student_id", "general_courses_responsible", "skill_responsible"):
            setattr(sp, k, v)
    changed = {k: [before[k], getattr(sp, k)] for k in data if before[k] != getattr(sp, k)}
    if level_note:
        changed["case_level"] = level_note
    if changed:
        services.log_action(db, user_id=case.advisor_id, entity_type="service_periods", entity_id=sp.id,
                            action="SERVICE_PERIOD_UPDATED", detail={k: f"{a or '—'} ← {b or '—'}" for k, (a, b) in changed.items()})
    sp.row_version = (sp.row_version or 0) + 1
    db.flush()
    if new_status in ("انصراف", "بسته‌شده"):  # فقط دسترسی کل (بالا)
        close_period(db, case, sp, "انصراف" if new_status == "انصراف" else "سایر", status_reason or "اصلاح توسط دسترسی کل", me)
    elif new_status:
        _change_status(db, case, sp, new_status, status_reason, me)
    services.assign_staff_officers(db, [case])  # D-127
    db.commit()
    db.refresh(sp)
    return sp


@router.delete("/{period_id}")
def delete_service_period(case_id: int, period_id: int, db: Session = Depends(get_db),
                          me: models.User = Depends(auth.require_roles("دسترسی_کل"))):
    """D-161: دوره‌ی خدمتِ اشتباه کلاً حذف می‌شود (فقط دسترسی کل، بدون دلیل). ترم‌هایش هم می‌روند؛ ردیف سنجشی که به این
    دوره منتقل شده بود دوباره «منتقل‌نشده» می‌شود. پرونده‌ی فعالی که دیگر هیچ دوره‌ای ندارد به «در سنجش» برمی‌گردد."""
    case = db.get(models.Case, case_id)
    sp = db.get(models.ServicePeriod, period_id)
    if not case or not sp or sp.case_id != case_id:
        raise HTTPException(404, "دوره‌ی خدمت پیدا نشد")
    for e in db.query(models.SanjeshEntry).filter_by(transferred_period_id=sp.id):
        e.transferred_period_id = None
    info = {"level": sp.level, "year": sp.entry_year, "term": sp.entry_term, "university": sp.accepted_university,
            "major": sp.major, "status": sp.status}
    db.delete(sp)
    db.flush()
    left = db.query(models.ServicePeriod).filter_by(case_id=case.id).count()
    if not left and case.status == "ACTIVE" and case.level not in ("01", "07"):
        case.status = "SANJESH"
    services.log_action(db, user_id=me.id, entity_type="service_periods", entity_id=period_id, action="SERVICE_PERIOD_DELETED",
                        detail={**info, "case_id": case.id})
    db.commit()
    return {"deleted": period_id, "case_status": case.status}


class CloseIn(BaseModel):
    reason: str
    note: Optional[str] = None


@router.post("/{period_id}/close", response_model=schemas.ServicePeriodOut)
def close_service_period(case_id: int, period_id: int, payload: CloseIn, db: Session = Depends(get_db),
                         me: models.User = Depends(period_admin)):
    """D-161: بستن دوره‌ی خدمتِ باز با دلیل (بدون باز کردن دوره‌ی تازه)."""
    case = db.get(models.Case, case_id)
    sp = db.get(models.ServicePeriod, period_id)
    if not case or not sp or sp.case_id != case_id:
        raise HTTPException(404, "دوره‌ی خدمت پیدا نشد")
    if sp.status != "خدمات":
        raise HTTPException(409, "این دوره باز نیست")
    close_period(db, case, sp, payload.reason, payload.note, me)
    db.commit()
    db.refresh(sp)
    return sp


class ResponsiblesUpdate(BaseModel):
    general_courses_responsible: Optional[str] = Field(default=None, max_length=120)
    skill_responsible: Optional[str] = Field(default=None, max_length=120)


@router.put("/{period_id}/responsibles", response_model=schemas.ServicePeriodOut)
def update_responsibles(case_id: int, period_id: int, payload: ResponsiblesUpdate, db: Session = Depends(get_db),
                        me: models.User = Depends(auth.require_user)):
    """D-140: «مسئول دروس عمومی» و «مسئول مهارت» دیپلم/مهارت را جز مدیر و دسترسی کل، کارشناس‌های ستادیِ «مدارس»
    هم تایپ می‌کنند (فقط همین دو خانه؛ بقیه‌ی دوره‌ی خدمت همچنان با مدیر و دسترسی کل است)."""
    case = db.get(models.Case, case_id)
    sp = db.get(models.ServicePeriod, period_id)
    if not case or not sp or sp.case_id != case_id:
        raise HTTPException(404, "دوره‌ی خدمت پیدا نشد")
    if sp.level not in services.SCHOOL_LEVELS:
        raise HTTPException(409, "مسئول دروس عمومی و مهارت فقط برای دیپلم و مهارت است")
    staff = set(case.university_staff_ids) | ({case.staff_officer_id} if case.staff_officer_id else set())
    if me.role not in ("مدیر", "دسترسی_کل") and me.id not in staff:
        raise HTTPException(403, "فقط کارشناس ستادیِ مدارس، مدیر یا دسترسی کل مسئول‌ها را تعیین می‌کند")
    data = payload.model_dump()
    services.clean_responsibles(sp.level, data)
    changed = {k: f"{getattr(sp, k) or '—'} ← {v or '—'}" for k, v in data.items() if getattr(sp, k) != v}
    for k, v in data.items():
        setattr(sp, k, v)
    if changed:
        services.log_action(db, user_id=me.id, entity_type="service_periods", entity_id=sp.id,
                            action="SERVICE_PERIOD_UPDATED", detail=changed)
    db.commit()
    db.refresh(sp)
    return sp


def _fix_case_level(db: Session, case: models.Case, sp: models.ServicePeriod, data: dict, force: bool = False):
    """D-135: مدیر/دسترسی کل مقطعِ اشتباه را اصلاح می‌کنند. اگر مقطع تازه در قرارداد پرونده نیست، مقطع خود پرونده هم
    درست می‌شود (مثلاً «کاردانی» ← «کاردانی، کارشناسی ۰۵»؛ دوره‌ی خدمت در مرحله‌ی کاردانی ۰۲ می‌ماند).
    پرونده‌ای که کد موسسه دارد: مقطع داخل کد باید با مقطع تازه بخواند (اول کد اصلاح شود)."""
    from ..engines import code_engine
    new = data["level"]
    target_case = "05" if new == "05" else new
    if new == "05":  # ۰۵ مقطع پرونده است؛ دوره‌ی خدمت مرحله‌ی کاردانی (۰۲) یا کارشناسی (۰۳) آن است
        data["level"] = sp.level if sp.level in ("02", "03") else "02"
    allowed = {"02", "03"} if case.level == "05" else {case.level}
    if data["level"] in allowed and (new != "05" or case.level == "05"):
        return None
    if target_case == case.level:
        return None
    code = case.institute_code or case.agency_code
    if code:
        try:
            parsed = code_engine.parse(code)
            code_level = parsed.level
        except Exception:  # noqa: BLE001
            code_level = None
        if code_level and code_level != target_case and not force:
            raise HTTPException(409, f"کد موسسه‌ی این پرونده ({code}) مقطع «{code_engine.LEVELS.get(code_level, code_level)}» دارد؛ "
                                     f"کد صادرشده عوض نمی‌شود، پس مقطع پرونده «{code_engine.LEVELS.get(target_case, target_case)}» نمی‌شود. "
                                     "اگر کد اشتباه صادر شده، برای مقطع درست «ثبت‌نام جدید» همین شخص را بزنید")
    old = case.level
    case.level = target_case
    return [code_engine.LEVELS.get(old, old), code_engine.LEVELS.get(target_case, target_case)]


def _change_status(db: Session, case: models.Case, sp: models.ServicePeriod, new: str, reason: Optional[str], me: models.User) -> None:
    from . import graduates, lifecycle
    old = sp.status
    if new == "فارغ‌التحصیل" and case.status == "ACTIVE" and old == "خدمات":
        # D-148: دوره‌ی آخر قرارداد ← کل پرونده به فارغ‌التحصیل‌ها؛ کاردانیِ قرارداد ۰۵ ← پرونده فعال می‌ماند (منتظر سنجش کارشناسی)
        final = services.is_final_period(case, sp) and not db.query(models.ServicePeriod).filter(
            models.ServicePeriod.case_id == case.id, models.ServicePeriod.id != sp.id, models.ServicePeriod.status == "خدمات").count()
        db.commit()  # تغییرهای همین فرم اول ذخیره، بعد فارغ‌التحصیلی کامل (کپی پوشه)
        if case.folder_path:
            lifecycle.graduate(case.id, schemas.GraduateRequest(service_period_id=sp.id, final=final), db)
        else:  # بدون پوشه: فقط ثبت (کپی پوشه‌ای در کار نیست)
            if final:
                lifecycle.graduate_whole_case(db, case, note="فارغ‌التحصیلی دوره‌ی آخر قرارداد")
            else:
                sp.status = new
                services.record_degree(db, case, sp)  # D-149
        db.refresh(case)
        db.refresh(sp)
    elif new == "خدمات" and case.status == "GRADUATED":
        graduates.undo_graduation(db, case, reason or "اصلاح وضعیت دوره‌ی خدمت توسط " + me.full_name, me.id, period=sp)
    elif new == "خدمات" and case.status in ("CANCELLED", "DORMANT"):
        raise HTTPException(409, "این پرونده در کنسلی/راکد است؛ از همان‌جا «برگشت» بزنید")
    else:  # دوره‌ی قدیمی‌تر یا پرونده‌ای که وضعیتش با این تغییر عوض نمی‌شود: فقط ثبت درست
        sp.status = new
        if new == "فارغ‌التحصیل":
            services.record_degree(db, case, sp)  # D-149
    services.log_action(db, user_id=me.id, entity_type="service_periods", entity_id=sp.id, action="SERVICE_PERIOD_UPDATED",
                        detail={"status": f"{old} ← {sp.status}", "reason": reason or None})

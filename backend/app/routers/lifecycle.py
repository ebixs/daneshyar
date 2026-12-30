"""
چرخه‌ی عمر پرونده روی دیسک و دیتابیس:
  - ساخت پوشه (مرحله‌ی ۵ WORKFLOW.md)
  - فارغ‌التحصیلی: کپیِ کامل پوشه (D-33)
  - کنسلی: انتقال کامل پوشه + فسخ‌نامه‌ی اجباری (D-34)

ترتیب کار: اول فایل‌سیستم، بعد دیتابیس؛ اگر ثبت در دیتابیس شکست بخورد، کار فایل‌سیستم
برگردانده می‌شود تا دیتابیس و دیسک ناسازگار نمانند.
"""
import shutil
from typing import Optional
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import auth, models, schemas, services
from ..config import FILES_ROOT
from ..database import get_db
from ..engines import folder_engine as fe

router = APIRouter(prefix="/cases/{case_id}", tags=["lifecycle"])


def _folder_http_error(e: fe.FolderError) -> HTTPException:
    if isinstance(e, fe.FolderExists):
        return HTTPException(409, str(e))
    if isinstance(e, fe.FolderMissing):
        return HTTPException(404, str(e))
    return HTTPException(422, str(e))


def _get_case(db: Session, case_id: int) -> models.Case:
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    return case


@router.post("/create-folder", response_model=schemas.CaseOut)
def create_folder(case_id: int, db: Session = Depends(get_db)):
    """مرحله‌ی ۵: پوشه‌ی فرد + سه زیرپوشه را طبق FILE_STRUCTURE.md می‌سازد و مسیر را ثبت می‌کند."""
    case = _get_case(db, case_id)
    code = case.agency_code or case.institute_code
    if not code:
        raise HTTPException(409, "قبل از ساخت پوشه، پرونده باید کد داشته باشد")
    if case.folder_path:
        raise HTTPException(409, f"این پرونده قبلاً پوشه دارد: {case.folder_path}")

    person = case.person
    kwargs = dict(first_name=person.first_name, last_name=person.last_name, code=code, level=case.level)
    if case.agency_id is not None:
        kwargs.update(agency_name=case.agency.name, agency_code=case.agency.code)

    try:
        path = fe.create_case_folder(FILES_ROOT, **kwargs)
    except fe.FolderError as e:
        raise _folder_http_error(e)

    case.folder_path = str(path)
    try:
        services.log_action(
            db, user_id=case.advisor_id, entity_type="cases", entity_id=case.id,
            action="FOLDER_CREATED", detail={"folder_path": str(path)},
        )
        db.commit()
    except Exception:
        db.rollback()
        shutil.rmtree(path, ignore_errors=True)  # فقط اسکلت خالی که خودمان ساختیم
        raise
    db.refresh(case)
    return case


@router.post("/graduate", response_model=schemas.GraduationOut)
def graduate(case_id: int, payload: schemas.GraduateRequest, db: Session = Depends(get_db)):
    """D-33: کپیِ کامل پوشه به «فارغ التحصیل ها»؛ نسخه‌ی اصلی می‌ماند. دوره‌ی خدمت بسته می‌شود."""
    case = _get_case(db, case_id)
    if case.status != "ACTIVE":
        raise HTTPException(409, f"فقط پرونده‌ی ACTIVE فارغ‌التحصیل می‌شود (وضعیت فعلی: {case.status})")
    if not case.folder_path or not Path(case.folder_path).is_dir():
        services.ensure_case_folder(db, case)  # D-181: پوشه‌ی موجود را پیدا و وصل می‌کند، نبود می‌سازد

    if payload.service_period_id is not None:
        period = db.get(models.ServicePeriod, payload.service_period_id)
        if not period or period.case_id != case.id:
            raise HTTPException(404, "دوره‌ی خدمت برای این پرونده پیدا نشد")
    else:
        period = (
            db.query(models.ServicePeriod)
            .filter_by(case_id=case.id, status="خدمات")
            .order_by(models.ServicePeriod.id.desc())
            .first()
        )
    if period is None:
        raise HTTPException(409, "دوره‌ی خدمتِ فعالی برای فارغ‌التحصیلی وجود ندارد")
    if period.status != "خدمات":
        raise HTTPException(409, f"این دوره‌ی خدمت فعال نیست (وضعیت: {period.status})")

    # D-76: سال پوشه و تاریخ، اگر داده نشده، از امروزِ شمسی (ساعت تهران) گرفته می‌شود
    year = payload.year or services.today_jalali()[0]
    graduate_date = payload.graduate_date or services.today_jalali_str()

    try:
        dest = fe.graduate_copy(FILES_ROOT, case.folder_path, year)
    except fe.FolderError as e:
        raise _folder_http_error(e)

    try:
        grad = models.Graduation(
            case_id=case.id, service_period_id=period.id,
            graduate_date=graduate_date, copy_folder_path=str(dest),
        )
        db.add(grad)
        period.status = "فارغ‌التحصیل"
        services.record_degree(db, case, period, graduate_date)  # D-149: آخرین مدرک تحصیلی
        # D-148: فارغ‌التحصیلیِ دوره‌ی آخر قرارداد همیشه پایان کل پرونده است (ادامه‌ی تحصیل = پرونده‌ی جدید)
        if payload.final or services.is_final_period(case, period):
            case.status = "GRADUATED"
        db.flush()
        services.log_action(
            db, user_id=case.advisor_id, entity_type="graduations", entity_id=grad.id,
            action="GRADUATED", detail={"final": payload.final, "copy": str(dest)},
        )
        db.commit()
    except Exception:
        db.rollback()
        shutil.rmtree(dest, ignore_errors=True)  # فقط کپی‌ای که خودمان ساختیم؛ اصل دست‌نخورده است
        raise
    db.refresh(grad)
    return grad


@router.post("/cancel", response_model=schemas.CancellationOut)
def cancel(case_id: int, payload: schemas.CancelRequest, db: Session = Depends(get_db)):
    """D-34: کل پوشه از جای اصلی کنده و به «کنسلی ها» منتقل می‌شود؛ فسخ‌نامه‌ی امضاشده اجباری است."""
    case = _get_case(db, case_id)
    if case.status == "CANCELLED":
        raise HTTPException(409, "این پرونده قبلاً کنسل شده است")
    if not case.folder_path:
        raise HTTPException(409, "این پرونده هنوز پوشه ندارد")

    previous = case.folder_path
    # D-76: سال پوشه و تاریخ، اگر داده نشده، از امروزِ شمسی (ساعت تهران) گرفته می‌شود
    year = payload.year or services.today_jalali()[0]
    cancel_date = payload.cancel_date or services.today_jalali_str()
    try:
        dest = fe.cancel_move(FILES_ROOT, previous, year, payload.rescission_letter_path)
    except fe.FolderError as e:
        raise _folder_http_error(e)

    try:
        letter_in_folder = Path(dest) / fe.RESCISSION_DIR / Path(payload.rescission_letter_path).name
        canc = models.Cancellation(
            case_id=case.id, cancel_date=cancel_date, cancel_reason=payload.cancel_reason,
            previous_folder_path=previous, rescission_letter_path=str(letter_in_folder),
        )
        db.add(canc)
        case.status = "CANCELLED"
        services.rebase_case_paths(db, case, str(previous), str(dest))  # D-120: مسیر مدارک همراه پوشه
        case.folder_path = str(dest)
        for sp in db.query(models.ServicePeriod).filter_by(case_id=case.id, status="خدمات").all():
            sp.status = "انصراف"
        db.flush()
        services.log_action(
            db, user_id=case.advisor_id, entity_type="cancellations", entity_id=canc.id,
            action="CANCELLED", detail={"reason": payload.cancel_reason, "previous": previous},
        )
        db.commit()
    except Exception:
        db.rollback()
        fe.undo_cancel_move(dest, previous)  # دیسک را به حالت اول برگردان
        raise
    db.refresh(canc)
    return canc


# ---------------------------------------------------------------- تأیید مالی/مدیر برای کنسلی (D-71)

cancel_approval_router = APIRouter(prefix="/cancellations", tags=["lifecycle"])


@cancel_approval_router.get("/pending-approval", response_model=list[schemas.CancellationOut])
def list_pending_cancellations(db: Session = Depends(get_db)):
    """SANJESH.md بخش ۹: کنسلی‌هایی که هنوز تأیید مالی یا مدیر نگرفته‌اند — لیست آلارم."""
    return (
        db.query(models.Cancellation)
        .filter(
            (models.Cancellation.finance_approval == "PENDING")
            | (models.Cancellation.manager_approval == "PENDING")
        )
        .all()
    )


def _approve_cancellation(db: Session, cancellation_id: int, field: str, decision: str, approver_id: int):
    if decision == "PENDING":
        raise HTTPException(422, "decision باید APPROVED یا REJECTED باشد")
    canc = db.get(models.Cancellation, cancellation_id)
    if not canc:
        raise HTTPException(404, "کنسلی پیدا نشد")
    setattr(canc, field, decision)
    services.log_action(
        db, user_id=approver_id, entity_type="cancellations", entity_id=canc.id,
        action=f"{field.upper()}_APPROVAL", detail={"decision": decision},
    )
    db.commit()
    db.refresh(canc)
    return canc


@cancel_approval_router.post("/{cancellation_id}/approve-finance", response_model=schemas.CancellationOut)
def approve_cancellation_finance(
    cancellation_id: int, decision: schemas.ApprovalStatus, approver_id: Optional[int] = None,
    user: models.User = Depends(auth.require_perm("finance")), db: Session = Depends(get_db),
):
    return _approve_cancellation(db, cancellation_id, "finance_approval", decision, user.id)


@cancel_approval_router.post("/{cancellation_id}/approve-manager", response_model=schemas.CancellationOut)
def approve_cancellation_manager(
    cancellation_id: int, decision: schemas.ApprovalStatus, approver_id: Optional[int] = None,
    user: models.User = Depends(auth.require_perm("approve_manager")), db: Session = Depends(get_db),
):
    return _approve_cancellation(db, cancellation_id, "manager_approval", decision, user.id)


def graduate_whole_case(db: Session, case: models.Case, note: str = "") -> None:
    """D-112: پایان قرارداد پرونده (هنگام ثبت مقطع جدید با کد جدید): همه‌ی دوره‌های فعال «فارغ‌التحصیل»،
    کپی پوشه به «فارغ التحصیل ها» (اگر پوشه هست) و وضعیت پرونده GRADUATED. commit با صدازننده است."""
    year = services.today_jalali()[0]
    date = services.today_jalali_str()
    dest = None
    if case.folder_path and Path(case.folder_path).is_dir():
        try:
            dest = fe.graduate_copy(FILES_ROOT, case.folder_path, year)
        except fe.FolderError:
            dest = None
    periods = db.query(models.ServicePeriod).filter_by(case_id=case.id, status="خدمات").all()
    for sp in periods:
        sp.status = "فارغ‌التحصیل"
    last = periods[-1] if periods else (sorted([s for s in case.service_periods if s.status == "فارغ‌التحصیل"], key=lambda s: s.id) or [None])[-1]
    services.record_degree(db, case, last, date)  # D-149
    db.add(models.Graduation(case_id=case.id, service_period_id=periods[-1].id if periods else None,
                             graduate_date=date, copy_folder_path=str(dest) if dest else None))
    case.status = "GRADUATED"
    db.flush()
    services.log_action(db, user_id=case.advisor_id, entity_type="cases", entity_id=case.id, action="GRADUATED",
                        detail={"final": True, "copy": str(dest) if dest else None, "reason": note})

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import auth, models, schemas, services
from ..database import get_db
from ..engines import installment_engine
from ..engines.installment_engine import PlanError

router = APIRouter(prefix="/cases/{case_id}/contracts", tags=["contracts"])
preview_router = APIRouter(prefix="/installments", tags=["contracts"])


def _check_freeze(payload) -> None:
    """D-175 → D-187: تنفس (فریز) دیگر فقط ارشد نیست؛ برای همه‌ی قراردادها (دانشگاهی، دیپلم و مهارت، ارشد) انتخابی است.
    درستیِ مبلغ و تاریخ ادامه را خود موتور اقساط بررسی می‌کند."""
    return None


@preview_router.post("/preview")
def preview_plan(payload: schemas.BuildPaymentPlanRequest):
    """
    پیش‌نمایش زنده‌ی برنامه‌ی اقساط برای ویزارد (هیچ چیزی ذخیره نمی‌شود).
    همان موتور و همان verify() که موقع ذخیره‌ی واقعی اجرا می‌شود (D-29).
    """
    try:
        plan = installment_engine.build_plan(
            total=payload.total_amount,
            discount=payload.discount,
            prepay=payload.prepay_amount,
            prepay_date=payload.prepay_date,
            payment_ref=payload.payment_ref,
            contract_date=payload.contract_date,
            normal_amount=payload.normal_installment or 0,
            installment_day=payload.installment_day,
            extra_prepays=[(x.amount, x.date, x.title) for x in payload.extra_payments if not x.separate],
            first_offset=payload.first_offset,
            interval=payload.interval_months,
            freeze_amount=payload.freeze_amount,
            resume_date=payload.resume_date,
        )
        installment_engine.verify(plan)
    except PlanError as e:
        raise HTTPException(422, str(e))
    _check_freeze(payload)
    inst = plan.installments
    return {
        "remaining": plan.total - plan.discount - plan.prepay,
        "count": len(inst),
        "first_due": installment_engine.fmt_date(inst[0].due) if inst else None,
        "last_due": installment_engine.fmt_date(inst[-1].due) if inst else None,
        "rows": [
            {
                "seq": r.seq, "kind": r.kind, "title": r.title or None, "due_date": installment_engine.fmt_date(r.due),
                "amount": r.amount, "is_exception": r.exception,
                "exception_labels": [installment_engine.EXC_LABELS[x] for x in r.reasons],
            }
            for r in plan.rows
        ],
        "warnings": plan.warnings,
        # D-119: هزینه سنجش جدا از مبلغ قرارداد (از اقساط کم نمی‌شود)
        "separate": [x.model_dump() for x in payload.extra_payments if x.separate],
        "interval_label": installment_engine.INTERVAL_LABELS.get(payload.interval_months),  # D-175
    }


@router.post("", response_model=schemas.ContractOut)
def create_contract(case_id: int, payload: schemas.BuildPaymentPlanRequest, db: Session = Depends(get_db)):
    """مرحله‌ی ۶ WORKFLOW.md: دقیقاً هفت سؤال D-23؛ خروجی از installment_engine.verify() رد می‌شود (D-29)."""
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    _check_freeze(payload)

    try:
        contract_no = services.derive_contract_no(case)
    except ValueError as e:
        raise HTTPException(409, str(e))

    try:
        contract = services.build_contract_with_plan(db, case, payload, contract_no)
    except PlanError as e:
        db.rollback()
        raise HTTPException(422, str(e))

    services.log_action(
        db, user_id=case.advisor_id, entity_type="contracts", entity_id=contract.id,
        action="CONTRACT_CREATED", detail={"contract_no": contract_no, "total": payload.total_amount},
    )
    db.commit()
    db.refresh(contract)
    return contract


@router.get("", response_model=list[schemas.ContractOut])
def list_contracts(case_id: int, db: Session = Depends(get_db)):
    return db.query(models.Contract).filter_by(case_id=case_id).all()



@router.delete("/{contract_id}")
def delete_contract(case_id: int, contract_id: int, reason: str = Query(..., min_length=3),
                    db: Session = Depends(get_db), user: models.User = Depends(auth.require_roles("مدیر"))):
    """D-169: قراردادِ اشتباه با همه‌ی اقساطش پاک می‌شود تا قرارداد درست از نو ثبت شود — فقط مدیر و دسترسی کل.
    جزئیات کامل (مبالغ و همه‌ی اقساط) در تاریخچه‌ی پرونده می‌ماند."""
    contract = db.get(models.Contract, contract_id)
    if not contract or contract.case_id != case_id:
        raise HTTPException(404, "قرارداد پیدا نشد")
    snapshot = {
        "contract_no": contract.contract_no, "contract_date": str(contract.contract_date),
        "total": contract.total_amount, "discount": contract.discount, "prepay": contract.prepay_amount,
        "contract_id": contract_id, "payment_ref": contract.payment_ref, "reason": reason.strip(),
        "rows": [{"seq": r.seq, "due": str(r.due_date), "amount": r.amount, "title": r.title}
                 for r in sorted(contract.payment_plan_rows, key=lambda r: r.seq)],
    }
    db.delete(contract)
    services.log_action(db, user_id=user.id, entity_type="cases", entity_id=case_id,  # تا در تاریخچه‌ی پرونده بماند
                        action="CONTRACT_DELETED", detail=snapshot)
    db.commit()
    return {"ok": True}


class ResumeIn(BaseModel):
    resume_date: str = Field(pattern=r"^\d{4}/\d{2}/\d{2}$")


@router.post("/{contract_id}/resume", response_model=schemas.ContractOut)
def change_resume_date(case_id: int, contract_id: int, payload: ResumeIn, db: Session = Depends(get_db),
                       user: models.User = Depends(auth.require_roles("مالی", "مدیر"))):
    """D-175: بعد از جواب سنجش، تاریخ ادامه‌ی اقساط عوض می‌شود؛ اقساطِ پیش از تنفس دست نمی‌خورد، فقط اقساط بعد از تنفس
    از تاریخ تازه دوباره ساخته می‌شود (با همان موتور و verify)."""
    contract = db.get(models.Contract, contract_id)
    if not contract or contract.case_id != case_id:
        raise HTTPException(404, "قرارداد پیدا نشد")
    if not contract.freeze_amount:
        raise HTTPException(409, "این قرارداد تنفس (فریز) ندارد")
    old_rows = sorted(contract.payment_plan_rows, key=lambda r: r.seq)
    try:
        plan = installment_engine.build_plan(
            total=contract.total_amount, discount=contract.discount,
            prepay=contract.prepay_amount - sum(x.get("amount", 0) for x in (contract.extra_payments or []) if not x.get("separate")),
            prepay_date=contract.prepay_date, payment_ref=contract.payment_ref, contract_date=contract.contract_date,
            normal_amount=contract.normal_installment or 0, installment_day=contract.installment_day,
            extra_prepays=[(x["amount"], x["date"], x.get("title")) for x in (contract.extra_payments or []) if not x.get("separate")],
            first_offset=contract.first_offset if contract.first_offset is not None else 1,
            interval=contract.interval_months or 1, freeze_amount=contract.freeze_amount, resume_date=payload.resume_date,
        )
        installment_engine.verify(plan)
    except PlanError as e:
        raise HTTPException(422, str(e))
    first_post = next(r.seq for r in plan.installments if "after_freeze" in r.reasons)
    old_pre = [(r.seq, r.due_date, r.amount) for r in old_rows if r.kind == "installment" and r.seq < first_post]
    new_pre = [(r.seq, installment_engine.fmt_date(r.due), r.amount) for r in plan.installments if r.seq < first_post]
    if old_pre != new_pre:  # اقساط پیش از تنفس (شاید پرداخت‌شده) نباید عوض شود
        raise HTTPException(409, "اقساط پیش از تنفس با برنامه‌ی ذخیره‌شده نمی‌خواند؛ تاریخ ادامه را نمی‌شود خودکار عوض کرد")
    old = contract.resume_date
    for r in old_rows:
        if r.kind == "installment" and r.seq >= first_post:
            db.delete(r)
    db.flush()
    for row in plan.installments:
        if row.seq >= first_post:
            db.add(models.PaymentPlanRow(contract_id=contract.id, seq=row.seq, kind=row.kind, title=row.title or None,
                                         due_date=installment_engine.fmt_date(row.due), amount=row.amount,
                                         is_exception=row.exception, exception_reasons=list(row.reasons) or None))
    contract.resume_date = payload.resume_date
    services.log_action(db, user_id=user.id, entity_type="contracts", entity_id=contract.id, action="CONTRACT_RESUME_CHANGED",
                        detail={"contract_no": contract.contract_no, "from": old, "to": payload.resume_date})
    db.commit()
    db.refresh(contract)
    return contract


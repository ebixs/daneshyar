"""
پیگیری ترم‌به‌ترم (D-61): برای هر دوره‌ی خدمت، شش ترم (ترم ۱ تا ۴، تابستان ۱ و ۲)
با وضعیت انتخاب واحد و نوع امتحان. ترمی که هنوز ردیف ندارد «ثبت‌نشده» برگردانده
می‌شود تا رابط کاربری همیشه شش خانه داشته باشد.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas, services
from ..database import get_db

router = APIRouter(prefix="/service-periods/{service_period_id}/terms", tags=["service_periods"])

TERM_LABELS = ("ترم۱", "ترم۲", "ترم۳", "ترم۴", "تابستان۱", "تابستان۲")
# D-118: ارشد (مقطع ۰۴) فقط این پنج مرحله را دارد؛ بقیه‌ی مقاطع همان شش ترم قبلی
ARSHAD_TERM_LABELS = ("ترم۱", "ترم۲", "ترم۳", "تابستان", "پایان‌نامه")


def term_labels_for(level: str | None) -> tuple:
    return ARSHAD_TERM_LABELS if level == "04" else TERM_LABELS


def _period(db: Session, service_period_id: int) -> models.ServicePeriod:
    sp = db.get(models.ServicePeriod, service_period_id)
    if not sp:
        raise HTTPException(404, "دوره‌ی خدمت پیدا نشد")
    return sp


@router.get("", response_model=list[schemas.TermRecordOut])
def list_terms(service_period_id: int, db: Session = Depends(get_db)):
    sp = _period(db, service_period_id)
    saved = {t.term_label: t for t in sp.term_records}
    out = []
    for label in term_labels_for(sp.level):
        if label in saved:
            out.append(schemas.TermRecordOut.model_validate(saved[label], from_attributes=True))
        else:
            out.append(schemas.TermRecordOut(service_period_id=sp.id, term_label=label))
    return out


@router.put("/{term_label}", response_model=schemas.TermRecordOut)
def set_term(service_period_id: int, term_label: str, payload: schemas.TermRecordIn, db: Session = Depends(get_db)):
    sp = _period(db, service_period_id)
    labels = term_labels_for(sp.level)
    if term_label not in labels:
        raise HTTPException(422, f"ترم نامعتبر؛ یکی از {'، '.join(labels)}")
    rec = db.query(models.TermRecord).filter_by(service_period_id=sp.id, term_label=term_label).first()
    if rec is None:
        rec = models.TermRecord(service_period_id=sp.id, term_label=term_label)
        db.add(rec)
    rec.unit_selection_status = payload.unit_selection_status
    rec.exam_type = payload.exam_type
    rec.note = payload.note
    db.flush()
    services.log_action(
        db, user_id=None, entity_type="term_records", entity_id=rec.id,
        action="TERM_UPDATED", detail={"term": term_label, "status": payload.unit_selection_status},
    )
    db.commit()
    db.refresh(rec)
    return rec

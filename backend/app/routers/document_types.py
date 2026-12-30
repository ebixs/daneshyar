"""
فهرست قابل‌ویرایش مدارک لازم (D-75).

مدیر/دسترسی‌کل از داخل سامانه نوع مدرک اضافه، ویرایش یا غیرفعال می‌کند؛
حذف نداریم تا تاریخچه‌ی پرونده‌های قبلی خراب نشود. نوع جدید روی پرونده‌های
تازه خودکار اعمال می‌شود و برای پرونده‌های قدیمی با
POST /cases/{id}/documents/sync-checklist.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..engines import code_engine

router = APIRouter(prefix="/document-types", tags=["documents"])


def _check_levels(levels):
    if levels is None:
        return None
    bad = [lv for lv in levels if lv not in code_engine.LEVELS]
    if bad:
        raise HTTPException(422, f"مقطع نامعتبر: {bad}")
    return sorted(set(levels)) or None


@router.get("", response_model=list[schemas.DocumentTypeOut])
def list_document_types(include_inactive: bool = False, db: Session = Depends(get_db)):
    q = db.query(models.DocumentType)
    if not include_inactive:
        q = q.filter_by(active=True)
    return q.order_by(models.DocumentType.sort_order, models.DocumentType.id).all()


@router.post("", response_model=schemas.DocumentTypeOut)
def create_document_type(payload: schemas.DocumentTypeCreate, db: Session = Depends(get_db)):
    data = payload.model_dump()
    data["levels"] = _check_levels(data["levels"])
    t = models.DocumentType(**data)
    db.add(t)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "مدرکی با این نام قبلاً تعریف شده است")
    db.refresh(t)
    return t


@router.patch("/{type_id}", response_model=schemas.DocumentTypeOut)
def update_document_type(type_id: int, payload: schemas.DocumentTypeUpdate, db: Session = Depends(get_db)):
    t = db.get(models.DocumentType, type_id)
    if not t:
        raise HTTPException(404, "نوع مدرک پیدا نشد")
    data = payload.model_dump(exclude_unset=True)
    if "levels" in data:
        data["levels"] = _check_levels(data["levels"])
    for k, v in data.items():
        setattr(t, k, v)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "مدرکی با این نام قبلاً تعریف شده است")
    db.refresh(t)
    return t

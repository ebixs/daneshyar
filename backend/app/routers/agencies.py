from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import models, schemas, services
from ..database import get_db

router = APIRouter(prefix="/agencies", tags=["agencies"])


@router.post("", response_model=schemas.AgencyOut)
def create_agency(payload: schemas.AgencyCreate, db: Session = Depends(get_db)):
    if db.query(models.Agency).filter_by(code=payload.code).first():
        raise HTTPException(409, f"نمایندگی با کد {payload.code} قبلاً ثبت شده است")
    agency = models.Agency(**payload.model_dump())
    db.add(agency)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, f"نمایندگی با کد {payload.code} قبلاً ثبت شده است")
    db.refresh(agency)
    return agency


@router.get("")
def list_agencies(db: Session = Depends(get_db)):
    """D-114: با تعداد پرونده‌های هر نمایندگی (برای ویرایش کد و حذف)."""
    out = []
    for a in db.query(models.Agency).order_by(models.Agency.code).all():
        n = db.query(models.Case).filter_by(agency_id=a.id).count()
        out.append({"id": a.id, "code": a.code, "name": a.name, "cases_count": n})
    return out


class AgencyUpdate(BaseModel):
    name: Optional[str] = None
    code: Optional[str] = Field(default=None, pattern=r"^\d{2}$")


@router.patch("/{agency_id}")
def update_agency(agency_id: int, payload: Optional[AgencyUpdate] = None, name: Optional[str] = None, db: Session = Depends(get_db)):
    """نام همیشه قابل اصلاح است. کد دورقمی داخل کد موسسه‌ی پرونده‌ها می‌آید (D-10، D-12)؛
    پس فقط تا وقتی هیچ پرونده‌ای به این نمایندگی وصل نیست عوض می‌شود (D-114)."""
    agency = db.get(models.Agency, agency_id)
    if not agency:
        raise HTTPException(404, "نمایندگی پیدا نشد")
    new_name = (payload.name if payload and payload.name is not None else name)
    new_code = payload.code if payload else None
    if new_name is not None:
        if len(new_name.strip()) < 2:
            raise HTTPException(422, "نام نمایندگی کوتاه است")
        agency.name = new_name.strip()
    if new_code and new_code != agency.code:
        n = db.query(models.Case).filter_by(agency_id=agency.id).count()
        if n:
            raise HTTPException(409, f"کد این نمایندگی در کد موسسه‌ی {n} پرونده آمده و دیگر عوض نمی‌شود؛ فقط نام قابل اصلاح است")
        if db.query(models.Agency).filter(models.Agency.code == new_code, models.Agency.id != agency.id).first():
            raise HTTPException(409, f"کد {new_code} مال نمایندگی دیگری است")
        agency.code = new_code
    services.log_action(db, user_id=None, entity_type="agencies", entity_id=agency.id, action="AGENCY_UPDATED",
                        detail={"code": agency.code, "name": agency.name})
    db.commit()
    return {"id": agency.id, "code": agency.code, "name": agency.name}


@router.delete("/{agency_id}")
def delete_agency(agency_id: int, db: Session = Depends(get_db)):
    """فقط نمایندگیِ بدون پرونده حذف می‌شود (کد پرونده‌ها به آن وابسته است)."""
    agency = db.get(models.Agency, agency_id)
    if not agency:
        raise HTTPException(404, "نمایندگی پیدا نشد")
    n = db.query(models.Case).filter_by(agency_id=agency.id).count()
    if n:
        raise HTTPException(409, f"{n} پرونده به نمایندگی «{agency.name}» وصل است و کدشان به آن وابسته است؛ "
                                 "نمایندگی با پرونده حذف نمی‌شود (نامش را می‌توانید اصلاح کنید)")
    services.log_action(db, user_id=None, entity_type="agencies", entity_id=agency.id, action="AGENCY_DELETED",
                        detail={"code": agency.code, "name": agency.name})
    db.delete(agency)
    db.commit()
    return {"deleted": True}

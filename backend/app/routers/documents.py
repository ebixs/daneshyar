from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas, services
from ..database import get_db

router = APIRouter(prefix="/cases/{case_id}/documents", tags=["documents"])


@router.post("", response_model=schemas.DocumentOut)
def add_or_update_document(case_id: int, payload: schemas.DocumentCreate, db: Session = Depends(get_db)):
    """
    مرحله‌ی ۹ WORKFLOW.md (D-17): نبودِ مدرک مانع ثبت‌نام نیست. اگر همین
    doc_type قبلاً ردیف MISSING داشت، آن را به‌روزرسانی می‌کند؛ وگرنه ردیف
    جدید می‌سازد.
    """
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")

    doc = (
        db.query(models.Document)
        .filter_by(case_id=case_id, doc_type=payload.doc_type)
        .first()
    )
    if doc is None:
        doc = models.Document(case_id=case_id, doc_type=payload.doc_type)
        db.add(doc)

    doc.file_path = payload.file_path
    doc.uploaded_by = payload.uploaded_by
    doc.note = payload.note
    doc.status = "UPLOADED" if payload.file_path else "MISSING"
    doc.uploaded_at = datetime.now(timezone.utc) if payload.file_path else None

    db.flush()
    services.log_action(
        db, user_id=payload.uploaded_by, entity_type="documents", entity_id=doc.id,
        action="DOCUMENT_UPLOADED" if payload.file_path else "DOCUMENT_CLEARED",
    )
    db.commit()
    db.refresh(doc)
    return doc


@router.get("", response_model=list[schemas.DocumentOut])
def list_documents(case_id: int, db: Session = Depends(get_db)):
    return db.query(models.Document).filter_by(case_id=case_id).all()


@router.patch("/{document_id}", response_model=schemas.DocumentOut)
def update_document(case_id: int, document_id: int, payload: schemas.DocumentUpdate, db: Session = Depends(get_db)):
    """
    D-75: وضعیت هر مدرک در طول زمان قابل تغییر است — کامل شد، دوباره ناقص شد،
    تأیید یا رد شد. فقط فیلدهای فرستاده‌شده عوض می‌شوند.
    """
    doc = db.get(models.Document, document_id)
    if not doc or doc.case_id != case_id:
        raise HTTPException(404, "مدرک برای این پرونده پیدا نشد")
    data = payload.model_dump(exclude_unset=True)
    by = data.pop("updated_by", None)
    if "file_path" in data:
        doc.file_path = data["file_path"]
        if data["file_path"] and "status" not in data and doc.status == "MISSING":
            doc.status = "UPLOADED"
    if "status" in data:
        doc.status = data["status"]
    if "note" in data:
        doc.note = data["note"]
    if doc.status in ("UPLOADED", "VERIFIED") and doc.uploaded_at is None:
        doc.uploaded_at = datetime.now(timezone.utc)
        doc.uploaded_by = by
    services.log_action(
        db, user_id=by, entity_type="documents", entity_id=doc.id,
        action="DOCUMENT_STATUS_CHANGED", detail={"status": doc.status},
    )
    db.commit()
    db.refresh(doc)
    return doc


@router.post("/sync-checklist", response_model=list[schemas.DocumentOut])
def sync_checklist(case_id: int, db: Session = Depends(get_db)):
    """ردیف «ناقص» مدارک تازه‌تعریف‌شده (D-75) + شناسایی فایل‌هایی که دستی در پوشه‌ی مدارک گذاشته شده (D-92)."""
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    services.ensure_document_checklist(db, case)
    db.flush()
    services.scan_case_documents(db, case, apply=True)  # D-92: فایل‌هایی که دستی در پوشه گذاشته شده
    db.commit()
    return db.query(models.Document).filter_by(case_id=case_id).all()


@router.get("/missing", response_model=list[schemas.DocumentOut])
def list_missing_documents(case_id: int, db: Session = Depends(get_db)):
    """برای دکمه‌ی «پیدا کردن مدارک ناقص» (D-17)."""
    return db.query(models.Document).filter_by(case_id=case_id, status="MISSING").all()

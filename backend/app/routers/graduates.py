"""
D-130: فضای جدای فارغ‌التحصیل‌ها (مثل کنسلی و راکد):
  - فهرست فارغ‌التحصیل‌ها با تاریخ فارغ‌التحصیلی و مدرک فارغ‌التحصیلی
  - برگشت به لیست خدمات (اگر اشتباهی فارغ‌التحصیل شده)
  - بارگذاری مدرک فارغ‌التحصیلی: به مدارک پرونده «اضافه» می‌شود (آخرین مدرک)، مدارک قبلی دست نمی‌خورند
  - ویترین مدارک (برای تبلیغ)
"""
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import auth, models, services
from ..config import FILES_ROOT
from ..database import get_db
from ..engines import folder_engine as fe
from . import files as files_router
from .cases import _fill_universities, load_all_cases, to_list_item

router = APIRouter(tags=["graduates"])
CERT = "مدرک فارغ‌التحصیلی"
restorer = auth.require_perm("withdraw_decide")  # همان کسی که کنسلی/راکد را برمی‌گرداند (پیش‌فرض مدیر و دسترسی کل)


def _certs(db: Session, case_ids) -> dict[int, list[models.Document]]:
    out: dict[int, list] = {}
    if not case_ids:
        return out
    for d in (db.query(models.Document).filter(models.Document.case_id.in_(case_ids), models.Document.doc_type == CERT,
                                               models.Document.file_path.isnot(None)).order_by(models.Document.id)):
        out.setdefault(d.case_id, []).append(d)
    return out


def _grad_dates(db: Session, case_ids) -> dict[int, models.Graduation]:
    out = {}
    if case_ids:
        for g in db.query(models.Graduation).filter(models.Graduation.case_id.in_(case_ids)).order_by(models.Graduation.id):
            out[g.case_id] = g
    return out


@router.get("/graduates")
def list_graduates(db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    cases = [c for c in load_all_cases(db) if c.status == "GRADUATED" and auth.can_view_case(me, c)]
    items = [to_list_item(c) for c in cases]
    _fill_universities(db, items)
    ids = [c.id for c in cases]
    certs, grads = _certs(db, ids), _grad_dates(db, ids)
    can_restore = auth.can(me, "withdraw_decide")
    rows = []
    for c, it in zip(cases, items):
        g = grads.get(c.id)
        sp = max(c.service_periods, key=lambda s: s.id) if c.service_periods else None
        rows.append({
            **it.model_dump(include={"id", "full_name", "national_id", "phone", "institute_code", "agency_code", "level",
                                     "university", "education_system", "advisor_id", "staff_officer_id", "entry_year"}),
            "major": sp.major if sp else None,
            "graduate_date": g.graduate_date if g else None,
            "certificates": [{"id": d.id, "name": Path(d.file_path).name} for d in certs.get(c.id, [])],
            "can_edit": auth.can_edit_case(me, c),
            "can_restore": can_restore,
        })
    rows.sort(key=lambda r: (r["graduate_date"] or "", r["id"]), reverse=True)
    return rows


@router.get("/graduates/showcase")
def showcase(db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """ویترین: آخرین مدرک فارغ‌التحصیلیِ هر نفر (فقط پرونده‌هایی که کاربر می‌بیند)."""
    docs = (db.query(models.Document).filter(models.Document.doc_type == CERT, models.Document.file_path.isnot(None))
            .order_by(models.Document.id.desc()).all())
    seen, out = set(), []
    for d in docs:
        c = d.case
        if c is None or c.id in seen or not auth.can_view_case(me, c):
            continue
        seen.add(c.id)
        it = to_list_item(c)
        out.append({"case_id": c.id, "document_id": d.id, "full_name": it.full_name, "level": c.level,
                    "university": services.case_primary_university(db, c), "is_image": Path(d.file_path).suffix.lower() in
                    (".jpg", ".jpeg", ".png", ".webp"), "uploaded_at": d.uploaded_at})
    return out


# ---------------------------------------------------------------- مسیرهای یک پرونده (با case_guard)

case_router = APIRouter(prefix="/cases/{case_id}", tags=["graduates"])


class UndoIn(BaseModel):
    reason: str


def undo_graduation(db: Session, case: models.Case, reason: str, user_id: Optional[int], period: Optional[models.ServicePeriod] = None) -> None:
    """برگشت فارغ‌التحصیل به خدمات (بدون commit؛ D-130/D-132)."""
    if case.status != "GRADUATED":
        raise HTTPException(409, "این پرونده فارغ‌التحصیل نیست")
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise HTTPException(422, "دلیل برگشت را بنویسید")
    grads = db.query(models.Graduation).filter_by(case_id=case.id).order_by(models.Graduation.id).all()
    last = grads[-1] if grads else None
    moved = None
    if last and last.copy_folder_path and Path(last.copy_folder_path).is_dir():
        src = Path(last.copy_folder_path)
        try:
            fe._safe(FILES_ROOT, src)
            dest = files_router._unique(FILES_ROOT / files_router.TRASH_DIR / "فارغ‌التحصیلی برگشت‌خورده" /
                                        f"{services.now_tehran():%Y%m%d-%H%M%S} {src.name}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dest))
            moved = str(dest)
        except (fe.FolderError, OSError):
            moved = None
    if period is None and last and last.service_period_id:
        period = db.get(models.ServicePeriod, last.service_period_id)
    if period is None:
        period = (db.query(models.ServicePeriod).filter_by(case_id=case.id).order_by(models.ServicePeriod.id.desc()).first())
    if period is not None and period.status == "فارغ‌التحصیل":
        period.status = "خدمات"
    if last:
        db.delete(last)
    case.status = "ACTIVE"
    db.flush()
    services.log_action(db, user_id=user_id, entity_type="cases", entity_id=case.id, action="GRADUATION_UNDONE",
                        detail={"reason": reason, "copy_moved_to": moved, "graduate_date": last.graduate_date if last else None})


@case_router.post("/ungraduate")
def ungraduate(case_id: int, payload: UndoIn, me: models.User = Depends(restorer), db: Session = Depends(get_db)):
    """برگشت فارغ‌التحصیلِ اشتباهی به لیست خدمات: آخرین دوره‌ی خدمت دوباره «خدمات» و پرونده ACTIVE می‌شود.
    کپی پوشه در «فارغ التحصیل ها» به «_حذف‌شده» می‌رود (اصل پوشه از اول دست نخورده بود)."""
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    undo_graduation(db, case, payload.reason, me.id)
    db.commit()
    return {"ok": True, "status": case.status}


@case_router.post("/graduation-certificate")
async def upload_certificate(case_id: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    """مدرک فارغ‌التحصیلی به‌عنوان «آخرین مدرک» به مدارک پرونده اضافه می‌شود؛ هیچ مدرک قبلی عوض نمی‌شود.
    یک نسخه هم در پوشه‌ی کپیِ «فارغ التحصیل ها» گذاشته می‌شود (اگر هست)."""
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    if case.status != "GRADUATED":
        raise HTTPException(409, "مدرک فارغ‌التحصیلی فقط برای پرونده‌ی فارغ‌التحصیل بارگذاری می‌شود")
    folder = files_router._folder(case, db)
    saved = await files_router._save(file, folder / fe.docs_subdir_name(case.level) / CERT)
    doc = models.Document(case_id=case.id, doc_type=CERT, status="UPLOADED", file_path=str(saved),
                          uploaded_at=datetime.now(timezone.utc))
    db.add(doc)
    g = db.query(models.Graduation).filter_by(case_id=case.id).order_by(models.Graduation.id.desc()).first()
    if g and g.copy_folder_path and Path(g.copy_folder_path).is_dir():
        try:
            t = files_router._unique(Path(g.copy_folder_path) / fe.docs_subdir_name(case.level) / saved.name)
            t.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(saved, t)
        except OSError:
            pass
    db.flush()
    services.log_action(db, user_id=None, entity_type="documents", entity_id=doc.id, action="GRADUATION_CERT_UPLOADED",
                        detail={"file": saved.name})
    db.commit()
    return {"id": doc.id, "name": saved.name}

"""
فایل‌های پوشه‌ی پرونده (D-17، D-18، D-34، D-38): بارگذاری مدرک، دیدن/دانلود
فایل‌های پوشه، و کنسلی با بارگذاری فسخ‌نامه. همه‌ی دسترسی به دیسک فقط از
همین‌جا و فقط داخل FILES_ROOT است.
"""
import mimetypes
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from .. import launcher, models, schemas, services
from ..config import FILES_ROOT
from ..database import get_db
from ..engines import folder_engine as fe
from . import lifecycle

router = APIRouter(prefix="/cases/{case_id}", tags=["files"])

MAX_UPLOAD = 25 * 1024 * 1024
ALLOWED_EXT = {".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".heic", ".webp", ".doc", ".docx", ".xls", ".xlsx", ".zip"}
SUBDIRS = (fe.SUBDIR_REGISTRATION, fe.SUBDIR_CONTRACT, "مدارک دانشجو", "مدارک دانش آموز", fe.RESCISSION_DIR)


def _case(db: Session, case_id: int) -> models.Case:
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    return case


def _folder(case: models.Case, db: Optional[Session] = None) -> Path:
    """پوشه‌ی پرونده؛ با db (بارگذاری) اگر نباشد خودکار ساخته می‌شود (D-97)."""
    if db is not None:
        try:
            return services.ensure_case_folder(db, case)
        except fe.FolderError as e:
            raise HTTPException(400, str(e))
    if not case.folder_path:
        raise HTTPException(409, "این پرونده هنوز پوشه ندارد")
    folder = Path(case.folder_path)
    try:
        fe._safe(FILES_ROOT, folder)
    except fe.FolderError as e:
        raise HTTPException(400, str(e))
    if not folder.is_dir():
        raise HTTPException(409, f"پوشه‌ی پرونده روی دیسک پیدا نشد: {folder}")
    return folder


def _safe_name(text: str) -> str:
    return re.sub(r'[\\/:*?"<>|]+', " ", text).strip() or "فایل"


def _unique(path: Path) -> Path:
    if not path.exists():
        return path
    for i in range(2, 1000):
        cand = path.with_name(f"{path.stem} ({i}){path.suffix}")
        if not cand.exists():
            return cand
    raise HTTPException(409, "فایل‌های هم‌نام زیادی وجود دارد")


async def _save(upload: UploadFile, dest: Path) -> Path:
    ext = Path(upload.filename or "").suffix.lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(422, f"نوع فایل مجاز نیست ({ext or 'بدون پسوند'}); مجاز: PDF، عکس، Word، Excel، ZIP")
    data = await upload.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "حجم فایل بیشتر از ۲۵ مگابایت است")
    if not data:
        raise HTTPException(422, "فایل خالی است")
    dest = _unique(dest.with_suffix(ext))
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return dest


def _send(path: Path, as_pdf: bool = False) -> FileResponse:
    from ..preview import preview_or_original
    path, name = preview_or_original(path, as_pdf)  # D-117: «مشاهده»ی Word به‌صورت PDF
    media = mimetypes.guess_type(name)[0] or "application/octet-stream"
    return FileResponse(
        path, media_type=media,
        headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(name)}"},
    )


# ---------------------------------------------------------------- مدارک

@router.post("/documents/{document_id}/upload", response_model=schemas.DocumentOut)
async def upload_document(case_id: int, document_id: int, file: UploadFile = File(...), page: int = 1,
                          db: Session = Depends(get_db)):
    """اسکن مدرک در زیرپوشه‌ی مدارک پرونده ذخیره و وضعیتش «بارگذاری‌شده» می‌شود.
    D-118: مدرک چندصفحه‌ای (شناسنامه) هر صفحه را جدا می‌گیرد: ?page=1..5"""
    case = _case(db, case_id)
    doc = db.get(models.Document, document_id)
    if not doc or doc.case_id != case_id:
        raise HTTPException(404, "مدرک برای این پرونده پیدا نشد")
    if page < 1 or page > doc.page_count:
        raise HTTPException(422, f"این مدرک {doc.page_count} صفحه دارد")
    folder = _folder(case, db)
    name = _safe_name(doc.doc_type) + (f" صفحه {str(page).translate(str.maketrans('0123456789', '۰۱۲۳۴۵۶۷۸۹'))}" if doc.page_count > 1 else "")
    saved = await _save(file, folder / fe.docs_subdir_name(case.level) / name)
    if page == 1:
        doc.file_path = str(saved)
    else:
        doc.pages = {**(doc.pages or {}), str(page): str(saved)}
    doc.status = "UPLOADED" if doc.status in ("MISSING", "REJECTED") else doc.status
    doc.uploaded_at = datetime.now(timezone.utc)
    services.log_action(db, user_id=None, entity_type="documents", entity_id=doc.id, action="DOCUMENT_UPLOADED",
                        detail={"file": saved.name, **({"page": page} if doc.page_count > 1 else {})})
    db.commit()
    db.refresh(doc)
    return doc


# ---------------------------------------------------------------- D-149: مدارک سنجش هر مرحله
SANJESH_DOC_KINDS = ("کارت سنجش", "برگه ثبت‌نام سنجش", "برگه اعلام نتایج سنجش")
SANJESH_STAGE_NAME = {"02": "کاردانی", "03": "کارشناسی", "06": "کارشناسی پیوسته", "04": "کارشناسی ارشد"}


def sanjesh_stages(case: models.Case) -> list[str]:
    """مرحله‌های سنجشِ قرارداد این پرونده: ۰۵ ← کاردانی و کارشناسی (و پیوسته اگر هم‌زمان/دوره‌ی پیوسته/ردیف سنجش پیوسته)؛
    ۰۶ ← پیوسته (و کاردانی/کارشناسی اگر دوره‌اش هست)؛ دیپلم/مهارت سنجش ندارند."""
    if case.level in ("01", "07"):
        return []
    lv = {sp.level for sp in case.service_periods}
    if case.level == "05":
        out = ["02", "03"]
        if case.same_time_peyvaste or "06" in lv or _has_sanjesh_level(case, "06"):
            out.append("06")
        return out
    if case.level == "06":  # D-205: قرارداد پیوسته کاردانی/کارشناسی را هم پوشش می‌دهد
        return [x for x in ("02", "03") if x in lv] + ["06"]
    return [case.level]


def _has_sanjesh_level(case: models.Case, level: str) -> bool:
    from sqlalchemy.orm import object_session
    db = object_session(case)
    return bool(db and db.query(models.SanjeshEntry).filter_by(case_id=case.id, level=level).first())


def sanjesh_doc_type(kind: str, stage: str) -> str:
    return f"{kind} — {SANJESH_STAGE_NAME.get(stage, stage)}"


@router.get("/sanjesh-docs")
def list_sanjesh_docs(case_id: int, db: Session = Depends(get_db)):
    """D-149: سه مدرک سنجش (کارت، برگه ثبت‌نام، برگه نتایج) برای هر مرحله‌ی سنجشِ همین پرونده، جدا از هم.
    این مدارک مال همین پرونده‌اند و به پرونده‌ی ادامه‌ی تحصیل کپی نمی‌شوند."""
    case = _case(db, case_id)
    docs = {d.doc_type: d for d in db.query(models.Document).filter_by(case_id=case.id)}
    return [{"stage": st, "label": SANJESH_STAGE_NAME.get(st, st),
             "items": [{"kind": k, "document_id": docs[t].id if t in docs and docs[t].file_path else None,
                        "uploaded_at": docs[t].uploaded_at if t in docs else None}
                       for k in SANJESH_DOC_KINDS for t in [sanjesh_doc_type(k, st)]]}
            for st in sanjesh_stages(case)]


@router.post("/sanjesh-docs/upload", response_model=schemas.DocumentOut)
async def upload_sanjesh_doc(case_id: int, stage: str = Form(...), kind: str = Form(...), file: UploadFile = File(...),
                             db: Session = Depends(get_db)):
    """D-149: بارگذاری یک مدرک سنجش برای یک مرحله؛ در «سنجش/<مرحله>» پوشه‌ی پرونده. فایل تازه جای قبلی را می‌گیرد
    (فایل قبلی روی دیسک می‌ماند)."""
    case = _case(db, case_id)
    if stage not in sanjesh_stages(case):
        raise HTTPException(422, "این مرحله‌ی سنجش در قرارداد این پرونده نیست")
    if kind not in SANJESH_DOC_KINDS:
        raise HTTPException(422, "نوع مدرک سنجش یکی از این‌هاست: " + "، ".join(SANJESH_DOC_KINDS))
    doc_type = sanjesh_doc_type(kind, stage)
    folder = _folder(case, db)
    saved = await _save(file, folder / "سنجش" / SANJESH_STAGE_NAME[stage] / _safe_name(kind))
    doc = db.query(models.Document).filter_by(case_id=case.id, doc_type=doc_type).first()
    if doc is None:
        doc = models.Document(case_id=case.id, doc_type=doc_type)
        db.add(doc)
    doc.file_path = str(saved)
    doc.status = "UPLOADED"
    doc.uploaded_at = datetime.now(timezone.utc)
    db.flush()
    services.log_action(db, user_id=None, entity_type="documents", entity_id=doc.id, action="DOCUMENT_UPLOADED",
                        detail={"file": saved.name, "sanjesh": SANJESH_STAGE_NAME[stage]})
    db.commit()
    db.refresh(doc)
    return doc


def _doc_path(db: Session, case_id: int, document_id: int, page: int = 1) -> Path:
    doc = db.get(models.Document, document_id)
    stored = doc.page_path(page) if doc and doc.case_id == case_id else None
    if not stored:
        raise HTTPException(404, "برای این مدرک فایلی بارگذاری نشده" if page == 1 else f"صفحه‌ی {page} این مدرک بارگذاری نشده")
    path = Path(stored)
    fe._safe(FILES_ROOT, path)
    if not path.is_file():
        raise HTTPException(404, "فایل روی دیسک پیدا نشد")
    return path


@router.get("/documents/{document_id}/file")
def document_file(case_id: int, document_id: int, as_pdf: bool = False, page: int = 1, db: Session = Depends(get_db)):
    path = _doc_path(db, case_id, document_id, page)
    services.log_file_access(db, entity_type="cases", entity_id=case_id, action="FILE_DOWNLOADED", file=path.name)  # D-113
    return _send(path, as_pdf)


@router.get("/documents/{document_id}/open")
def document_open(case_id: int, document_id: int, request: Request, page: int = 1, db: Session = Depends(get_db)):
    """D-101: باز کردن با برنامه‌ی خود فایل روی همین کامپیوتر (نه دانلود)."""
    path = _doc_path(db, case_id, document_id, page)
    res = launcher.open_on_desktop(request, path)
    services.log_file_access(db, entity_type="cases", entity_id=case_id, action="FILE_OPENED", file=path.name)
    return res


# ---------------------------------------------------------------- حذف مدرکِ اشتباه (D-130)

TRASH_DIR = "_حذف‌شده"


def _to_trash(case: models.Case, path: Path) -> Path:
    """فایل پاک نمی‌شود؛ به «_حذف‌شده/<پوشه‌ی پرونده>/» در ریشه‌ی بایگانی منتقل می‌شود تا اگر اشتباه بود برگردد."""
    fe._safe(FILES_ROOT, path)
    stamp = services.now_tehran().strftime("%Y%m%d-%H%M%S")
    dest = _unique(FILES_ROOT / TRASH_DIR / _safe_name(Path(case.folder_path).name if case.folder_path else f"پرونده {case.id}")
                   / f"{stamp} {path.name}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), str(dest))
    return dest


def _unlink_doc_page(doc: models.Document, page: int) -> None:
    if page == 1:
        doc.file_path = None
    else:
        pages = dict(doc.pages or {})
        pages.pop(str(page), None)
        doc.pages = pages or None
    if not doc.file_path and not doc.pages:
        doc.status, doc.uploaded_at = "MISSING", None


def _same(a: Optional[str], b: Path) -> bool:
    try:
        return bool(a) and Path(a).resolve() == b.resolve()
    except OSError:
        return False


def _unlink_path_everywhere(db: Session, case: models.Case, path: Path) -> list[str]:
    """هر مدرکی که به این فایل اشاره دارد، از آن جدا می‌شود (و اگر صفحه‌ی دیگری ندارد «ناقص» می‌شود)."""
    hit = []
    for d in db.query(models.Document).filter_by(case_id=case.id):
        if _same(d.file_path, path):
            _unlink_doc_page(d, 1)
            hit.append(d.doc_type)
        for k, v in list((d.pages or {}).items()):
            if _same(v, path):
                _unlink_doc_page(d, int(k))
                hit.append(d.doc_type)
    return hit


@router.delete("/documents/{document_id}/file", response_model=schemas.DocumentOut)
def delete_document_file(case_id: int, document_id: int, page: int = 1, db: Session = Depends(get_db)):
    """فایلِ اشتباه بارگذاری‌شده‌ی یک مدرک (یا یک صفحه‌اش) برداشته می‌شود؛ مدرک دوباره «ناقص» می‌شود."""
    case = _case(db, case_id)
    doc = db.get(models.Document, document_id)
    if not doc or doc.case_id != case_id:
        raise HTTPException(404, "مدرک برای این پرونده پیدا نشد")
    stored = doc.page_path(page)
    if not stored:
        raise HTTPException(404, "برای این مدرک (یا این صفحه) فایلی بارگذاری نشده")
    path = Path(stored)
    moved = _to_trash(case, path) if path.is_file() else None
    _unlink_doc_page(doc, page)
    services.log_action(db, user_id=None, entity_type="documents", entity_id=doc.id, action="DOCUMENT_FILE_DELETED",
                        detail={"file": path.name, "page": page, "trash": str(moved) if moved else None})
    out = schemas.DocumentOut.model_validate(doc)
    if doc.status == "MISSING" and (doc.doc_type in (LETTER_TYPE, "مدرک فارغ‌التحصیلی")
                                    or any(doc.doc_type.startswith(k + " — ") for k in SANJESH_DOC_KINDS)):  # جزو چک‌لیست نیستند (D-149)
        db.delete(doc)
    db.commit()
    return out


# ---------------------------------------------------------------- D-134: عکس نامه‌ها (کنار ابر توضیح)
LETTER_TYPE = "نامه"
LETTER_DIR = "نامه ها"


def _letters(db: Session, case_id: int) -> list[models.Document]:
    return (db.query(models.Document).filter(models.Document.case_id == case_id, models.Document.doc_type == LETTER_TYPE,
                                             models.Document.file_path.isnot(None)).order_by(models.Document.id).all())


def _letter_out(d: models.Document) -> dict:
    return {"id": d.id, "name": Path(d.file_path).name, "uploaded_at": d.uploaded_at,
            "is_image": Path(d.file_path).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp")}


@router.get("/letters")
def list_letters(case_id: int, db: Session = Depends(get_db)):
    _case(db, case_id)
    return [_letter_out(d) for d in _letters(db, case_id)]


@router.post("/letters")
async def add_letter(case_id: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    """نامه‌ی لازم (مثلاً معافیت، نامه‌ی دانشگاه) به پوشه‌ی «نامه ها» پرونده و به مدارک اضافه می‌شود؛ هیچ مدرکی عوض نمی‌شود."""
    case = _case(db, case_id)
    folder = _folder(case, db)
    n = len(_letters(db, case_id)) + 1
    saved = await _save(file, folder / LETTER_DIR / f"{LETTER_TYPE} {n}")
    doc = models.Document(case_id=case.id, doc_type=LETTER_TYPE, status="UPLOADED", file_path=str(saved),
                          uploaded_at=datetime.now(timezone.utc))
    db.add(doc)
    db.flush()
    services.log_action(db, user_id=None, entity_type="documents", entity_id=doc.id, action="CASE_LETTER_ADDED", detail={"file": saved.name})
    db.commit()
    return _letter_out(doc)


@router.delete("/letters/{document_id}")
def delete_letter(case_id: int, document_id: int, db: Session = Depends(get_db)):
    case = _case(db, case_id)
    doc = db.get(models.Document, document_id)
    if not doc or doc.case_id != case_id or doc.doc_type != LETTER_TYPE:
        raise HTTPException(404, "نامه پیدا نشد")
    path = Path(doc.file_path) if doc.file_path else None
    moved = _to_trash(case, path) if path and path.is_file() else None
    db.delete(doc)
    services.log_action(db, user_id=None, entity_type="cases", entity_id=case.id, action="FILE_DELETED",
                        detail={"file": path.name if path else None, "documents": [LETTER_TYPE], "trash": str(moved) if moved else None})
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- همه‌ی فایل‌های پوشه

@router.get("/files")
def list_files(case_id: int, db: Session = Depends(get_db)):
    case = _case(db, case_id)
    if not case.folder_path or not Path(case.folder_path).is_dir():
        return {"folder": case.folder_path, "exists": False, "files": []}
    folder = _folder(case)
    files = []
    for p in sorted(folder.rglob("*")):
        if p.is_file():
            st = p.stat()
            rel = str(p.relative_to(folder)).replace("\\", "/")
            files.append({
                "path": rel, "name": p.name, "kind": services.classify_case_file(rel),  # D-119
                "folder": str(p.parent.relative_to(folder)).replace("\\", "/"),
                "size": st.st_size, "modified": datetime.fromtimestamp(st.st_mtime, timezone.utc),
            })
    return {"folder": str(folder), "exists": True, "files": files}


def _case_file(db: Session, case_id: int, path: str) -> Path:
    folder = _folder(_case(db, case_id))
    target = (folder / path).resolve()
    if folder.resolve() not in target.parents or not target.is_file():
        raise HTTPException(404, "فایل پیدا نشد")
    return target


@router.get("/files/download")
def download_file(case_id: int, path: str, as_pdf: bool = False, db: Session = Depends(get_db)):
    target = _case_file(db, case_id, path)
    services.log_file_access(db, entity_type="cases", entity_id=case_id, action="FILE_DOWNLOADED", file=path)  # D-113
    return _send(target, as_pdf)


@router.get("/files/open")
def open_file(case_id: int, path: str, request: Request, db: Session = Depends(get_db)):
    res = launcher.open_on_desktop(request, _case_file(db, case_id, path))
    services.log_file_access(db, entity_type="cases", entity_id=case_id, action="FILE_OPENED", file=path)
    return res


@router.delete("/files")
def delete_file(case_id: int, path: str, db: Session = Depends(get_db)):
    """D-130: حذف فایل اشتباه از «پوشه و اسناد» (به «_حذف‌شده» در ریشه‌ی بایگانی می‌رود، نه پاک شدن کامل)."""
    case = _case(db, case_id)
    target = _case_file(db, case_id, path)
    docs = _unlink_path_everywhere(db, case, target)
    moved = _to_trash(case, target)
    services.log_action(db, user_id=None, entity_type="cases", entity_id=case.id, action="FILE_DELETED",
                        detail={"file": path, "documents": docs, "trash": str(moved)})
    db.commit()
    return {"ok": True, "documents": docs}


@router.post("/files/upload")
async def upload_file(case_id: int, subdir: str = Form(...), file: UploadFile = File(...), db: Session = Depends(get_db)):
    """مثلاً قرارداد امضاشده‌ی اسکن‌شده در «قرارداد» یا فرم امضاشده در «فرم ثبت نام»."""
    if subdir not in SUBDIRS:
        raise HTTPException(422, f"زیرپوشه نامعتبر؛ یکی از: {'، '.join(SUBDIRS)}")
    case = _case(db, case_id)
    folder = _folder(case, db)
    saved = await _save(file, folder / subdir / _safe_name(Path(file.filename or "فایل").stem))
    services.log_action(db, user_id=None, entity_type="cases", entity_id=case.id, action="FILE_UPLOADED",
                        detail={"file": f"{subdir}/{saved.name}"})
    db.commit()
    return {"path": f"{subdir}/{saved.name}"}


# ---------------------------------------------------------------- کنسلی با بارگذاری فسخ‌نامه

@router.post("/cancel-with-letter", response_model=schemas.CancellationOut)
async def cancel_with_letter(
    case_id: int,
    cancel_reason: str = Form(..., min_length=3),
    cancel_date: Optional[str] = Form(None),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """همان کنسلی D-34، ولی فسخ‌نامه‌ی امضاشده مستقیم بارگذاری می‌شود (نه مسیر دستی)."""
    tmp = Path(tempfile.mkdtemp(prefix="fasakh_"))
    try:
        letter = await _save(file, tmp / "فسخ نامه")
        payload = schemas.CancelRequest(cancel_reason=cancel_reason, cancel_date=cancel_date or None,
                                        rescission_letter_path=str(letter))
        return lifecycle.cancel(case_id, payload, db)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

"""
بایگانی و داده‌های قبلی (D-91):
  - مرور پوشه‌ی بایگانی (FILES_ROOT) از داخل سامانه، دانلود، ساخت پوشه و بارگذاری فایل
    — برای گذاشتن مدارک و قراردادهای قدیمی در پوشه‌ی درست هر نفر.
  - اتصال خودکار پوشه‌های قدیمیِ موجود روی دیسک به پرونده‌ها (از روی کد داخل نام پوشه).
  - پوشه‌ی «_اکسل»: اکسل‌های فعلی موسسه آن‌جا می‌مانند؛ هر وقت اصلاحشان کردید،
    «همگام‌سازی» همان تغییرات را روی سامانه می‌نشاند.
"""
import mimetypes
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from .. import auth, importer, launcher, models, services
from ..engines import code_engine
from ..engines import folder_engine as fe
from ..config import FILES_ROOT, SETTINGS_DIR
from ..database import get_db

router = APIRouter(prefix="/archive", tags=["archive"])

EXCEL_DIR_NAME = "_اکسل"
MAX_UPLOAD = 50 * 1024 * 1024
view = auth.require_perm("archive_view")
admin = auth.require_roles("دسترسی_کل")


def _resolve(rel: str) -> Path:
    root = FILES_ROOT.resolve()
    target = (root / (rel or "").strip("/\\")).resolve()
    if target != root and root not in target.parents:
        raise HTTPException(400, "مسیر خارج از بایگانی است")
    hidden = SETTINGS_DIR.resolve()  # مهر و امضای موسسه از راه بایگانی دیده/عوض نمی‌شود
    if target == hidden or hidden in target.parents:
        raise HTTPException(403, "این پوشه فقط از «تنظیمات» در دسترس است")
    return target


def _rel(p: Path) -> str:
    r = str(p.resolve().relative_to(FILES_ROOT.resolve())).replace("\\", "/")
    return "" if r == "." else r


@router.get("", dependencies=[Depends(view)])
def browse(path: str = "", db: Session = Depends(get_db)):
    FILES_ROOT.mkdir(parents=True, exist_ok=True)
    d = _resolve(path)
    if not d.is_dir():
        raise HTTPException(404, "پوشه پیدا نشد")
    linked = {str(Path(c.folder_path).resolve()): c.id for c in db.query(models.Case).filter(models.Case.folder_path.is_not(None))}
    items = []
    for p in sorted(d.iterdir(), key=lambda x: (not x.is_dir(), x.name)):
        if p.name.startswith(".") or p.resolve() == SETTINGS_DIR.resolve():
            continue
        st = p.stat()
        items.append({
            "name": p.name, "path": _rel(p), "is_dir": p.is_dir(), "size": None if p.is_dir() else st.st_size,
            "modified": datetime.fromtimestamp(st.st_mtime, timezone.utc),
            "case_id": linked.get(str(p.resolve())),
        })
    return {"root": str(FILES_ROOT), "path": _rel(d), "items": items}


@router.get("/file", dependencies=[Depends(view)])
def download(path: str, as_pdf: bool = False):
    from ..preview import preview_or_original
    f = _resolve(path)
    if not f.is_file():
        raise HTTPException(404, "فایل پیدا نشد")
    f, name = preview_or_original(f, as_pdf)  # D-117
    media = mimetypes.guess_type(name)[0] or "application/octet-stream"
    return FileResponse(f, media_type=media, headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(name)}"})


@router.get("/open", dependencies=[Depends(view)])
def open_file(path: str, request: Request):
    """D-101: باز کردن با برنامه‌ی خود فایل روی همین کامپیوتر."""
    f = _resolve(path)
    if not f.is_file():
        raise HTTPException(404, "فایل پیدا نشد")
    return launcher.open_on_desktop(request, f)


@router.post("/folder", dependencies=[Depends(admin)])
def make_folder(path: str = Form(""), name: str = Form(...)):
    clean = re.sub(r'[\\/:*?"<>|]+', " ", name).strip()
    if not clean:
        raise HTTPException(422, "نام پوشه خالی است")
    d = _resolve(path) / clean
    if d.exists():
        raise HTTPException(409, "این پوشه از قبل هست")
    d.mkdir(parents=True)
    return {"path": _rel(d)}


@router.post("/upload", dependencies=[Depends(admin)])
async def upload(path: str = Form(""), files: list[UploadFile] = File(...)):
    d = _resolve(path)
    if not d.is_dir():
        raise HTTPException(404, "پوشه پیدا نشد")
    saved = []
    for f in files:
        name = re.sub(r'[\\/:*?"<>|]+', " ", Path(f.filename or "file").name).strip() or "file"
        data = await f.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, f"«{name}» بیشتر از ۵۰ مگابایت است")
        target = d / name
        i = 2
        while target.exists():
            target = d / f"{Path(name).stem} ({i}){Path(name).suffix}"
            i += 1
        target.write_bytes(data)
        saved.append(_rel(target))
    return {"saved": saved}


# ---------------------------------------------------------------- اتصال پوشه‌های قدیمی

CODE_IN_NAME = re.compile(r"(?<!\d)(\d{10,11})(?!\d)")


def _scan_folders(max_depth: int = 6) -> dict[str, list[Path]]:
    """کد موسسه → پوشه‌هایی که نامشان آن کد را دارد (به‌جز فارغ‌التحصیل/کنسلی و پوشه‌های «_»)."""
    found: dict[str, list[Path]] = {}
    root = FILES_ROOT
    if not root.is_dir():
        return found

    def walk(d: Path, depth: int):
        if depth > max_depth:
            return
        try:
            children = [c for c in d.iterdir() if c.is_dir()]
        except OSError:
            return
        for c in children:
            if c.name.startswith(("_", ".")) or c.name in ("فارغ التحصیل ها", "کنسلی ها", "راکد ها"):
                continue
            m = CODE_IN_NAME.search(services_digits(c.name))
            if m:
                found.setdefault(m.group(1), []).append(c)
            else:
                walk(c, depth + 1)

    walk(root, 0)
    return found


def services_digits(text: str) -> str:
    return text.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))


@router.post("/link-folders", dependencies=[Depends(admin)])
def link_folders(apply: bool = Form(False), db: Session = Depends(get_db)):
    """پرونده‌های کددار بدون پوشه (یا پوشه‌ی جابه‌جاشده) → پوشه‌ی موجود روی دیسک با همان کد."""
    found = _scan_folders()
    linked, ambiguous, missing = [], [], 0
    for case in db.query(models.Case).filter((models.Case.institute_code.is_not(None)) | (models.Case.agency_code.is_not(None))):
        if case.folder_path and Path(case.folder_path).is_dir():
            continue
        code = case.institute_code or case.agency_code
        hits = found.get(code, [])
        name = f"{case.person.first_name} {case.person.last_name}"
        if len(hits) == 1:
            linked.append({"case_id": case.id, "name": name, "code": code, "folder": _rel(hits[0])})
            if apply:
                case.folder_path = str(hits[0])
                services.log_action(db, user_id=None, entity_type="cases", entity_id=case.id, action="FOLDER_LINKED",
                                    detail={"folder": str(hits[0])})
        elif len(hits) > 1:
            ambiguous.append({"case_id": case.id, "name": name, "code": code, "folders": [_rel(h) for h in hits]})
        else:
            missing += 1
    if apply:
        db.commit()
    return {"applied": apply, "linked": linked, "ambiguous": ambiguous, "without_folder": missing}


# ---------------------------------------------------------------- همگام‌سازی از پوشه‌ی «_اکسل»

@router.get("/excel", dependencies=[Depends(view)])
def excel_files():
    """D-197: فقط اکسل «سامانه دانشیار» (خروجی سامانه)."""
    from .. import excel_writeback
    files = excel_writeback.target_files()
    return {"folder": str(FILES_ROOT / EXCEL_DIR_NAME), "path": EXCEL_DIR_NAME,
            "files": [{"name": p.name, "modified": datetime.fromtimestamp(p.stat().st_mtime, timezone.utc), "size": p.stat().st_size} for p in files]}


@router.get("/excel/mirror", dependencies=[Depends(view)])
def excel_mirror_download():
    """D-197: دانلود اکسل «سامانه دانشیار»."""
    from urllib.parse import quote
    from fastapi.responses import FileResponse
    from .. import excel_writeback
    p = excel_writeback.mirror_path()
    if not p.is_file():
        raise HTTPException(404, "اکسل هنوز ساخته نشده؛ «بازسازی همین حالا» را بزنید")
    return FileResponse(p, filename=p.name, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(p.name)}"})


@router.post("/excel/sync", dependencies=[Depends(admin)])
def excel_sync():
    """D-197: اکسل دیگر مبنا نیست و از آن چیزی به سامانه خوانده نمی‌شود؛ اصلاح‌ها فقط در خود سامانه."""
    raise HTTPException(410, "خواندن از اکسل برداشته شد: اکسل «سامانه دانشیار» فقط خروجی سامانه است؛ اصلاح را در خود سامانه انجام دهید")


# ---------------------------------------------------------------- ساخت پوشه برای همه‌ی پرونده‌ها و کدهای قبلی (D-92)

def _excel_files() -> list[Path]:
    from .. import excel_writeback  # D-197: اکسل خروجیِ خود سامانه منبع کد نیست
    d = FILES_ROOT / EXCEL_DIR_NAME
    return [p for p in sorted(d.glob("*.xls[xm]")) if not p.name.startswith("~$") and p.name != excel_writeback.MIRROR_NAME] if d.is_dir() else []


def _entry_year(case: models.Case) -> Optional[int]:
    years = [sp.entry_year for sp in case.service_periods if sp.entry_year]
    return min(years) if years else None


@router.post("/create-folders", dependencies=[Depends(admin)])
def create_folders(apply: bool = Form(False), archive_codes: bool = Form(True), db: Session = Depends(get_db)):
    """
    برای هر پرونده‌ای که پوشه ندارد: اگر پوشه‌ای با کدش روی دیسک هست وصل می‌شود، وگرنه ساخته می‌شود
    (با کد: مسیر استاندارد؛ بدون کد: سال ورود/مقطع/«نام (کد ملی …)»؛ کنسلی‌ها در «کنسلی ها»).
    archive_codes: برای کدهای اکسل بایگانیِ «_اکسل» که هنوز پرونده ندارند هم پوشه ساخته می‌شود (فقط روی دیسک).
    هیچ پوشه یا فایل موجودی جابه‌جا یا پاک نمی‌شود.
    """
    FILES_ROOT.mkdir(parents=True, exist_ok=True)
    on_disk = _scan_folders()
    rep = {"applied": apply, "linked_existing": 0, "created_with_code": 0, "created_without_code": 0,
           "archive_only": 0, "already_ok": 0, "skipped": [], "samples": []}

    def sample(kind, name, path):
        if len(rep["samples"]) < 40:
            rep["samples"].append({"kind": kind, "name": name, "folder": _rel(path) if path.is_absolute() else str(path)})

    cases = db.query(models.Case).all()
    for case in cases:
        if case.folder_path and Path(case.folder_path).is_dir():
            rep["already_ok"] += 1
            continue
        p = case.person
        name = f"{p.first_name} {p.last_name}"
        code = case.institute_code or case.agency_code
        if code and len(on_disk.get(code, [])) == 1:
            path = on_disk[code][0]
            rep["linked_existing"] += 1
            sample("وصل به پوشه‌ی موجود", name, path)
        else:
            kw = dict(first_name=p.first_name, last_name=p.last_name, level=case.level, cancelled=case.status == "CANCELLED")
            if case.agency_id is not None and case.agency:
                kw.update(agency_name=case.agency.name, agency_code=case.agency.code)
            try:
                path = fe.legacy_folder_path(FILES_ROOT, code=code, year=_entry_year(case), national_id=p.national_id, **kw)
            except fe.FolderError as e:
                rep["skipped"].append({"case_id": case.id, "name": name, "reason": str(e)})
                continue
            rep["created_with_code" if code else "created_without_code"] += 1
            sample("ساخت (با کد)" if code else "ساخت (بدون کد)", name, path)
            if apply:
                fe.ensure_case_folder(path, case.level)
        if apply:
            case.folder_path = str(path)
            services.log_action(db, user_id=None, entity_type="cases", entity_id=case.id, action="FOLDER_CREATED",
                                detail={"folder_path": str(path), "bulk": True})

    if archive_codes:
        known = {c for case in cases for c in (case.institute_code, case.agency_code) if c}
        agencies = {a.code: a for a in db.query(models.Agency).all()}
        try:
            rows = importer.archive_code_rows(_excel_files())
        except Exception as e:
            rows = []
            rep["skipped"].append({"case_id": None, "name": "اکسل بایگانی", "reason": f"خوانده نشد: {e}"})
        seen = set()
        for r in rows:
            code = r["code"]
            if code in known or code in seen or code in on_disk:
                continue
            seen.add(code)
            try:
                parsed = code_engine.parse(code)
                first, _, last = r["name"].partition(" ")
                kw = {}
                if len(code) == 10:
                    ag = agencies.get(parsed.agency)
                    if ag is None:
                        raise fe.FolderError(f"نمایندگی {parsed.agency} در تنظیمات تعریف نشده")
                    kw = dict(agency_name=ag.name, agency_code=ag.code)
                path = fe.case_folder_path(FILES_ROOT, first_name=first, last_name=last or "-", code=code, level=parsed.level, **kw)
            except (fe.FolderError, code_engine.CodeError) as e:
                rep["skipped"].append({"case_id": None, "name": r["name"], "reason": f"کد {code}: {e}"})
                continue
            rep["archive_only"] += 1
            sample("ساخت از اکسل بایگانی (هنوز پرونده ندارد)", r["name"], path)
            if apply:
                fe.ensure_case_folder(path, parsed.level)
    if apply:
        db.commit()
    rep["skipped"] = rep["skipped"][:200]
    return rep


@router.post("/scan-documents", dependencies=[Depends(admin)])
def scan_documents(apply: bool = Form(False), db: Session = Depends(get_db)):
    """
    D-119: مدارکی که دستی در پوشه‌ها گذاشته شده‌اند روی چک‌لیست مدارک پرونده می‌نشینند.
    همه‌ی زیرپوشه‌ها گشته می‌شوند؛ پرونده‌ای که پوشه‌اش وصل نیست، اگر پوشه‌ای با کد موسسه یا کد ملی‌اش
    روی دیسک باشد، اول وصل می‌شود. پیش‌نمایش هیچ چیزی را ذخیره نمی‌کند و می‌گوید چه فایل‌هایی شناخته نشد و چرا.
    """
    found, report = [], {}
    folders = _scan_folders()
    linked, no_folder, scanned = [], 0, 0
    for case in db.query(models.Case).all():
        name = f"{case.person.first_name} {case.person.last_name}"
        if not (case.folder_path and Path(case.folder_path).is_dir()):
            keys = [k for k in (case.institute_code, case.agency_code, case.person.national_id) if k]
            hits = list({str(h): h for k in keys for h in folders.get(k, [])}.values())
            if len(hits) != 1:
                no_folder += 1
                continue
            case.folder_path = str(hits[0])
            linked.append({"case_id": case.id, "name": name, "folder": _rel(hits[0])})
            if apply:
                services.log_action(db, user_id=None, entity_type="cases", entity_id=case.id, action="FOLDER_LINKED",
                                    detail={"folder": str(hits[0]), "by": "scan-documents"})
        scanned += 1
        rep: dict = {}
        for f in services.scan_case_documents(db, case, apply, rep):
            f["name"] = name
            found.append(f)
        for k in ("other", "unknown"):
            for x in rep.get(k, []):
                x["name"] = name
                report.setdefault(k, []).append(x)
    if apply:
        services.log_action(db, user_id=None, entity_type="documents", entity_id=0, action="DOCUMENTS_SCANNED",
                            detail={"count": len(found), "linked": len(linked)})
        db.commit()
    else:
        db.rollback()
    other = report.get("other", [])
    return {"applied": apply, "found": len(found), "cases": len({f["case_id"] for f in found}), "items": found[:500],
            "scanned_cases": scanned, "without_folder": no_folder, "linked": linked[:300], "linked_count": len(linked),
            "other": other[:500], "other_counts": {k: sum(1 for x in other if x["kind"] == k) for k in sorted({x["kind"] for x in other})},
            "unknown": report.get("unknown", [])[:500], "unknown_count": len(report.get("unknown", []))}


# ---------------------------------------------------------------- D-120: پوشه‌ی کنسلی‌ها و راکدها سر جای خودشان
@router.post("/space-folders", dependencies=[Depends(admin)])
def space_folders(apply: bool = Form(False), db: Session = Depends(get_db)):
    """
    پرونده‌های کنسل/راکدی که پوشه‌شان هنوز سر جای اصلی است (کنسلی‌های قدیمی، راکدهای پیش از D-120، ورود از اکسل):
    کل پوشه به «<سال>/کنسلی ها» یا «<سال>/راکد ها» منتقل می‌شود؛ برای برگشت، جای قبلی ثبت می‌شود.
    """
    items, errors = [], []
    for case in db.query(models.Case).filter(models.Case.status.in_(("CANCELLED", "DORMANT"))).all():
        space = "dormant" if case.status == "DORMANT" else "cancel"
        if not case.folder_path or not Path(case.folder_path).is_dir() or services.in_space_folder(case, space):
            continue
        name = f"{case.person.first_name} {case.person.last_name}"
        item = {"case_id": case.id, "name": name, "space": space, "from": _rel(Path(case.folder_path))}
        if apply:
            try:
                src, dest = services.move_case_folder_to_space(db, case, space)
            except Exception as e:  # noqa: BLE001 — یک پوشه‌ی قفل نباید بقیه را نگه دارد
                errors.append({**item, "error": str(e)})
                continue
            item["to"] = _rel(dest)
            w = (db.query(models.Withdrawal).filter_by(case_id=case.id, status="APPROVED")
                 .order_by(models.Withdrawal.id.desc()).first())
            if w is not None:
                st = dict(w.prev_state or {})
                st.setdefault("previous_folder", str(src))
                st["new_folder"] = str(dest)
                w.prev_state = st
            canc = db.query(models.Cancellation).filter_by(case_id=case.id).order_by(models.Cancellation.id.desc()).first()
            if canc is not None and not canc.previous_folder_path:
                canc.previous_folder_path = str(src)
        items.append(item)
    if apply:
        db.commit()
    return {"applied": apply, "count": len(items), "cancel": sum(1 for x in items if x["space"] == "cancel"),
            "dormant": sum(1 for x in items if x["space"] == "dormant"), "items": items[:500], "errors": errors}


# ---------------------------------------------------------------- D-123: نوشتن تغییرهای سامانه در اکسل‌های موسسه
@router.get("/excel/writeback", dependencies=[Depends(view)])
def excel_writeback_status(db: Session = Depends(get_db)):
    from .. import excel_writeback
    return excel_writeback.status(db)


@router.post("/excel/writeback", dependencies=[Depends(admin)])
def excel_writeback_now():
    """D-197: همین حالا اکسل «سامانه دانشیار» را از روی سامانه از نو بساز."""
    from .. import excel_writeback
    from ..database import SessionLocal
    rep = excel_writeback.process(SessionLocal, force=True)
    return rep

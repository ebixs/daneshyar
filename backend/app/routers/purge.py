"""
D-94: حذف کامل یک دانشجو / دانش‌آموز — فقط مالک سامانه.

همه‌چیزِ آن شخص از دیتابیس پاک می‌شود: خودِ شخص، همه‌ی پرونده‌هایش، قراردادها و اقساط،
دوره‌های خدمت و ترم‌ها، مدارک، فارغ‌التحصیلی/کنسلی، ردیف‌های سنجش و تاریخچه‌ی همین پرونده‌ها.
فقط یک خط «حذف کامل» (بدون کد ملی) در گزارش فعالیت می‌ماند که چه کسی و کی پاک کرد.

پوشه‌ی بایگانی (اگر خواسته شود) پاک نمی‌شود بلکه به «_حذف‌شده‌ها» منتقل می‌شود تا اگر اشتباه بود
برگردد؛ هر وقت خواستید آن پوشه را خودتان خالی کنید.
"""
import shutil
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from .. import auth, models, services
from ..config import FILES_ROOT
from ..database import get_db
from ..engines import folder_engine as fe

router = APIRouter(prefix="/people/{person_id}", tags=["purge"])
entry_router = APIRouter(prefix="/sanjesh/entries/{entry_id}", tags=["purge"])  # D-101: حذف از صفحه‌ی سنجش
TRASH_DIR = "_حذف‌شده‌ها"


def _plan(db: Session, person: models.Person) -> dict:
    cases = db.query(models.Case).filter_by(person_id=person.id).all()
    case_ids = [c.id for c in cases]
    entries = db.query(models.SanjeshEntry).filter(
        (models.SanjeshEntry.person_id == person.id)
        | (models.SanjeshEntry.national_id == person.national_id)
        | (models.SanjeshEntry.case_id.in_(case_ids or [-1]))
    ).all()
    folders = []
    for c in cases:
        if c.folder_path and Path(c.folder_path).is_dir():
            folders.append(Path(c.folder_path))
            # کپیِ «فارغ التحصیل ها» با همان نام پوشه (D-33)
            for year_dir in FILES_ROOT.iterdir() if FILES_ROOT.is_dir() else []:
                g = year_dir / fe.GRADUATES_DIR / Path(c.folder_path).name
                if g.is_dir():
                    folders.append(g)
    return {"cases": cases, "entries": entries, "folders": folders}


@router.get("/purge-preview", dependencies=[Depends(auth.require_owner)])
def purge_preview(person_id: int, db: Session = Depends(get_db)):
    person = db.get(models.Person, person_id)
    if not person:
        raise HTTPException(404, "شخص پیدا نشد")
    return _preview(db, person)


def _preview(db: Session, person: models.Person) -> dict:
    p = _plan(db, person)
    return {
        "entry_only": False,
        "full_name": f"{person.first_name} {person.last_name}",
        "national_id": person.national_id,
        "cases": [{"id": c.id, "level": c.level, "code": c.institute_code or c.agency_code, "status": c.status} for c in p["cases"]],
        "contracts": sum(len(c.contracts) for c in p["cases"]),
        "documents": sum(len(c.documents) for c in p["cases"]),
        "sanjesh_entries": len(p["entries"]),
        "folders": [str(f.relative_to(FILES_ROOT)).replace("\\", "/") if FILES_ROOT in f.parents else str(f) for f in p["folders"]],
    }


@router.delete("/purge")
def purge_person(
    person_id: int,
    confirm: str = Query("", description="D-103: دیگر لازم نیست (فقط مالک سامانه)"),
    remove_folder: bool = Query(False),
    me: models.User = Depends(auth.require_owner),
    db: Session = Depends(get_db),
):
    person = db.get(models.Person, person_id)
    if not person:
        raise HTTPException(404, "شخص پیدا نشد")
    return _purge(db, person, confirm, remove_folder, me)


def _purge(db: Session, person: models.Person, confirm: str, remove_folder: bool, me: models.User) -> dict:
    # D-103: تأیید با کد ملی برداشته شد؛ اگر فرستاده شود و غلط باشد هنوز جلوی اشتباه را می‌گیرد
    if confirm.strip() and services_digits(confirm) != person.national_id:
        raise HTTPException(422, "کد ملی واردشده با این شخص یکی نیست")
    p = _plan(db, person)
    name = f"{person.first_name} {person.last_name}"
    codes = [c.institute_code or c.agency_code for c in p["cases"] if c.institute_code or c.agency_code]
    case_ids = [c.id for c in p["cases"]]
    doc_ids = [d.id for c in p["cases"] for d in c.documents]
    contract_ids = [k.id for c in p["cases"] for k in c.contracts]

    # پوشه‌ها اول (اگر جابه‌جایی شکست بخورد، چیزی از دیتابیس پاک نشده)
    moved = []
    if remove_folder and p["folders"]:
        trash = FILES_ROOT / TRASH_DIR / f"{datetime.now():%Y-%m-%d_%H%M%S} {fe.clean_name(name)}"
        trash.mkdir(parents=True, exist_ok=True)
        try:
            for i, f in enumerate(p["folders"]):
                fe._safe(FILES_ROOT, f)
                dest = trash / (f.name if i == 0 else f"{f.name} ({f.parent.name})")
                shutil.move(str(f), str(dest))
                moved.append((f, dest))
        except Exception as e:
            for src, dest in reversed(moved):  # برگرداندن
                shutil.move(str(dest), str(src))
            raise HTTPException(500, f"جابه‌جایی پوشه ممکن نشد؛ چیزی پاک نشد: {e}")

    try:
        for e in p["entries"]:
            db.delete(e)
        db.flush()
        db.query(models.SanjeshEntry).filter(models.SanjeshEntry.transferred_period_id.in_(
            [sp.id for c in p["cases"] for sp in c.service_periods] or [-1])).update({"transferred_period_id": None}, synchronize_session=False)
        db.query(models.Graduation).filter(models.Graduation.case_id.in_(case_ids or [-1])).delete(synchronize_session=False)
        db.query(models.Cancellation).filter(models.Cancellation.case_id.in_(case_ids or [-1])).delete(synchronize_session=False)
        for c in p["cases"]:
            db.delete(c)  # قرارداد/اقساط، دوره‌ی خدمت/ترم، مدارک با cascade
        db.flush()
        for etype, ids in (("cases", case_ids), ("people", [person.id]), ("documents", doc_ids), ("contracts", contract_ids)):
            if ids:
                db.query(models.AuditLog).filter(models.AuditLog.entity_type == etype, models.AuditLog.entity_id.in_(ids)).delete(synchronize_session=False)
        db.delete(person)
        services.log_action(db, user_id=me.id, entity_type="people", entity_id=0, action="PERSON_PURGED",
                            detail={"name": name, "codes": codes, "cases": len(case_ids), "folders_moved": len(moved)})
        db.commit()
    except Exception:
        db.rollback()
        for src, dest in reversed(moved):
            shutil.move(str(dest), str(src))
        raise
    return {"purged": True, "name": name, "cases": len(case_ids), "sanjesh_entries": len(p["entries"]),
            "folders_moved": [str(d.relative_to(FILES_ROOT)).replace("\\", "/") for _, d in moved]}


def services_digits(s: str) -> str:
    return (s or "").strip().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))


# ---------------------------------------------------------------- D-101: از صفحه‌ی سنجش
def _entry_person(db: Session, entry: models.SanjeshEntry):
    if entry.person_id:
        return db.get(models.Person, entry.person_id)
    if entry.case_id and entry.case:
        return entry.case.person
    return db.query(models.Person).filter_by(national_id=entry.national_id).first() if entry.national_id else None


def _entry(db: Session, entry_id: int) -> models.SanjeshEntry:
    e = db.get(models.SanjeshEntry, entry_id)
    if not e:
        raise HTTPException(404, "ردیف سنجش پیدا نشد")
    return e


@entry_router.get("/purge-preview", dependencies=[Depends(auth.require_owner)])
def entry_purge_preview(entry_id: int, db: Session = Depends(get_db)):
    """اگر این داوطلب در سامانه شخص/پرونده دارد → همان حذف کامل؛ وگرنه فقط همین ردیف سنجش."""
    e = _entry(db, entry_id)
    person = _entry_person(db, e)
    if person:
        return _preview(db, person)
    return {"entry_only": True, "full_name": e.full_name, "national_id": e.national_id, "cases": [], "contracts": 0,
            "documents": 0, "sanjesh_entries": 1, "folders": []}


@entry_router.delete("/purge")
def entry_purge(
    entry_id: int,
    confirm: str = Query(""),
    remove_folder: bool = Query(False),
    me: models.User = Depends(auth.require_owner),
    db: Session = Depends(get_db),
):
    e = _entry(db, entry_id)
    person = _entry_person(db, e)
    if person:
        return _purge(db, person, confirm, remove_folder, me)
    if confirm.strip() and services_digits(confirm) != (e.national_id or ""):
        raise HTTPException(422, "کد ملی واردشده با این داوطلب یکی نیست")
    name = e.full_name
    db.delete(e)
    services.log_action(db, user_id=me.id, entity_type="sanjesh_entries", entity_id=0, action="PERSON_PURGED",
                        detail={"name": name, "codes": [], "cases": 0, "folders_moved": 0})
    db.commit()
    return {"purged": True, "name": name, "cases": 0, "sanjesh_entries": 1, "folders_moved": []}

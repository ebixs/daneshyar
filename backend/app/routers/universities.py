"""
D-110: دانشگاه‌های طرف قرارداد.
فهرست را همه می‌بینند (برای انتخاب در سنجش و پرونده)؛ افزودن، ویرایش، غیرفعال و حذف فقط مدیر و دسترسی کل.
«پیشنهادها»: نام دانشگاه‌هایی که در داده‌ها (اکسل واردشده، سنجش، دوره‌های خدمت) هست ولی هنوز در فهرست نیست.
"""
from collections import Counter
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import auth, models, services
from ..database import get_db

router = APIRouter(prefix="/universities", tags=["universities"])
admin = auth.require_perm("settings")
SYSTEMS = ("علمی‌کاربردی", "غیرانتفاعی", "")


class UniIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    education_system: Optional[str] = ""
    city: Optional[str] = None
    active: bool = True
    staff_officer_id: Optional[int] = None  # D-128: کارشناس ستادیِ دانشجوهای این دانشگاه
    staff_officer2_id: Optional[int] = None  # D-138: کارشناس ستادی دوم (اختیاری)
    staff_officer3_id: Optional[int] = None  # D-138: کارشناس ستادی سوم (اختیاری)


def _out(u: models.University) -> dict:
    so = u.staff_officer if u.staff_officer_id else None
    so2 = u.staff_officer2 if u.staff_officer2_id else None
    so3 = u.staff_officer3 if u.staff_officer3_id else None
    return {"id": u.id, "name": u.name, "education_system": u.education_system or "", "city": u.city, "active": u.active,
            "is_schools": bool(u.is_schools),  # D-139
            "staff_officer_id": u.staff_officer_id, "staff_officer_name": so.full_name if so else None,
            "staff_officer2_id": u.staff_officer2_id, "staff_officer2_name": so2.full_name if so2 else None,
            "staff_officer3_id": u.staff_officer3_id, "staff_officer3_name": so3.full_name if so3 else None}


def _check_staff(db: Session, uid: Optional[int]) -> Optional[int]:
    if not uid:
        return None
    u = db.get(models.User, uid)
    if not u or u.deleted_at is not None or not u.active:
        raise HTTPException(422, "کارشناس ستادی پیدا نشد (یا غیرفعال است)")
    if u.role != "کارشناس":
        raise HTTPException(422, "کارشناس ستادی باید از میان کارشناس‌ها انتخاب شود")
    return u.id


def _staff_slots(db: Session, payload: "UniIn") -> list:
    """D-138: تا سه کارشناس ستادی؛ تکراری پذیرفته نمی‌شود و جای خالی وسط نمی‌ماند (دومی به جای اولِ خالی می‌آید)."""
    ids = [i for i in (_check_staff(db, x) for x in (payload.staff_officer_id, payload.staff_officer2_id, payload.staff_officer3_id)) if i]
    if len(set(ids)) != len(ids):
        raise HTTPException(422, "یک کارشناس را نمی‌توان دو بار برای یک دانشگاه انتخاب کرد")
    return ids + [None] * (3 - len(ids))


def _in_use(db: Session) -> Counter:
    c = Counter()
    for (n,) in db.query(models.ServicePeriod.accepted_university).filter(models.ServicePeriod.accepted_university.isnot(None),
                                                                       models.ServicePeriod.level.notin_(services.SCHOOL_LEVELS)):  # D-141: مدرسه دانشگاه نیست
        c[n.strip()] += 1
    for (n,) in db.query(models.SanjeshEntry.accepted_university).filter(models.SanjeshEntry.accepted_university.isnot(None)):
        c[n.strip()] += 1
    for (n,) in db.query(models.SanjeshEntry.university).filter(models.SanjeshEntry.university.isnot(None)):
        c[n.strip()] += 1
    return c


@router.get("")
def list_universities(db: Session = Depends(get_db)):
    used = {services.uni_key(k): v for k, v in _in_use(db).items()}
    schools = db.query(models.Case).filter(models.Case.level.in_(services.SCHOOL_LEVELS),
                                          models.Case.status.in_(("SANJESH", "ACTIVE", "DORMANT"))).count()
    rows = db.query(models.University).order_by(models.University.active.desc(), models.University.name).all()
    rows.sort(key=lambda u: not u.is_schools)  # D-139: «مدارس» بالای فهرست
    return [{**_out(u), "used": schools if u.is_schools else used.get(services.uni_key(u.name), 0)} for u in rows]


@router.get("/in-use")
def in_use(db: Session = Depends(get_db)):
    """همه‌ی نام‌های دانشگاهِ به‌کاررفته در داده‌ها + فهرست قرارداد (برای فیلتر پرونده‌ها)."""
    names = {services.uni_key(u.name): u.name for u in db.query(models.University) if not u.is_schools}
    for n in _in_use(db):
        names.setdefault(services.uni_key(n), n)
    return sorted(names.values())


@router.get("/suggestions", dependencies=[Depends(admin)])
def suggestions(db: Session = Depends(get_db)):
    have = {services.uni_key(u.name) for u in db.query(models.University)}  # «مدارس» هم: پیشنهاد نشود
    return [{"name": n, "count": c} for n, c in _in_use(db).most_common() if services.uni_key(n) not in have and n]


def _fill_system(db: Session, u: models.University) -> int:
    """D-117: نظام آموزشی این دانشگاه روی دوره‌های خدمت و ردیف‌های سنجشی که نظامشان خالی/«ندارد» است می‌نشیند."""
    if not u.education_system:
        return 0
    key, n = services.uni_key(u.name), 0
    for sp in db.query(models.ServicePeriod).filter(models.ServicePeriod.accepted_university.isnot(None)):
        if services.uni_key(sp.accepted_university) == key and (sp.education_system or "ندارد") == "ندارد":
            sp.education_system = u.education_system
            n += 1
            if sp.case and (sp.case.education_system or "ندارد") == "ندارد":
                sp.case.education_system = u.education_system
    for e in db.query(models.SanjeshEntry):
        name = e.accepted_university or e.university
        if name and services.uni_key(name) == key and (e.education_system or "ندارد") == "ندارد":
            e.education_system = u.education_system
            n += 1
    return n


def _dupe(db: Session, name: str, except_id: Optional[int] = None):
    for u in db.query(models.University):
        if u.id != except_id and services.uni_key(u.name) == services.uni_key(name):
            raise HTTPException(409, f"«{u.name}» از قبل در فهرست هست")


@router.post("")
def create(payload: UniIn, me: models.User = Depends(admin), db: Session = Depends(get_db)):
    if payload.education_system not in SYSTEMS:
        raise HTTPException(422, "نظام آموزشی نامعتبر")
    name = " ".join(payload.name.split())
    _dupe(db, name)
    s1, s2, s3 = _staff_slots(db, payload)
    u = models.University(name=name, education_system=payload.education_system or None, city=payload.city, active=payload.active,
                          staff_officer_id=s1, staff_officer2_id=s2, staff_officer3_id=s3)
    db.add(u)
    db.flush()
    filled = _fill_system(db, u)
    services.assign_staff_officers(db)  # D-128
    services.log_action(db, user_id=me.id, entity_type="universities", entity_id=u.id, action="UNIVERSITY_ADDED", detail={"name": name, "filled": filled})
    db.commit()
    return {**_out(u), "filled": filled}


@router.put("/{uid}")
def update(uid: int, payload: UniIn, me: models.User = Depends(admin), db: Session = Depends(get_db)):
    u = db.get(models.University, uid)
    if not u:
        raise HTTPException(404, "دانشگاه پیدا نشد")
    if u.is_schools:  # D-139: «مدارس» فقط کارشناس ستادی می‌گیرد؛ نام و نظامش ثابت است و غیرفعال نمی‌شود
        old_staff = u.staff_ids
        u.staff_officer_id, u.staff_officer2_id, u.staff_officer3_id = _staff_slots(db, payload)
        db.flush()
        assigned = services.assign_staff_officers(db)
        services.log_action(db, user_id=me.id, entity_type="universities", entity_id=u.id, action="UNIVERSITY_UPDATED",
                            detail={"from": u.name, "to": u.name, "staff_officer": [old_staff, u.staff_ids], "assigned": assigned})
        db.commit()
        return {**_out(u), "filled": 0, "assigned": assigned}
    name = " ".join(payload.name.split())
    _dupe(db, name, uid)
    old = u.name
    u.name, u.education_system, u.city, u.active = name, payload.education_system or None, payload.city, payload.active
    old_staff = u.staff_ids
    u.staff_officer_id, u.staff_officer2_id, u.staff_officer3_id = _staff_slots(db, payload)
    if old != name:  # نام اصلاح شد: همه‌ی داده‌های قبلی هم با نام تازه
        db.query(models.ServicePeriod).filter_by(accepted_university=old).update({"accepted_university": name})
        db.query(models.SanjeshEntry).filter_by(accepted_university=old).update({"accepted_university": name})
        db.query(models.SanjeshEntry).filter_by(university=old).update({"university": name})
    filled = _fill_system(db, u)
    db.flush()
    assigned = services.assign_staff_officers(db)  # D-128: همه‌ی دانشجوهای این دانشگاه
    services.log_action(db, user_id=me.id, entity_type="universities", entity_id=u.id, action="UNIVERSITY_UPDATED",
                        detail={"from": old, "to": name, "active": payload.active, "filled": filled,
                                "staff_officer": [old_staff, u.staff_ids], "assigned": assigned})
    db.commit()
    return {**_out(u), "filled": filled, "assigned": assigned}


@router.delete("/{uid}")
def delete(uid: int, me: models.User = Depends(admin), db: Session = Depends(get_db)):
    """از فهرست برداشته می‌شود؛ نام دانشگاه روی پرونده‌ها و ردیف‌های قبلی می‌ماند."""
    u = db.get(models.University, uid)
    if not u:
        raise HTTPException(404, "دانشگاه پیدا نشد")
    if u.is_schools:
        raise HTTPException(409, "«مدارس» حذف نمی‌شود؛ فقط کارشناس‌های ستادی‌اش را عوض کنید")
    services.log_action(db, user_id=me.id, entity_type="universities", entity_id=u.id, action="UNIVERSITY_REMOVED", detail={"name": u.name})
    db.delete(u)
    db.commit()
    return {"deleted": True}

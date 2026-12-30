import io
import mimetypes
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import auth, models, schemas, services
from ..database import get_db

router = APIRouter(prefix="/people", tags=["people"])


@router.post("", response_model=schemas.PersonOut)
def create_person(payload: schemas.PersonCreate, db: Session = Depends(get_db)):
    """مرحله‌ی ۱ WORKFLOW.md: تشخیص فرد تکراری باید قبل از این صدا زده شود
    (GET /people/by-national-id/{code})؛ این endpoint صرفاً رکورد را می‌سازد."""
    if db.query(models.Person).filter_by(national_id=payload.national_id).first():
        raise HTTPException(409, f"فردی با کد ملی {payload.national_id} قبلاً ثبت شده است")

    person = models.Person(**payload.model_dump())
    db.add(person)
    try:
        db.commit()
    except IntegrityError:
        # دفاع دوم برای حالت هم‌زمانی (دو درخواست هم‌زمان با یک کد ملی)
        db.rollback()
        raise HTTPException(409, f"فردی با کد ملی {payload.national_id} قبلاً ثبت شده است")
    db.refresh(person)
    return person


@router.get("/by-national-id/{national_id}", response_model=schemas.PersonOut)
def get_by_national_id(national_id: str, db: Session = Depends(get_db)):
    """تشخیص فرد تکراری (فاز ۱۶): قبل از ساخت person جدید اینجا را چک کن."""
    person = db.query(models.Person).filter_by(national_id=national_id).first()
    if not person:
        raise HTTPException(404, "فردی با این کد ملی پیدا نشد")
    return person


@router.get("/{person_id}", response_model=schemas.PersonOut)
def get_person(person_id: int, db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    person = db.get(models.Person, person_id)
    if not person:
        raise HTTPException(404, "پیدا نشد")
    cases = db.query(models.Case).filter_by(person_id=person.id).all()
    if cases and not any(auth.can_view_case(me, c) for c in cases):  # D-127
        raise HTTPException(403, "این فرد دانشجوی کارشناس دیگری است")
    return person


@router.post("/{person_id}/national-id", response_model=schemas.PersonOut)
def set_national_id(
    person_id: int, payload: schemas.NationalIdIn,
    user: models.User = Depends(auth.require_user), db: Session = Depends(get_db),
):
    """D-136: کد ملی موقتِ دیپلم/مهارتِ وارد‌شده از اکسل بایگانی را با کد ملی واقعی عوض می‌کند.
    D-200: کد ملی قطعیِ اشتباه را فقط «دسترسی کل» اصلاح می‌کند (کد تازه باید رقم کنترل درست داشته باشد)؛
    تأیید کد ملی برداشته می‌شود و ردیف‌های سنجشِ همین شخص با کد قبلی به کد تازه می‌روند."""
    person = db.get(models.Person, person_id)
    if not person:
        raise HTTPException(404, "پیدا نشد")
    old = person.national_id
    fix = not services.is_temp_national_id(old)
    if fix:
        if user.role != "دسترسی_کل":
            raise HTTPException(403, "کد ملی این شخص قطعی است؛ اصلاحش فقط با «دسترسی کل» است")
        if not services.valid_national_id(payload.national_id):
            raise HTTPException(409, f"کد ملی {payload.national_id} معتبر نیست (رقم کنترل نمی‌خواند)")
        if payload.national_id == old:
            raise HTTPException(409, "کد ملی تازه با کد فعلی یکی است")
    cases = db.query(models.Case).filter_by(person_id=person.id).all()
    if cases and not any(auth.can_edit_case(user, c) for c in cases):
        raise HTTPException(403, "فقط کارشناس پرونده‌ی این فرد (یا مدیر) کد ملی را ثبت می‌کند")
    if db.query(models.Person).filter(models.Person.national_id == payload.national_id, models.Person.id != person.id).first():
        raise HTTPException(409, f"فردی با کد ملی {payload.national_id} قبلاً ثبت شده است")
    person.national_id = payload.national_id
    if fix:
        person.nid_verified_by = None  # کد عوض شد؛ تأیید قبلی دیگر معتبر نیست
        E = models.SanjeshEntry
        db.query(E).filter(E.national_id == old, (E.person_id == person.id) | (E.person_id.is_(None))) \
            .update({E.national_id: payload.national_id}, synchronize_session=False)
    services.log_action(db, user_id=user.id, entity_type="people", entity_id=person.id, action="NATIONAL_ID_SET",
                        detail={"from_temp": True} if not fix else {"corrected": True, "from": old, "to": payload.national_id})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, f"فردی با کد ملی {payload.national_id} قبلاً ثبت شده است")
    db.refresh(person)
    return person


@router.patch("/{person_id}", response_model=schemas.PersonOut)
def update_person(
    person_id: int, payload: schemas.PersonUpdate,
    user: models.User = Depends(auth.require_user), db: Session = Depends(get_db),
):
    person = db.get(models.Person, person_id)
    if not person:
        raise HTTPException(404, "پیدا نشد")
    cases = db.query(models.Case).filter_by(person_id=person.id).all()
    if cases and not any(auth.can_edit_case(user, c) for c in cases):
        raise HTTPException(403, "فقط کارشناس پرونده‌ی این فرد (یا مدیر) اطلاعاتش را ویرایش می‌کند")
    data = payload.model_dump(exclude_unset=True)
    services.check_version(person, data.pop("row_version", None), "اطلاعات این شخص")  # D-165
    for k, v in data.items():
        setattr(person, k, v)
    person.row_version = (person.row_version or 0) + 1
    if "gender" in data:  # D-130: مدارک مخصوص جنسیت (پایان خدمت فقط آقایان) با جنسیت تازه هماهنگ می‌شود
        db.flush()
        for c in cases:
            if c.status in ("SANJESH", "ACTIVE", "DORMANT"):
                services.ensure_document_checklist(db, c)
            else:
                services.drop_gender_mismatch_docs(db, c)
    services.log_action(db, user_id=None, entity_type="people", entity_id=person.id, action="PERSON_UPDATED", detail={"fields": sorted(data)})
    db.commit()
    db.refresh(person)
    return person


@router.get("/{person_id}/cases", response_model=list[schemas.CaseOut])
def get_person_cases(person_id: int, db: Session = Depends(get_db)):
    """همه‌ی پرونده‌های قبلی این فرد — برای تصمیم «دوره‌ی خدمت جدید یا پرونده‌ی جدید؟» (فاز ۱)."""
    return db.query(models.Case).filter_by(person_id=person_id).all()


@router.get("/{person_id}/photo")
def person_photo(person_id: int, db: Session = Depends(get_db)):
    """D-101: عکس پروفایل همان «عکس پرسنلی» بارگذاری‌شده است (در هر پرونده‌ی این شخص)."""
    person = db.get(models.Person, person_id)
    if not person:
        raise HTTPException(404, "شخص پیدا نشد")
    f = services.find_person_photo(db, person)
    if not f:
        raise HTTPException(404, "عکس پرسنلی بارگذاری نشده")
    headers = {"Cache-Control": "no-cache"}
    if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
        return FileResponse(f, media_type=mimetypes.guess_type(f.name)[0] or "image/jpeg", headers=headers)
    try:  # tif/bmp/heic را مرورگر نشان نمی‌دهد → یک JPEG کوچک
        from PIL import Image
        try:
            import pillow_heif  # type: ignore
            pillow_heif.register_heif_opener()
        except Exception:
            pass
        im = Image.open(f)
        im.thumbnail((600, 600))
        buf = io.BytesIO()
        im.convert("RGB").save(buf, "JPEG", quality=85)
        return Response(buf.getvalue(), media_type="image/jpeg", headers=headers)
    except Exception:
        raise HTTPException(415, "این قالب عکس در مرورگر نشان داده نمی‌شود؛ عکس را JPG بارگذاری کنید")


# ---------------------------------------------------------------- D-153: ادغام دو ثبت تکراریِ یک نفر

class MergeIn(BaseModel):
    nids: list[str] = Field(min_length=2, max_length=2)  # کد ملی دو ثبت (موقت یا واقعی)
    keep_nid: Optional[str] = None  # کد ملی‌ای که می‌ماند؛ پیش‌فرض: کد ملی واقعی (غیرموقت)


_PERSON_SKIP = {"id", "national_id", "created_at"}
_ENTRY_SKIP = {"id", "period_id", "national_id", "person_id", "created_at", "withdrawn_id", "moved_to_period_id"}


def _blank(v) -> bool:
    return v in (None, "", [], {}, "ندارد")


def _fill(dst, src, skip) -> list[str]:
    filled = []
    for col in dst.__table__.columns:
        k = col.name
        if k in skip:
            continue
        if _blank(getattr(dst, k)) and not _blank(getattr(src, k)):
            setattr(dst, k, getattr(src, k))
            filled.append(k)
    return filled


class DistinctIn(BaseModel):
    nids: list[str] = Field(min_length=2, max_length=2)


@router.post("/distinct", dependencies=[Depends(auth.require_roles("مدیر", "دسترسی_کل"))])
def mark_distinct(payload: DistinctIn, db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """D-202: «این دو نفر جدا هستند» — هشدار «هم‌نام با کد ملی دیگر — شاید تکراری» برای این دو کد ملی دیگر نمی‌آید
    (در جستجو و «اصلاح داده»). چیزی در پرونده‌ها عوض نمی‌شود. فقط مدیر و دسترسی کل."""
    a, b = (n.strip() for n in payload.nids)
    if a == b:
        raise HTTPException(409, "دو کد ملی یکی است")
    found = {}
    for n in (a, b):
        found[n] = db.query(models.Person).filter_by(national_id=n).first()
        if not found[n]:
            raise HTTPException(404, f"شخصی با کد ملی {n} نیست")
    a, b = services.pair_key(a, b)
    if not db.query(models.DistinctPeople).filter_by(nid_a=a, nid_b=b).first():
        db.add(models.DistinctPeople(nid_a=a, nid_b=b, user_id=me.id))
        services.log_action(db, user_id=me.id, entity_type="people", entity_id=found[a].id, action="PEOPLE_MARKED_DISTINCT",
                            detail={"nids": [a, b]})
        db.commit()
    return {"ok": True, "nids": [a, b]}


@router.delete("/distinct", dependencies=[Depends(auth.require_roles("مدیر", "دسترسی_کل"))])
def unmark_distinct(a: str, b: str, db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """D-202: برگرداندن «دو نفر جدا» (اگر اشتباه زده شد)؛ هشدار دوباره می‌آید."""
    a, b = services.pair_key(a.strip(), b.strip())
    n = db.query(models.DistinctPeople).filter_by(nid_a=a, nid_b=b).delete()
    pa = db.query(models.Person).filter_by(national_id=a).first()
    if n:
        services.log_action(db, user_id=me.id, entity_type="people", entity_id=pa.id if pa else 0, action="PEOPLE_UNMARKED_DISTINCT",
                            detail={"nids": [a, b]})
    db.commit()
    return {"ok": True, "removed": n}


@router.post("/merge", dependencies=[Depends(auth.require_roles("مدیر", "دسترسی_کل"))])
def merge_people(payload: MergeIn, db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """D-153: دو ثبتِ یک نفر (مثلاً کد ملی موقت از اکسل + کد ملی واقعی) یکی می‌شوند: جاهای خالی هر کدام از دیگری پر
    می‌شود؛ پرونده‌ها، ردیف‌های سنجش و کنسلی/راکدها همه به یک شخص با یک کد ملی می‌رسند. دو ردیف سنجشِ یک دوره یکی
    می‌شوند. فقط مدیر و دسترسی کل."""
    a, b = (n.strip() for n in payload.nids)  # D-156: بدون upper؛ کد ملی موقت از نام (TMPN…) حروف کوچک دارد
    if a == b:
        raise HTTPException(409, "دو کد ملی یکی است؛ چیزی برای ادغام نیست")
    keep = (payload.keep_nid or "").strip() or next((n for n in (a, b) if not services.is_temp_national_id(n)), a)
    if keep not in (a, b):
        raise HTTPException(422, "کد ملیِ ماندنی باید یکی از همین دو باشد")
    drop = b if keep == a else a
    P = models.Person
    pk, pd = db.query(P).filter_by(national_id=keep).first(), db.query(P).filter_by(national_id=drop).first()
    E = models.SanjeshEntry
    entries = db.query(E).filter(E.national_id.in_((keep, drop))).all()
    if pk is None and pd is None and not entries:
        raise HTTPException(404, "با این دو کد ملی چیزی در سامانه پیدا نشد")
    if not any(e.national_id == drop for e in entries) and pd is None:
        raise HTTPException(404, f"ثبتی با کد ملی {drop} پیدا نشد؛ صفحه را تازه کنید")
    from ..identity_repair import merge_people as _merge  # D-167: پرونده‌ی خالیِ کددار + پرونده‌ی بی‌کدِ واقعی هم یکی می‌شوند
    res = _merge(db, keep, drop, user_id=me.id)
    db.commit()
    return res


# ---------------------------------------------------------------- D-165: خط زمانی شخص

@router.get("/{person_id}/timeline")
def person_timeline(person_id: int, db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """همه‌ی اتفاق‌های یک نفر به ترتیب زمان: پرونده‌ها و قراردادها، دوره‌های خدمت (شروع/بستن با دلیل)، سنجش‌ها و نتیجه،
    کنسلی/راکد، کدهای قبلی و تأییدها — از دوره‌ها و ردیف‌ها و سابقه‌ی تغییرات."""
    from ..engines import code_engine
    from .audit import ACTION_LABELS
    person = db.get(models.Person, person_id)
    if not person:
        raise HTTPException(404, "شخص پیدا نشد")
    L = code_engine.LEVELS
    ev = []

    def add(at, kind, title, detail="", case_id=None):
        ev.append({"at": services.from_utc(at).isoformat() if at else None, "date": services.to_jalali_str(services.from_utc(at)) if at else "",
                   "kind": kind, "title": title, "detail": detail, "case_id": case_id})
    cases = db.query(models.Case).filter_by(person_id=person.id).all()
    case_ids = {c.id for c in cases}
    sp_ids, entry_ids = set(), set()
    for c in cases:
        code = c.institute_code or c.agency_code or "بدون کد"
        add(c.created_at, "case", f"پرونده {L.get(c.level, c.level)}", f"کد {code}" + (f" · کدهای قبلی: {'، '.join(c.previous_codes)}" if c.previous_codes else ""), c.id)
        for sp in c.service_periods:
            sp_ids.add(sp.id)
            add(sp.created_at, "period", f"شروع دوره‌ی خدمت {L.get(sp.level, sp.level)}",
                " · ".join(str(x) for x in (sp.accepted_university, sp.major, f"ورودی {sp.entry_term} {sp.entry_year}") if x), c.id)
            if sp.status != "خدمات":
                add(sp.closed_at or None, "period_end", f"پایان دوره‌ی {L.get(sp.level, sp.level)}: {sp.status}",
                    sp.close_reason or "", c.id)
        for k in c.contracts:
            add(k.created_at, "contract", "قرارداد", f"شماره {k.contract_no} · {k.contract_date or ''}", c.id)
    for e in db.query(models.SanjeshEntry).filter((models.SanjeshEntry.person_id == person.id) | (models.SanjeshEntry.national_id == person.national_id)
                                                  | (models.SanjeshEntry.case_id.in_(case_ids or {0}))):
        entry_ids.add(e.id)
        res = " / ".join(x for x in (e.result, e.result2) if x) or "بدون نتیجه"
        add(e.created_at, "sanjesh", f"سنجش: {e.period.title if e.period else ''}",
            " · ".join(x for x in (L.get(e.level or "", e.level or ""), "، ".join(e.majors or []), f"نتیجه: {res}",
                                   "کنسل کرده" if e.registration_status == "کنسل_کرده" else "") if x), e.case_id)
    for w in db.query(models.Withdrawal).filter((models.Withdrawal.person_id == person.id) | (models.Withdrawal.case_id.in_(case_ids or {0}))):
        add(w.decided_at or w.requested_at, "withdraw", ("راکد" if w.space == "dormant" else w.kind) + f" ({w.status})", w.reason or "", w.case_id)
    q = db.query(models.AuditLog).filter(
        ((models.AuditLog.entity_type == "cases") & models.AuditLog.entity_id.in_(case_ids or {0}))
        | ((models.AuditLog.entity_type == "people") & (models.AuditLog.entity_id == person.id))
        | ((models.AuditLog.entity_type == "service_periods") & models.AuditLog.entity_id.in_(sp_ids or {0})))
    keep = {"CODE_ASSIGNED", "CODE_CORRECTED", "CONTRACT_CHANGED", "VERIFIED", "GRADUATED", "NATIONAL_ID_SET", "PEOPLE_MERGED",
            "SANJESH_CASE_FORMED", "SANJESH_CASE_CONTINUED", "TRANSFERRED_TO_SERVICES", "SERVICE_PERIOD_DELETED", "FINANCE_APPROVAL", "MANAGER_APPROVAL",
            "CASE_DELETED", "CONTRACT_DELETED"}
    users = {u.id: u.full_name for u in db.query(models.User)}
    for a in q:
        if a.action not in keep:
            continue
        d = a.detail or {}
        txt = " · ".join(f"{v}" for k, v in d.items() if v not in (None, "", [], {}) and k in ("from", "to", "level", "reason", "field", "code"))
        add(a.created_at, "audit", ACTION_LABELS.get(a.action, a.action), (txt + (f" — {users.get(a.user_id)}" if a.user_id in users else "")).strip(" —"),
            a.entity_id if a.entity_type == "cases" else None)
    ev.sort(key=lambda x: x["at"] or "")
    return {"person_id": person.id, "name": f"{person.first_name} {person.last_name}".strip(), "events": ev}

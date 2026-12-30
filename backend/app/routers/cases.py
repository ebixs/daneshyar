from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, selectinload

from .. import auth, models, schemas, services
from ..database import get_db
from ..engines import code_engine

router = APIRouter(prefix="/cases", tags=["cases"])


@router.post("", response_model=schemas.CaseOut)
def create_case(payload: schemas.CaseCreate, db: Session = Depends(get_db)):
    """
    مرحله‌ی ۲-۳ WORKFLOW.md: تشکیل پرونده بدون کد. طبق D-53، کد اینجا هنوز
    اختصاص داده نمی‌شود — فقط وقتی /cases/{id}/allocate-code صدا زده شود.
    """
    if payload.level not in code_engine.LEVELS:
        raise HTTPException(422, f"مقطع نامعتبر: {payload.level}")
    if payload.same_time_peyvaste is not None and payload.level != "05":
        raise HTTPException(422, "«هم‌زمان در پیوسته» فقط برای مقطع 05 معنا دارد (D-62)")
    if payload.agency_id is not None and not db.get(models.Agency, payload.agency_id):
        raise HTTPException(404, "نمایندگی پیدا نشد")
    if not db.get(models.Person, payload.person_id):
        raise HTTPException(404, "شخص پیدا نشد")

    prev = db.query(models.Case).filter_by(person_id=payload.person_id, status="ACTIVE").all()
    if prev and not payload.close_previous:
        codes = "، ".join(c.institute_code or c.agency_code or "بدون کد" for c in prev)
        raise HTTPException(409, f"این شخص پرونده‌ی فعال دارد ({codes}). خدمات فقط طبق قرارداد است: برای مقطع جدید، "
                                 "پرونده‌ی قبلی فارغ‌التحصیل اعلام می‌شود و پرونده‌ی جدید قرارداد و کد موسسه‌ی جدید می‌گیرد — گزینه‌ی «پرونده‌ی قبلی فارغ‌التحصیل شود» را بزنید")
    data = payload.model_dump(exclude={"close_previous"})
    data["status"] = data.get("status") or ("ACTIVE" if payload.level in ("01", "07") else "SANJESH")
    # D-128: کارشناس فقط برای خودش ثبت‌نام می‌کند؛ ثبت برای کارشناس جذب دیگر فقط مدیر و دسترسی کل
    me = auth.current_user_obj(db)
    if me is not None and payload.advisor_id != me.id and me.role not in auth.ADMIN_ROLES:
        raise HTTPException(403, "هر کارشناس فقط دانشجوی خودش را ثبت‌نام می‌کند؛ ثبت‌نام برای کارشناس دیگر فقط با مدیر یا دسترسی کل است")
    case = models.Case(**data)
    db.add(case)
    db.flush()
    # D-17/D-75: کسری مدارک از روز اول دیده شود
    services.ensure_document_checklist(db, case)
    services.log_action(db, user_id=payload.advisor_id, entity_type="cases", entity_id=case.id, action="CASE_CREATED")
    services.copy_documents_from_previous(db, case)  # D-148: ادامه‌ی تحصیل: مدارک هم‌نام از پرونده‌ی قبلی
    if prev:
        from .lifecycle import graduate_whole_case
        for old in prev:
            graduate_whole_case(db, old, note=f"پرونده‌ی جدید {case.id} (مقطع {payload.level})")
    db.commit()
    db.refresh(case)
    return case


def case_year(case: models.Case) -> Optional[int]:
    """سال ورودی از روی کد: مؤسسه ۴ رقم اول، نمایندگی ۱۰۰۰ + ۳ رقم اول."""
    if case.institute_code:
        return int(case.institute_code[:4])
    if case.agency_code:
        return 1000 + int(case.agency_code[:3])
    return None


def to_list_item(case: models.Case) -> schemas.CaseListItem:
    person = case.person
    sp = max(case.service_periods, key=lambda s: s.id) if case.service_periods else None
    entry_term = sp.entry_term if sp else None
    if entry_term is None and case.institute_code:
        entry_term = {"01": "مهر", "02": "بهمن"}.get(case.institute_code[4:6])
    return schemas.CaseListItem(
        id=case.id,
        previous_codes=case.previous_codes or None,
        person_id=case.person_id,
        full_name=f"{person.first_name} {person.last_name}".strip(),
        national_id=person.national_id,
        phone=person.phone_mobile or person.phone_landline,
        gender=person.gender,
        institute_code=case.institute_code,
        agency_code=case.agency_code,
        agency_id=case.agency_id,
        agency_name=case.agency.name if case.agency else None,
        level=case.level,
        # D-109: نظام آموزشی و دانشگاهِ دوره‌ی خدمت جاری (اگر هست)، وگرنه خود پرونده
        education_system=sp.education_system if sp and sp.education_system not in (None, "ندارد") else case.education_system,
        university=sp.accepted_university if sp else None,
        entry_year=sp.entry_year if sp else case_year(case),
        entry_term=entry_term,
        status=case.status,
        advisor_id=case.advisor_id,
        advisor_name=case.advisor.full_name if case.advisor else None,
        staff_officer_id=case.staff_officer_id,
        staff_officer_name=case.staff_officer.full_name if case.staff_officer else None,
        note=case.note, note_by=case.note_by, note_at=case.note_at,
        letters=sum(1 for d in case.documents if d.doc_type == "نامه" and d.file_path),
        docs_total=len(case.documents),
        docs_missing=sum(1 for d in case.documents if d.status == "MISSING"),
        finance_approval=case.finance_approval,
        manager_approval=case.manager_approval,
        same_time_peyvaste=case.same_time_peyvaste,
        created_at=case.created_at,
        student_id=sp.university_student_id if sp else None,
        birth_year=services.birth_year_of(person.birth_date),
    )


def load_all_cases(db: Session) -> list[models.Case]:
    return (
        db.query(models.Case)
        .options(
            selectinload(models.Case.person),
            selectinload(models.Case.agency),
            selectinload(models.Case.advisor),
            selectinload(models.Case.staff_officer),
            selectinload(models.Case.documents),
            selectinload(models.Case.service_periods),
        )
        .order_by(models.Case.id.desc())
        .all()
    )


def _norm(text: str) -> str:
    # D-122: نیم‌فاصله، فاصله، «-» و ی/ک عربی فرقی نمی‌کند
    return (code_engine.norm_text(code_engine.norm_digits(text)).replace("\u200c", "").replace(" ", "")
            .replace("-", "").replace("‌", "").casefold())


def _fill_universities(db: Session, items) -> None:
    # D-109: اگر دوره‌ی خدمت دانشگاه ندارد، دانشگاهِ قبولی در سنجش
    uni = {e.case_id: e.accepted_university for e in db.query(models.SanjeshEntry)
           .filter(models.SanjeshEntry.case_id.isnot(None), models.SanjeshEntry.accepted_university.isnot(None))
           .order_by(models.SanjeshEntry.id)}
    # D-117: دانشگاه انتخابی سنجش (پیش از نتیجه) و نظام آموزشی از فهرست دانشگاه‌های طرف قرارداد
    for e in (db.query(models.SanjeshEntry).filter(models.SanjeshEntry.case_id.isnot(None), models.SanjeshEntry.university.isnot(None))
              .order_by(models.SanjeshEntry.id)):
        uni.setdefault(e.case_id, e.university)
    uni_sys = {services.uni_key(u.name): u.education_system for u in db.query(models.University) if u.education_system}
    for it in items:
        if not it.university:
            it.university = uni.get(it.id)
        if (not it.education_system or it.education_system == "ندارد") and it.university:
            it.education_system = uni_sys.get(services.uni_key(it.university), it.education_system)


@router.get("", response_model=schemas.CaseListOut)
def list_cases(
    status: Optional[str] = Query(None, description="SANJESH | ACTIVE | GRADUATED | CANCELLED"),
    q: Optional[str] = Query(None, description="جستجو در نام، کد ملی، کد موسسه"),
    level: Optional[str] = None,
    agency: Optional[str] = Query(None, description="institute یا شناسه‌ی نمایندگی"),
    advisor_id: Optional[int] = None,
    year: Optional[int] = None,
    missing_docs: bool = False,
    pending_approval: bool = False,
    no_staff: bool = Query(False, description="فقط پرونده‌های بدون کارشناس ستادی (مثلاً بعد از حذف کاربر، D-93)"),
    no_university: bool = Query(False, description="D-128: فقط پرونده‌هایی که دانشگاهشان تعیین نشده (جز دیپلم و مهارت)"),
    university: Optional[str] = Query(None, description="D-110: فیلتر دانشگاه"),
    education_system: Optional[str] = Query(None, description="D-110: فیلتر نظام آموزشی"),
    cf: Optional[str] = Query(None, description='D-117: فیلتر ستونی، JSON مثل {"advisor": "=کارشناس ۴", "name": "علی"}'),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=500),
    focus: Optional[int] = Query(None, description="D-130: صفحه‌ای که این پرونده در آن است برگردانده می‌شود"),
    db: Session = Depends(get_db),
    me: models.User = Depends(auth.require_user),
):
    """جدول پرونده‌ها و جستجوی سراسری با نام یا کد (D-20). D-127: بدون «دیدن همه» فقط دانشجوهای خودش."""
    all_cases = load_all_cases(db)
    by_id = {c.id: c for c in all_cases}
    items = [to_list_item(c) for c in all_cases]
    _fill_universities(db, items)

    see_all = auth.can(me, "view_all") or auth.can(me, "edit_all_cases")
    my_unis = auth.user_uni_keys(me)

    def keep(it: schemas.CaseListItem) -> bool:
        if not see_all and me.id not in (it.advisor_id, it.staff_officer_id) and not (
                my_unis and (services.uni_key(it.university or "") in my_unis
                             or (it.level in services.SCHOOL_LEVELS and services.uni_key(services.SCHOOLS_NAME) in my_unis))):
            return False
        if q:
            needle = _norm(q)
            hay = _norm(" ".join(filter(None, [it.full_name, it.national_id, it.institute_code, it.agency_code, it.student_id, it.phone, it.university, it.note,
                                               *(it.previous_codes or [])])))
            if needle not in hay:
                return False
        if level and it.level != level:
            return False
        if agency == "institute" and it.agency_id is not None:
            return False
        if agency and agency != "institute" and str(it.agency_id) != agency:
            return False
        if advisor_id and advisor_id not in (it.advisor_id, it.staff_officer_id):
            return False
        if year and it.entry_year != year:
            return False
        if missing_docs and it.docs_missing == 0:
            return False
        if pending_approval and "PENDING" not in (it.finance_approval, it.manager_approval):
            return False
        if no_staff and it.staff_officer_id is not None:
            return False
        if no_university and (it.university or it.level in ("01", "07")):
            return False
        if university and services.uni_key(it.university or "") != services.uni_key(university):
            return False
        if education_system and it.education_system != education_system:
            return False
        return True

    filtered = [it for it in items if keep(it)]
    # D-117: فیلتر هر ستون جدول (متن شامل، «=مقدار» دقیق، «__empty__» خالی)
    import json as _json
    try:
        colf = {k: v for k, v in (_json.loads(cf) if cf else {}).items() if v}
    except ValueError:
        raise HTTPException(422, "فیلتر ستونی نامعتبر")
    col_options = {k: sorted({_col_text(it, k) for it in filtered} - {""})
                   for k in ("level", "system", "uni", "entry", "advisor", "staff", "docs", "approval", "agency", "birth")}
    if colf:
        filtered = [it for it in filtered if all(_col_match(_col_text(it, k), v) for k, v in colf.items())]
    counts = {s: sum(1 for it in filtered if it.status == s) for s in ("SANJESH", "ACTIVE", "GRADUATED", "CANCELLED", "DORMANT")}
    if status:
        filtered = [it for it in filtered if it.status == status]
    elif not q:  # D-108/D-110: کنسلی‌ها و راکدها فقط در فضای خودشان (جستجو همه را پیدا می‌کند)
        filtered = [it for it in filtered if it.status not in ("CANCELLED", "DORMANT")]
    pend = {w.case_id for w in db.query(models.Withdrawal).filter_by(status="PENDING") if w.case_id}
    for it in filtered:
        it.withdraw_pending = it.id in pend
    if focus:
        idx = next((i for i, it in enumerate(filtered) if it.id == focus), None)
        if idx is not None:
            page = idx // page_size + 1
    start = (page - 1) * page_size
    for it in filtered[start:start + page_size]:  # D-133: نوشتن توضیح برای کسی که پرونده را تغییر می‌دهد
        it.can_edit = auth.can_edit_case(me, by_id[it.id])
    return schemas.CaseListOut(items=filtered[start:start + page_size], total=len(filtered), counts=counts, col_options=col_options,
                               page=page)


class NoteIn(BaseModel):
    note: str = Field("", max_length=2000)


@router.put("/{case_id}/note", response_model=schemas.CaseListItem)
def set_case_note(case_id: int, payload: NoteIn, db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """D-133: توضیح پرونده (ابر در لیست پرونده‌ها و بالای پروفایل)؛ مثلاً «سرباز است» یا «به شرط …».
    خواندن برای هر کسی که پرونده را می‌بیند؛ نوشتن برای کسی که پرونده را تغییر می‌دهد."""
    from datetime import datetime, timezone
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    if not auth.can_edit_case(me, case):
        raise HTTPException(403, "شما فقط می‌توانید توضیح این پرونده را بخوانید")
    text = payload.note.strip()
    case.note = text or None
    case.note_by = me.full_name if text else None
    case.note_at = datetime.now(timezone.utc) if text else None
    services.log_action(db, user_id=me.id, entity_type="cases", entity_id=case.id, action="CASE_NOTE", detail={"note": text[:200]})
    db.commit()
    db.refresh(case)
    it = to_list_item(case)
    _fill_universities(db, [it])
    it.can_edit = True
    return it


_SPACE = {"ACTIVE": "/cases", "GRADUATED": "/graduates", "CANCELLED": "/withdrawals", "DORMANT": "/dormant", "SANJESH": "/sanjesh"}


WHEREIS_LIMIT = 30


@router.get("/whereis")
def where_is(q: str = Query(..., min_length=2, description="نام، کد ملی، کد موسسه، تلفن، شماره دانشجویی، شماره پیگیری/پرونده"),
             db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """D-142: هر فرد در کجاهای سامانه هست: پرونده‌ها (هر وضعیت)، دوره‌های خدمت (هر مقطع و وضعیت)، ردیف‌های سنجش
    (هر دوره و نظام)، و کنسلی/راکد. اشخاص هم‌نام با کد ملی دیگر و پرونده‌های هم‌مقطع تکراری هم علامت می‌خورند."""
    needle = _norm(q)
    if len(needle) < 2:
        return []
    see_all = auth.can(me, "view_all") or auth.can(me, "edit_all_cases")
    groups: dict[str, dict] = {}

    def group(nid, name, person_id=None):
        key = f"n:{_norm(nid)}" if nid else f"m:{_norm(name)}"
        g = groups.setdefault(key, {"person_id": person_id, "name": name, "national_id": nid, "places": [], "warnings": []})
        if person_id and not g["person_id"]:
            g["person_id"] = person_id
        return g

    matched_people = set()
    for c in load_all_cases(db):
        p = c.person
        if p is None or not (see_all or auth.in_scope(me, c)):
            continue
        name = f"{p.first_name} {p.last_name}".strip()
        hay = _norm(" ".join(filter(None, [name, p.national_id, p.phone_mobile, p.phone_landline, c.institute_code, c.agency_code,
                                           *(c.previous_codes or [])]  # D-160: کد قبلی هم پیدا می‌کند
                                    + [x for sp in c.service_periods for x in (sp.university_student_id, sp.accepted_university)])))
        if needle not in hay:
            continue
        matched_people.add(p.id)
        g = group(p.national_id, name, p.id)
        g["places"].append({"kind": "case", "case_id": c.id, "status": c.status, "level": c.level,
                            "code": c.institute_code or c.agency_code})
        for sp in sorted(c.service_periods, key=lambda s: s.id):
            g["places"].append({"kind": "period", "case_id": c.id, "level": sp.level, "entry_year": sp.entry_year,
                                "entry_term": sp.entry_term, "status": sp.status, "university": sp.accepted_university,
                                "major": sp.major})

    for e in db.query(models.SanjeshEntry).options(selectinload(models.SanjeshEntry.period)).order_by(models.SanjeshEntry.id):
        hay = _norm(" ".join(filter(None, [e.full_name, e.national_id, e.phone, e.tracking_no, e.file_no, e.tracking_no_ak, e.file_no_ak])))
        if needle not in hay and e.person_id not in matched_people:
            continue
        if not (see_all or auth.entry_in_scope(me, e)):
            continue
        g = group(e.national_id, e.full_name, e.person_id)
        g["places"].append({"kind": "sanjesh", "entry_id": e.id, "period_id": e.period_id,
                            "period_title": e.period.title if e.period else None, "level": e.level,
                            "education_system": e.education_system, "majors": e.majors or [], "university": e.university,
                            "tracking_no": e.tracking_no, "file_no": e.file_no,
                            "tracking_no_ak": e.tracking_no_ak, "file_no_ak": e.file_no_ak, "majors_ak": e.majors_ak or [],
                            "registration_status": e.registration_status, "result": e.result, "case_id": e.case_id,
                            "result2": e.result2, "result_ak": e.result_ak, "result2_ak": e.result2_ak,
                            "withdrawn": bool(e.withdrawn_id), "withdrawal_id": e.withdrawn_id,
                            # D-182: ردیفی که کنسل شده / به سنجش بعدی رفته / مردود شده جدا نشان داده می‌شود
                            "moved_to_period_id": e.moved_to_period_id,
                            "moved_to_title": (db.get(models.SanjeshPeriod, e.moved_to_period_id).title
                                               if e.moved_to_period_id and db.get(models.SanjeshPeriod, e.moved_to_period_id) else None),
                            # D-145: ردیفِ کنسلی/راکد در لیست سنجش نیست؛ لینک به همان ردیف در صفحه‌ی کنسلی‌ها/راکدها
                            "withdrawal_space": (db.get(models.Withdrawal, e.withdrawn_id).space or "cancel")
                            if e.withdrawn_id and db.get(models.Withdrawal, e.withdrawn_id) else None})

    pids = {g["person_id"] for g in groups.values() if g["person_id"]}
    if pids:
        for w in db.query(models.Withdrawal).filter(models.Withdrawal.person_id.in_(pids),
                                                    models.Withdrawal.status.in_(("PENDING", "APPROVED"))):
            g = next((g for g in groups.values() if g["person_id"] == w.person_id), None)
            if g is not None:
                g["places"].append({"kind": "withdrawal", "id": w.id, "space": w.space or "cancel", "type": w.kind,
                                    "status": w.status, "case_id": w.case_id})

    # هشدارها: هم‌نام با کد ملی دیگر (احتمال ثبت تکراری قدیمی) و دو پرونده‌ی زنده‌ی هم‌مقطع برای یک نفر
    by_name: dict[str, list] = {}
    _distinct = services.distinct_pairs(db)  # D-202: جفت‌هایی که تأیید شده دو نفرند
    for g in groups.values():
        by_name.setdefault(_norm(g["name"] or ""), []).append(g)
    for same in by_name.values():
        nids = {g["national_id"] for g in same if g["national_id"]}
        if len(nids) > 1:
            for g in same:
                others = sorted(n for n in nids - {g["national_id"]}
                                if services.pair_key(g["national_id"] or "", n) not in _distinct)  # D-202
                if not others:
                    continue
                g["warnings"].append(f"هم‌نام با کد ملی دیگر: {'، '.join(others)} — شاید ثبت تکراری باشد")
                g["duplicates"] = others  # D-153: دکمه‌ی «ادغام» کنار همین هشدار
    can_merge = me.role in auth.ADMIN_ROLES
    for g in groups.values():
        g.setdefault("duplicates", [])
        g["can_merge"] = can_merge
    for g in groups.values():
        lv: dict[str, int] = {}
        for pl in g["places"]:
            if pl["kind"] == "case" and pl["status"] not in ("CANCELLED",):
                lv[pl["level"]] = lv.get(pl["level"], 0) + 1
        for level, n in lv.items():
            if n > 1:
                g["warnings"].append(f"{n} پرونده‌ی هم‌مقطع ({level}) برای یک نفر — شاید تکراری باشد")
    out = sorted(groups.values(), key=lambda g: (-len(g["warnings"]), -len(g["places"]), g["name"] or ""))
    return out[:WHEREIS_LIMIT]


@router.get("/{case_id}/locate")
def locate_case(case_id: int, db: Session = Depends(get_db)):
    """D-130: کلیک روی وضعیت پرونده ← همان لیست، روی همین نفر. برای سنجش، دوره و ردیفِ همین پرونده."""
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    out = {"status": case.status, "path": _SPACE.get(case.status, "/cases"), "query": {"focus": case.id}}
    if case.status == "SANJESH":
        e = (db.query(models.SanjeshEntry).filter_by(case_id=case.id).order_by(models.SanjeshEntry.id.desc()).first())
        out["query"] = {"period": e.period_id, "focus": e.id} if e else {}
    return out


_APPROVAL_FA = {"APPROVED": "تأیید", "PENDING": "در انتظار", "REJECTED": "رد"}


def _col_text(it: schemas.CaseListItem, k: str) -> str:
    if k == "name":
        return it.full_name
    if k == "nid":
        return it.national_id
    if k == "phone":
        return it.phone or ""
    if k == "code":
        return it.institute_code or it.agency_code or ""
    if k == "agency":
        return f"نمایندگی {it.agency_name}" if it.agency_name else "موسسه"
    if k == "student":
        return it.student_id or ""
    if k == "birth":
        return it.birth_year or ""
    if k == "level":
        return code_engine.LEVELS.get(it.level, it.level or "")
    if k == "system":
        return "" if it.education_system in (None, "ندارد") else it.education_system
    if k == "uni":
        return it.university or ""
    if k == "entry":
        return f"{it.entry_term or ''} {it.entry_year or ''}".strip()
    if k == "advisor":
        return it.advisor_name or ""
    if k == "staff":
        return it.staff_officer_name or ""
    if k == "docs":
        return "" if not it.docs_total else ("ناقص" if it.docs_missing else "کامل")
    if k == "approval":
        return f"مالی: {_APPROVAL_FA.get(it.finance_approval, '')} · مدیر: {_APPROVAL_FA.get(it.manager_approval, '')}"
    return ""


def _col_match(text: str, f: str) -> bool:
    if f == "__empty__":
        return not _norm(text)
    if f.startswith("="):
        return _norm(text) == _norm(f[1:])
    return _norm(f) in _norm(text)


@router.get("/pending-approval", response_model=list[schemas.CaseOut])
def list_pending_approval(db: Session = Depends(get_db)):
    """
    باید قبل از /{case_id} تعریف شود؛ وگرنه «pending-approval» به‌عنوان case_id
    خوانده می‌شد و همیشه ۴۲۲ برمی‌گشت (B2، بازبینی 1405/07/20).

    SANJESH.md بخش ۹ (D-71): پرونده‌هایی که ثبت‌نام/تشکیل‌شان هنوز تأیید مالی یا
    مدیر را نگرفته — لیست آلارمِ «در انتظار تأیید».
    """
    return (
        db.query(models.Case)
        .filter(
            (models.Case.finance_approval == "PENDING") | (models.Case.manager_approval == "PENDING")
        )
        .all()
    )


@router.get("/code-owner")
def code_owner(code: str, db: Session = Depends(get_db), exclude_case_id: Optional[int] = None):
    """D-117: این کد موسسه مال کیست؟ (برای بررسی پیش از ورود دستی)
    D-211: «کد قبلی» یک پرونده هم گرفته‌شده حساب می‌شود (مگر کد قبلیِ همان پرونده‌ای که دارد اصلاح می‌شود)."""
    c = code_engine.norm_digits(code).strip()
    hit = db.query(models.Case).filter((models.Case.institute_code == c) | (models.Case.agency_code == c)).first()
    previous = False
    if not hit:
        hit = services.previous_codes_all(db, exclude_case_id).get(c)
        previous = True
    if not hit:
        return {"taken": False}
    p = hit.person
    return {"taken": True, "case_id": hit.id, "full_name": f"{p.first_name} {p.last_name}".strip(), "national_id": p.national_id,
            "level": code_engine.LEVELS.get(hit.level, hit.level) + (" — کد قبلیِ این پرونده؛ باطل شده" if previous else "")}


@router.get("/{case_id}", response_model=schemas.CaseOut)
def get_case(case_id: int, db: Session = Depends(get_db)):
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پیدا نشد")
    return case


@router.get("/{case_id}/other-cases")
def other_cases(case_id: int, db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """D-148: سابقه: پرونده‌های دیگر همین شخص (کد، مقطع، وضعیت، قرارداد، دوره‌های خدمت) برای تب «دوره‌های خدمت»."""
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پیدا نشد")
    out = []
    for c in db.query(models.Case).filter(models.Case.person_id == case.person_id, models.Case.id != case.id).order_by(models.Case.id):
        contract = db.query(models.Contract).filter_by(case_id=c.id).order_by(models.Contract.id.desc()).first()
        grad = db.query(models.Graduation).filter_by(case_id=c.id).order_by(models.Graduation.id.desc()).first()
        out.append({"case_id": c.id, "code": c.institute_code or c.agency_code, "level": c.level, "status": c.status,
                    "contract_no": contract.contract_no if contract else None,
                    "graduate_date": grad.graduate_date if grad else None,
                    "periods": [{"level": sp.level, "entry_year": sp.entry_year, "entry_term": sp.entry_term,
                                 "education_system": sp.education_system, "accepted_university": sp.accepted_university,
                                 "major": sp.major, "status": sp.status}
                                for sp in sorted(c.service_periods, key=lambda s: s.id)]})
    return out


@router.get("/{case_id}/summary", response_model=schemas.CaseListItem)
def get_case_summary(case_id: int, db: Session = Depends(get_db)):
    """همان ردیف جدول پرونده‌ها برای یک پرونده (برای سربرگ پروفایل)."""
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پیدا نشد")
    item = to_list_item(case)
    if case.status == "SANJESH" or not case.service_periods:  # D-170: هنوز در سنجش ← دانشگاه و رشته از ردیف سنجش
        item.sanjesh = services.sanjesh_info_for_case(db, case)
    return item


@router.patch("/{case_id}", response_model=schemas.CaseOut)
def update_case(case_id: int, payload: schemas.CaseUpdate, db: Session = Depends(get_db)):
    """کارشناس ستادی (D-60)، نظام آموزشی، پرچم پیوسته (D-62)."""
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    data = payload.model_dump(exclude_unset=True)
    services.check_version(case, data.pop("row_version", None), "این پرونده")  # D-165
    if data.get("same_time_peyvaste") is not None and case.level != "05":
        raise HTTPException(422, "«هم‌زمان در پیوسته» فقط برای مقطع 05 معنا دارد (D-62)")
    if data.get("staff_officer_id") is not None:
        so = db.get(models.User, data["staff_officer_id"])
        if not so or so.deleted_at is not None:
            raise HTTPException(404, "کارشناس ستادی پیدا نشد (یا حذف شده)")
    if "advisor_id" in data:  # D-127
        adv = db.get(models.User, data["advisor_id"]) if data["advisor_id"] else None
        if not adv or adv.deleted_at is not None or not adv.active:
            raise HTTPException(422, "کارشناس جذب پیدا نشد (یا غیرفعال است)")
    for k, v in data.items():
        setattr(case, k, v)
    case.row_version = (case.row_version or 0) + 1
    services.log_action(
        db, user_id=case.advisor_id, entity_type="cases", entity_id=case.id,
        action="CASE_UPDATED", detail={k: v for k, v in data.items()},
    )
    db.commit()
    db.refresh(case)
    return case


def _fresh_own_registration(db: Session, case: models.Case, me: models.User) -> bool:
    """همان ثبت‌نامی که خود این کارشناس در ۲۴ ساعت گذشته تشکیل داده (مرحله‌ی ۴ ثبت‌نام)."""
    from datetime import datetime, timedelta, timezone
    if case.advisor_id != me.id or not case.created_at:
        return False
    created = case.created_at if case.created_at.tzinfo else case.created_at.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) - created > timedelta(hours=24):
        return False
    log = (db.query(models.AuditLog).filter_by(entity_type="cases", entity_id=case.id, action="CASE_CREATED")
           .order_by(models.AuditLog.id).first())
    return log is None or log.user_id in (None, me.id)


@router.post("/{case_id}/allocate-code", response_model=schemas.CaseOut)
def allocate_code(case_id: int, payload: schemas.AllocateCodeRequest, db: Session = Depends(get_db)):
    """
    مرحله‌ی ۴ WORKFLOW.md.

    قفل هم‌زمانی (D-67): طبق تصمیم ابراهیم عمداً اضافه نشده — هر پرونده یک
    کارشناسِ مشخص دارد و تشکیل هم‌زمانِ پرونده اصلاً مجاز نیست (سیاست کاری
    موسسه، نه محدودیت فنی). اگر بعداً این سیاست عوض شد و اختصاص کد هم‌زمان
    لازم شد، همین‌جا باید یک قفل سطح-ردیف (SELECT ... FOR UPDATE) یا تراکنش
    SERIALIZABLE اضافه شود.
    """
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    if case.institute_code or case.agency_code:
        raise HTTPException(409, "این پرونده قبلاً کد دارد؛ کد هرگز عوض نمی‌شود (D-12)")
    # D-128: صدور کد برای پرونده‌های موجود فقط مدیر و دسترسی کل؛ کارشناس فقط در همان ثبت‌نامِ تازه‌ی خودش (۲۴ ساعت)
    me = auth.current_user_obj(db)
    if me is not None and me.role not in auth.ADMIN_ROLES and not _fresh_own_registration(db, case, me):
        raise HTTPException(403, "صدور کد موسسه برای پرونده‌های موجود فقط با مدیر یا دسترسی کل است")

    try:
        code = services.allocate_code_for_case(db, case, payload.year, payload.entry)
    except (code_engine.CodeError, ValueError) as e:
        db.rollback()
        raise HTTPException(422, str(e))

    services.log_action(
        db, user_id=case.advisor_id, entity_type="cases", entity_id=case.id,
        action="CODE_ASSIGNED", detail={"code": code},
    )
    services.promote_folder_to_code(db, case)  # D-97: پوشه‌ی بی‌کد → مسیر استاندارد با کد
    db.commit()
    db.refresh(case)
    return case


class SetCodeIn(BaseModel):
    code: str = Field(min_length=10, max_length=20)


@router.post("/{case_id}/set-code", response_model=schemas.CaseOut)
def set_code(case_id: int, payload: SetCodeIn, me: models.User = Depends(auth.require_roles("دسترسی_کل")), db: Session = Depends(get_db)):
    """D-117: ورود دستی کد موسسه‌ای که فرد از قبل دارد (فقط دسترسی کل). کد تکراری پذیرفته نمی‌شود و
    گفته می‌شود مال کیست. ۱۱ رقم = موسسه، ۱۰ رقم = نمایندگی (کد نمایندگی باید در تنظیمات تعریف شده باشد)."""
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    if case.institute_code or case.agency_code:
        raise HTTPException(409, "این پرونده قبلاً کد دارد؛ کد عوض نمی‌شود (D-12)")
    raw = code_engine.norm_digits(payload.code).strip().replace(" ", "")
    try:
        parsed = code_engine.parse(raw)
    except code_engine.CodeError as e:
        raise HTTPException(422, f"کد نامعتبر: {e}")
    owner = code_owner(raw, db, case.id)
    if owner["taken"]:
        raise HTTPException(409, f"کد {raw} تکراری است؛ مال «{owner['full_name']}» (کد ملی {owner['national_id']}، {owner['level']}) است")
    if parsed.level != case.level:
        raise HTTPException(409, f"مقطع داخل کد ({code_engine.LEVELS.get(parsed.level, parsed.level)}) با مقطع پرونده "
                                 f"({code_engine.LEVELS.get(case.level, case.level)}) یکی نیست")
    if isinstance(parsed, code_engine.AgencyCode):
        ag = db.query(models.Agency).filter_by(code=parsed.agency).first()
        if not ag:
            raise HTTPException(422, f"نمایندگی با کد {parsed.agency} در «تنظیمات ← نمایندگی‌ها» تعریف نشده است")
        case.agency_id, case.agency_code = ag.id, raw
    else:
        case.agency_id, case.institute_code = None, raw
    db.flush()
    services.log_action(db, user_id=me.id, entity_type="cases", entity_id=case.id, action="CODE_ASSIGNED", detail={"code": raw, "manual": True})
    services.promote_folder_to_code(db, case)
    db.commit()
    db.refresh(case)
    return case


class FixCodeIn(BaseModel):
    code: str = Field(min_length=10, max_length=20)
    reason: str = Field(default="", max_length=400)  # D-161: دسترسی کل بدون دلیل هم اصلاح می‌کند


@router.post("/{case_id}/fix-code", response_model=schemas.CaseOut)
def fix_code(case_id: int, payload: FixCodeIn, me: models.User = Depends(auth.require_roles("دسترسی_کل")), db: Session = Depends(get_db)):
    """D-147: اصلاح کد موسسه‌ای که اشتباه ثبت شده (غلط تایپی، کد شخص دیگر…) — فقط دسترسی کل و با دلیل.
    D-12 (کد عوض نمی‌شود) برای عوض شدن مسیر تحصیلی است؛ این فقط درست کردن اشتباه ثبت است. همان قانون‌های
    ورود دستی: کد معتبر، تکراری نباشد، مقطع داخل کد = مقطع پرونده. پوشه‌ی پرونده به نام کد درست منتقل می‌شود
    و کد قبلی و دلیل در تاریخچه می‌ماند."""
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    old = case.institute_code or case.agency_code
    if not old:
        raise HTTPException(409, "این پرونده هنوز کد ندارد؛ از «صدور کد» یا «ورود کد موسسه» استفاده کنید")
    raw = code_engine.norm_digits(payload.code).strip().replace(" ", "")
    if raw == old:
        raise HTTPException(409, "کد تازه با کد فعلی یکی است")
    try:
        parsed = code_engine.parse(raw)
    except code_engine.CodeError as e:
        raise HTTPException(422, f"کد نامعتبر: {e}")
    owner = code_owner(raw, db, case.id)
    if owner["taken"]:
        raise HTTPException(409, f"کد {raw} تکراری است؛ مال «{owner['full_name']}» (کد ملی {owner['national_id']}، {owner['level']}) است")
    level_note = None
    if parsed.level != case.level:  # D-161: مقطع داخل کد = مقطع قرارداد؛ دسترسی کل با اصلاح کد، مقطع پرونده را هم درست می‌کند
        level_note = f"{code_engine.LEVELS.get(case.level, case.level)} ← {code_engine.LEVELS.get(parsed.level, parsed.level)}"
        case.level = parsed.level
        if case.level != "05":
            case.same_time_peyvaste = None
    if isinstance(parsed, code_engine.AgencyCode):
        ag = db.query(models.Agency).filter_by(code=parsed.agency).first()
        if not ag:
            raise HTTPException(422, f"نمایندگی با کد {parsed.agency} در «تنظیمات ← نمایندگی‌ها» تعریف نشده است")
        case.institute_code, case.agency_id, case.agency_code = None, ag.id, raw
    else:
        case.agency_code, case.agency_id, case.institute_code = None, None, raw
    if old not in (case.previous_codes or []):
        case.previous_codes = [*(case.previous_codes or []), old]  # D-160
    case.code_verified_by = None  # کد عوض شد؛ تأیید قبلی مال کد قبلی بود
    case.row_version = (case.row_version or 0) + 1
    db.flush()
    services.log_action(db, user_id=me.id, entity_type="cases", entity_id=case.id, action="CODE_CORRECTED",
                        detail={"from": old, "to": raw, "reason": " ".join((payload.reason or "").split()) or None, "level": level_note})
    services.move_folder_after_code_fix(db, case, old)
    db.commit()
    db.refresh(case)
    return case


@router.delete("/{case_id}/previous-codes", response_model=schemas.CaseOut)
def delete_previous_code(case_id: int, code: str = Query(..., min_length=5), me: models.User = Depends(auth.require_roles("دسترسی_کل")),
                         db: Session = Depends(get_db)):
    """D-205: حذف یک «کد قبلی» از زیر کد اصلی پرونده — فقط دسترسی کل. کد فعلی و پوشه دست نمی‌خورند؛ حذف در تاریخچه ثبت می‌شود."""
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    prev = list(case.previous_codes or [])
    if code not in prev:
        raise HTTPException(404, "این کد در کدهای قبلی این پرونده نیست")
    prev.remove(code)
    case.previous_codes = prev or None
    case.row_version = (case.row_version or 0) + 1
    services.log_action(db, user_id=me.id, entity_type="cases", entity_id=case.id, action="PREVIOUS_CODE_REMOVED", detail={"code": code})
    db.commit()
    db.refresh(case)
    return case


class ChangeContractIn(BaseModel):
    level: str = Field(pattern=r"^0[1-7]$")
    entry_year: Optional[int] = Field(default=None, ge=1390, le=1499)  # برای پرونده‌ی بی‌کد که همین‌جا کد می‌گیرد
    entry_term: Optional[str] = None
    issue_code: bool = False
    reason: str = Field(default="", max_length=400)


@router.post("/{case_id}/change-contract", response_model=schemas.CaseOut)
def change_contract(case_id: int, payload: ChangeContractIn, me: models.User = Depends(auth.require_roles("مدیر", "دسترسی_کل")),
                    db: Session = Depends(get_db)):
    """D-163: «تغییر نوع قرارداد» (مثلاً معلوم شد قرارداد کاردانی‌کارشناسی بوده نه کاردانی). مقطع پرونده عوض می‌شود؛
    اگر کد دارد، کد تازه با همان سال و ورودی و مقطع تازه صادر می‌شود، کد قبلی در «کدهای قبلی» می‌ماند (جستجو با آن هم
    پیدا می‌کند) و پوشه به نام کد تازه منتقل می‌شود. دوره‌های خدمت دست نمی‌خورند."""
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    if payload.level == case.level:
        raise HTTPException(409, "نوع قرارداد همین است")
    old_level = case.level
    old = case.institute_code or case.agency_code
    case.level = payload.level
    case.contract_verified_by = None  # نوع قرارداد عوض شد؛ دوباره از روی قرارداد تأیید شود
    if case.level != "05":
        case.same_time_peyvaste = None
    new_code = None
    if old:
        try:
            parsed = code_engine.parse(old)
        except code_engine.CodeError as e:
            raise HTTPException(422, f"کد فعلی ({old}) قابل خواندن نیست: {e}")
        entry = getattr(parsed, "entry", None)
        case.institute_code = case.agency_code = None
        db.flush()
        try:
            new_code = services.allocate_code_for_case(db, case, parsed.year, entry)
        except (code_engine.CodeError, ValueError) as e:
            raise HTTPException(422, str(e))
        case.previous_codes = [*(case.previous_codes or []), old] if old not in (case.previous_codes or []) else case.previous_codes
        case.code_verified_by = None
        services.move_folder_after_code_fix(db, case, old)
    elif payload.issue_code:
        if not payload.entry_year or payload.entry_term not in ("مهر", "بهمن"):
            raise HTTPException(422, "برای صدور کد، سال و ورودی (مهر/بهمن) لازم است")
        new_code = services.allocate_code_for_case(db, case, payload.entry_year, "01" if payload.entry_term == "مهر" else "02")
        services.promote_folder_to_code(db, case)
    case.contract_verified_by = None  # نوع قرارداد تازه دوباره باید تأیید شود
    case.row_version = (case.row_version or 0) + 1
    services.log_action(db, user_id=me.id, entity_type="cases", entity_id=case.id, action="CONTRACT_CHANGED",
                        detail={"level": f"{code_engine.LEVELS.get(old_level, old_level)} ← {code_engine.LEVELS.get(case.level, case.level)}",
                                "from": old, "to": new_code, "reason": payload.reason or None})
    db.commit()
    db.refresh(case)
    return case


class VerifyIn(BaseModel):
    field: str = Field(pattern=r"^(code|contract|nid)$")
    verified: bool = True


@router.post("/{case_id}/verify", response_model=schemas.CaseOut)
def verify(case_id: int, payload: VerifyIn, me: models.User = Depends(auth.require_roles("مدیر", "دسترسی_کل")), db: Session = Depends(get_db)):
    """D-165: «تأییدشده از روی مدرک اصلی» برای کد موسسه، نوع قرارداد یا کد ملی. تأییدشده‌ها را هیچ همگام‌سازی یا
    اصلاح خودکاری (اکسل، فایل حسابداری) عوض نمی‌کند."""
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    stamp = f"{me.full_name} · {services.today_jalali_str()}" if payload.verified else None
    if payload.field == "code":
        if payload.verified and not (case.institute_code or case.agency_code):
            raise HTTPException(409, "پرونده کد ندارد")
        case.code_verified_by = stamp
    elif payload.field == "contract":
        case.contract_verified_by = stamp
    else:
        p = case.person
        if payload.verified and services.is_temp_national_id(p.national_id):
            raise HTTPException(409, "کد ملی موقت است؛ اول کد ملی واقعی را ثبت کنید")
        p.nid_verified_by = stamp
    services.log_action(db, user_id=me.id, entity_type="cases", entity_id=case.id, action="VERIFIED",
                        detail={"field": payload.field, "verified": payload.verified})
    db.commit()
    db.refresh(case)
    return case


@router.post("/{case_id}/folder", response_model=schemas.CaseOut)
def set_folder_path(case_id: int, folder_path: str, db: Session = Depends(get_db)):
    """
    مرحله‌ی ۵ WORKFLOW.md. مسیر واقعی را Local Agent می‌سازد و برمی‌گرداند؛
    این endpoint فقط همان مسیر را در پرونده ثبت می‌کند. ساخت واقعی پوشه در
    این فاز (بک‌اند API) پیاده نشده — به ماژول Local Agent سپرده شده است.
    """
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    if not (case.institute_code or case.agency_code):
        raise HTTPException(409, "قبل از ساخت پوشه، پرونده باید کد داشته باشد")
    case.folder_path = folder_path
    services.log_action(
        db, user_id=case.advisor_id, entity_type="cases", entity_id=case.id,
        action="FOLDER_CREATED", detail={"folder_path": folder_path},
    )
    db.commit()
    db.refresh(case)
    return case


@router.post("/{case_id}/approve-finance", response_model=schemas.CaseOut)
def approve_finance(
    case_id: int, decision: schemas.ApprovalStatus, approver_id: Optional[int] = None,
    user: models.User = Depends(auth.require_perm("finance")), db: Session = Depends(get_db),
):
    """decision: APPROVED یا REJECTED (PENDING فقط حالت اولیه است، ورودی معتبر نیست)."""
    if decision == "PENDING":
        raise HTTPException(422, "decision باید APPROVED یا REJECTED باشد")
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    case.finance_approval = decision
    services.log_action(
        db, user_id=user.id, entity_type="cases", entity_id=case.id,
        action="FINANCE_APPROVAL", detail={"decision": decision},
    )
    db.commit()
    db.refresh(case)
    return case


@router.post("/{case_id}/approve-manager", response_model=schemas.CaseOut)
def approve_manager(
    case_id: int, decision: schemas.ApprovalStatus, approver_id: Optional[int] = None,
    user: models.User = Depends(auth.require_perm("approve_manager")), db: Session = Depends(get_db),
):
    if decision == "PENDING":
        raise HTTPException(422, "decision باید APPROVED یا REJECTED باشد")
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    case.manager_approval = decision
    services.log_action(
        db, user_id=user.id, entity_type="cases", entity_id=case.id,
        action="MANAGER_APPROVAL", detail={"decision": decision},
    )
    db.commit()
    db.refresh(case)
    return case


# ---------------------------------------------------------------- D-173: حذف پرونده‌ی اضافه (نه خود نفر)

@router.get("/{case_id}/delete-preview", dependencies=[Depends(auth.require_roles("مدیر"))])
def case_delete_preview(case_id: int, db: Session = Depends(get_db)):
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    return services.case_delete_plan(db, case)


@router.delete("/{case_id}")
def delete_case(case_id: int, reason: str = Query(..., min_length=3), target_case_id: Optional[int] = None,
                me: models.User = Depends(auth.require_roles("مدیر")), db: Session = Depends(get_db)):
    """پرونده‌ی تکراری/اضافه‌ی یک نفر پاک می‌شود؛ مدرک، ردیف سنجش و دوره‌اش به پرونده‌ی دیگر همان نفر می‌رود.
    فقط مدیر و دسترسی کل؛ سابقه با دلیل در تاریخچه‌ی نفر."""
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    target = db.get(models.Case, target_case_id) if target_case_id else None
    try:
        out = services.delete_case(db, case, reason=reason.strip(), user_id=me.id, target=target)
    except ValueError as e:
        db.rollback()
        raise HTTPException(409, str(e))
    db.commit()
    return out

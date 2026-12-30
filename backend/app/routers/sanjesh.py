from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, object_session

from .. import auth, models, schemas, services
from ..database import get_db

router = APIRouter(prefix="/sanjesh", tags=["sanjesh"])


def _clean_birth(data: dict) -> None:
    """D-118: سال تولد چهاررقمی شمسی (۱۳xx / ۱۴xx)."""
    if data.get("birth_year"):
        y = services.birth_year_of(data["birth_year"])
        if not y:
            raise HTTPException(422, "سال تولد باید چهاررقمی شمسی باشد (مثلاً ۱۳۸۰)")
        data["birth_year"] = y


def _to_entry_out(entry: models.SanjeshEntry, period: models.SanjeshPeriod) -> schemas.SanjeshEntryOut:
    out = schemas.SanjeshEntryOut.model_validate(entry, from_attributes=True)
    out.is_complete = services.sanjesh_entry_is_complete(entry, period)
    out.needs_alarm = services.sanjesh_needs_alarm(entry, period)
    out.passed = services.sanjesh_passed(entry)
    out.failed = services.sanjesh_failed(entry)
    out.passed_sides = services.sanjesh_passed_sides(entry)
    if entry.case_id:
        case = entry.case if hasattr(entry, "case") else None
        if case is not None:
            out.case_code = case.institute_code or case.agency_code
            out.case_status = case.status
            out.case_level = case.level
            sp = next((x for x in case.service_periods if x.status == "خدمات"), None)  # D-161
            if sp is not None:
                from ..engines import code_engine as _ce
                out.open_period = " · ".join(str(v) for v in (_ce.LEVELS.get(sp.level, sp.level), sp.accepted_university, sp.major,
                                                              f"{sp.entry_term} {sp.entry_year}") if v)
    if entry.advisor_id:
        advisor = entry.advisor if hasattr(entry, "advisor") else None
        out.advisor_name = advisor.full_name if advisor else None
    # D-118: شماره شناسنامه و سال تولد؛ اگر روی ردیف نیست از شخص
    person = entry.person if entry.person_id else None
    if person is None and entry.case_id and entry.case is not None:
        person = entry.case.person
    if person is not None:
        out.id_number = out.id_number or person.id_number
        out.birth_year = out.birth_year or services.birth_year_of(person.birth_date)
    if entry.moved_to_period_id:  # D-151
        nxt = object_session(entry).get(models.SanjeshPeriod, entry.moved_to_period_id) if object_session(entry) else None
        out.moved_to_title = nxt.title if nxt else None
    return out


@router.post("/periods", response_model=schemas.SanjeshPeriodOut,
             dependencies=[Depends(auth.require_roles("مدیر", "دسترسی_کل"))])  # D-149: لیست سنجش جدید فقط مدیر و دسترسی کل
def create_period(payload: schemas.SanjeshPeriodCreate, db: Session = Depends(get_db)):
    period = models.SanjeshPeriod(**payload.model_dump())
    db.add(period)
    db.commit()
    db.refresh(period)
    return period


@router.patch("/periods/{period_id}", response_model=schemas.SanjeshPeriodOut)
def update_period(period_id: int, payload: schemas.SanjeshPeriodUpdate, db: Session = Depends(get_db)):
    """زمان اعلام نتایج بارها تمدید/جابه‌جا می‌شود (D-82)؛ آلارم ۴۲ ساعته از همین زمان حساب می‌شود."""
    period = db.get(models.SanjeshPeriod, period_id)
    if not period:
        raise HTTPException(404, "دوره‌ی سنجش پیدا نشد")
    data = payload.model_dump(exclude_unset=True)
    if data.get("title") and data["title"] != period.title and not period.excel_title:
        period.excel_title = period.title  # D-154: نام قبلی (= عنوان اکسل) می‌ماند تا ورود دوباره لیست تکراری نسازد
    for field, value in data.items():
        setattr(period, field, value)
    db.commit()
    db.refresh(period)
    return period


STATS_TOP_UNIS = 8


@router.get("/periods/{period_id}/stats")
def period_stats(period_id: int, db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """D-146: آمار یک لیست سنجش (فقط ردیف‌هایی که کاربر می‌بیند): ثبت‌نام، نتیجه و نرخ قبولی، به تفکیک مقطع،
    نظام و دانشگاه. «هردو» دو ثبت‌نام است: در هر نظام جدا شمرده می‌شود (با نتیجه‌ی همان نظام)."""
    period = db.get(models.SanjeshPeriod, period_id)
    if not period:
        raise HTTPException(404, "دوره‌ی سنجش پیدا نشد")
    rows = [e for e in period.entries if auth.can_view_entry(me, e)]
    active = [e for e in rows if not e.withdrawn_id and not e.moved_on]  # D-208
    spaces = {w.id: (w.space or "cancel") for w in db.query(models.Withdrawal).filter(
        models.Withdrawal.id.in_([e.withdrawn_id for e in rows if e.withdrawn_id] or [-1]))}

    def bucket():
        return {"total": 0, "passed": 0, "failed": 0}

    def add(b, passed, failed):
        b["total"] += 1
        b["passed"] += int(passed)
        b["failed"] += int(failed)

    totals = bucket()
    by_level, by_system, by_uni = {}, {}, {}
    # فقط دانشگاه‌های طرف قرارداد؛ متن دیگری که در ستون دانشگاه مانده («فسخ»، «گفتند نمی‌خواهند»…) دانشگاه نیست
    known = {services.uni_key(u.name): u.name for u in db.query(models.University) if not u.is_schools}

    def uni_name(v):
        if not v:
            return "نامشخص"
        if not known:
            return v
        return known.get(services.uni_key(v), "خارج از فهرست قرارداد")
    for e in active:
        add(totals, services.sanjesh_passed(e), services.sanjesh_failed(e))
        add(by_level.setdefault(e.level or "04", bucket()), services.sanjesh_passed(e), services.sanjesh_failed(e))
        for s in services.sanjesh_sides(e):
            p, f = services._side_passed(s["result"], s["result2"]), services._side_failed(s["result"], s["result2"])
            system = ("پیوسته (هم‌زمان)" if s["side"] == "pv"  # D-149: ثبت‌نام جدای پیوسته
                      else s["system"] if s["system"] not in (None, "ندارد") else "نامشخص")
            add(by_system.setdefault(system, bucket()), p, f)
            uni = uni_name(s["accepted_university"] or (e.university if s["side"] in ("main", "ga") else None))
            add(by_uni.setdefault(uni, bucket()), p, f)
    unis = sorted(by_uni.items(), key=lambda kv: (kv[0] in ("نامشخص", "خارج از فهرست قرارداد"), -kv[1]["total"]))
    top, rest = unis[:STATS_TOP_UNIS], unis[STATS_TOP_UNIS:]
    if rest:
        other = bucket()
        for _, b in rest:
            for k in other:
                other[k] += b[k]
        top.append((f"سایر ({len(rest)} دانشگاه)", other))
    reg = {"انجام_شد": 0, "در_انتظار": 0, "کنسل_کرده": 0}
    for e in active:
        reg[e.registration_status] = reg.get(e.registration_status, 0) + 1
    decided = totals["passed"] + totals["failed"]
    return {
        "title": period.title,
        "total": len(active),
        "registration": reg,
        "withdrawn": {"cancel": sum(1 for e in rows if e.withdrawn_id and spaces.get(e.withdrawn_id) != "dormant"),
                      "dormant": sum(1 for e in rows if e.withdrawn_id and spaces.get(e.withdrawn_id) == "dormant")},
        "results": {"passed": totals["passed"], "failed": totals["failed"], "pending": len(active) - decided},
        "pass_rate": round(100 * totals["passed"] / decided) if decided else None,
        "moved": sum(1 for e in rows if not e.withdrawn_id and e.moved_on),  # D-208: رفته به سنجش بعدی
        "transferred": sum(1 for e in active if e.transferred_period_id),
        "both_systems": sum(1 for e in active if e.education_system == "هردو"),
        "by_level": [{"key": k, **b} for k, b in sorted(by_level.items())],
        "by_system": [{"key": k, **b} for k, b in sorted(by_system.items(), key=lambda kv: -kv[1]["total"])],
        "by_university": [{"key": k, **b} for k, b in top],
    }


@router.get("/periods/{period_id}/delete-preview", dependencies=[Depends(auth.require_perm("sanjesh_delete_list"))])
def delete_period_preview(period_id: int, db: Session = Depends(get_db)):
    period = db.get(models.SanjeshPeriod, period_id)
    if not period:
        raise HTTPException(404, "دوره‌ی سنجش پیدا نشد")
    entries = period.entries
    return {"title": period.title, "entries": len(entries), "with_case": sum(1 for e in entries if e.case_id),
            "transferred": sum(1 for e in entries if e.transferred_period_id)}


@router.delete("/periods/{period_id}")
def delete_period(period_id: int, me: models.User = Depends(auth.require_perm("sanjesh_delete_list")), db: Session = Depends(get_db)):
    """
    D-109: حذف کل یک لیست سنجش (تکراری یا اشتباهی) — فقط مدیر و دسترسی کل.
    همه‌ی ردیف‌های همان لیست پاک می‌شوند؛ پرونده‌ها، اشخاص، دوره‌های خدمت و قراردادها دست نمی‌خورند.
    """
    period = db.get(models.SanjeshPeriod, period_id)
    if not period:
        raise HTTPException(404, "دوره‌ی سنجش پیدا نشد")
    ids = [e.id for e in period.entries]
    db.query(models.Withdrawal).filter(models.Withdrawal.entry_id.in_(ids or [-1])).update({"entry_id": None}, synchronize_session=False)
    # D-208: کسانی که به همین لیست منتقل شده بودند به لیست قبلی‌شان برمی‌گردند (وگرنه در هیچ لیستی نمی‌مانند)
    db.query(models.SanjeshEntry).filter_by(moved_to_period_id=period_id).update({"moved_to_period_id": None}, synchronize_session=False)
    title, n = period.title, len(ids)
    db.delete(period)  # ردیف‌ها با cascade
    services.log_action(db, user_id=me.id, entity_type="sanjesh_periods", entity_id=period_id, action="SANJESH_PERIOD_DELETED",
                        detail={"title": title, "entries": n})
    db.commit()
    return {"deleted": True, "title": title, "entries": n}


@router.get("/periods", response_model=list[schemas.SanjeshPeriodOut])
def list_periods(db: Session = Depends(get_db)):
    out = []
    for p in db.query(models.SanjeshPeriod).all():
        o = schemas.SanjeshPeriodOut.model_validate(p, from_attributes=True)
        o.similar = [{"id": x.id, "title": x.title} for x in services.similar_sanjesh_periods(db, p)]  # D-154
        out.append(o)
    return out


@router.post("/periods/{period_id}/merge-into", dependencies=[Depends(auth.require_roles("مدیر", "دسترسی_کل"))])
def merge_period(period_id: int, payload: schemas.PeriodMergeIn, db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """D-154: لیست تکراری (مثلاً ساخته‌شده از ورود دوباره‌ی اکسل بعد از تغییر نام) در لیست مقصد ادغام می‌شود: ردیف‌ها
    به مقصد می‌روند؛ اگر همان کد ملی آنجا هست، روی همان ردیف می‌نشیند و فقط جاهای خالی پر می‌شود. این لیست حذف می‌شود
    و نام لیست مقصد می‌ماند."""
    src, dst = db.get(models.SanjeshPeriod, period_id), db.get(models.SanjeshPeriod, payload.target_id)
    if not src or not dst:
        raise HTTPException(404, "لیست سنجش پیدا نشد")
    if src.id == dst.id:
        raise HTTPException(409, "یک لیست را نمی‌شود در خودش ادغام کرد")
    if (src.season == "سالانه_ارشد") != (dst.season == "سالانه_ارشد"):
        raise HTTPException(409, "لیست ارشد و غیرارشد ادغام نمی‌شوند")
    skip = {"id", "period_id", "national_id", "created_at", "withdrawn_id"}
    existing = {}
    for e in dst.entries:
        existing.setdefault(e.national_id, e)
    moved = merged = 0
    for e in list(src.entries):
        same = existing.get(e.national_id)
        if same is None:
            e.period_id = dst.id
            existing[e.national_id] = e
            moved += 1
            continue
        for col in models.SanjeshEntry.__table__.columns:
            k = col.name
            if k not in skip and getattr(same, k) in (None, "", [], "ندارد") and getattr(e, k) not in (None, "", [], "ندارد"):
                setattr(same, k, getattr(e, k))
        for w in db.query(models.Withdrawal).filter_by(entry_id=e.id):
            w.entry_id = same.id
        db.delete(e)
        merged += 1
    db.flush()
    for e in db.query(models.SanjeshEntry).filter_by(moved_to_period_id=src.id):
        e.moved_to_period_id = dst.id if e.period_id != dst.id else None
    if not dst.excel_title:
        dst.excel_title = src.excel_title or src.title
    if not dst.results_announce_at and src.results_announce_at:
        dst.results_announce_at = src.results_announce_at
    title = src.title
    db.expire(src, ["entries"])
    db.delete(src)
    services.log_action(db, user_id=me.id, entity_type="sanjesh_periods", entity_id=dst.id, action="SANJESH_PERIODS_MERGED",
                        detail={"from": title, "into": dst.title, "moved": moved, "merged": merged})
    db.commit()
    return {"target_id": dst.id, "title": dst.title, "moved": moved, "merged": merged}


@router.post("/periods/{period_id}/entries", response_model=schemas.SanjeshEntryOut)
def add_entry(period_id: int, payload: schemas.SanjeshEntryCreate, db: Session = Depends(get_db),
              me: models.User = Depends(auth.require_user)):
    period = db.get(models.SanjeshPeriod, period_id)
    if not period:
        raise HTTPException(404, "دوره‌ی سنجش پیدا نشد")
    if period.season != "سالانه_ارشد" and not payload.level:
        raise HTTPException(422, "مقطع برای لیست‌های غیر ارشد اجباری است")

    # D-128: کارشناس فقط داوطلب خودش را ثبت می‌کند؛ برای کارشناس دیگر فقط مدیر و دسترسی کل
    if payload.advisor_id != me.id and me.role not in auth.ADMIN_ROLES:
        raise HTTPException(403, "هر کارشناس فقط داوطلب خودش را ثبت می‌کند؛ ثبت برای کارشناس دیگر فقط با مدیر یا دسترسی کل است")
    data = payload.model_dump()
    _clean_birth(data)
    data["university"] = services.check_university(db, data.get("university"))  # D-128: فقط دانشگاه‌های طرف قرارداد
    # D-148: اگر همین شخص (کد ملی) در همین لیست هست، ردیف تکراری ساخته نمی‌شود: فقط خانه‌های خالی همان ردیف پر می‌شود
    same = db.query(models.SanjeshEntry).filter_by(period_id=period_id, national_id=data.get("national_id"), withdrawn_id=None).first()
    if same is not None:
        if same.advisor_id != me.id and me.role not in auth.ADMIN_ROLES and not auth.can_edit_entry(me, same):
            raise HTTPException(409, "این شخص در همین لیست سنجش هست و داوطلب کارشناس دیگری است")
        filled = [k for k, v in data.items() if v not in (None, "", [], "ندارد") and getattr(same, k, None) in (None, "", [], "ندارد")]
        for k in filled:
            setattr(same, k, data[k])
        services.log_action(db, user_id=me.id, entity_type="sanjesh_entries", entity_id=same.id,
                            action="SANJESH_ENTRY_UPDATED", detail={"merged": True, "filled": filled})
        db.commit()
        db.refresh(same)
        out = _to_entry_out(same, period)
        out.merged = True
        return out
    entry = models.SanjeshEntry(period_id=period_id, **data)
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return _to_entry_out(entry, period)


@router.get("/periods/{period_id}/entries", response_model=list[schemas.SanjeshEntryOut])
def list_entries(period_id: int, only_incomplete: bool = False, db: Session = Depends(get_db),
                 me: models.User = Depends(auth.require_user)):
    """only_incomplete=true همان دکمه‌ی «پیدا کردن اطلاعات ناقص» است."""
    period = db.get(models.SanjeshPeriod, period_id)
    if not period:
        raise HTTPException(404, "دوره‌ی سنجش پیدا نشد")
    entries = db.query(models.SanjeshEntry).filter_by(period_id=period_id).filter(models.SanjeshEntry.withdrawn_id.is_(None)).all()
    entries = [e for e in entries if auth.can_view_entry(me, e)]  # D-127
    out = [_to_entry_out(e, period) for e in entries]
    for o, e in zip(out, entries):
        o.can_edit = auth.can_edit_entry(me, e)  # D-128
        o.can_transfer = can_transfer(db, me, e)  # D-144
        o.can_move_next = can_move_next(db, me, e)  # D-151
        o.can_form_case = not e.case_id and o.can_move_next  # D-162
    pend = db.query(models.Withdrawal).filter_by(status="PENDING").all()
    pe, pc, pp = {w.entry_id for w in pend}, {w.case_id for w in pend}, {w.person_id for w in pend}
    for o in out:
        o.withdraw_pending = o.id in pe or (o.case_id in pc and o.case_id is not None) or (o.person_id in pp and o.person_id is not None)
    if only_incomplete:
        out = [e for e in out if not e.is_complete]
    return out


@router.post("/entries/{entry_id}/result", response_model=schemas.SanjeshEntryOut)
def set_result(entry_id: int, result: str | None = None, result2: str | None = None, accepted_university: str | None = None,
               side: str | None = None, db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """D-117: دو اعلام نتیجه — result = دوره‌ی اول (مجاز، مجوز، مجازشم، غیرمجاز)، result2 = دوره‌ی دوم (قبول، مردود).
    فقط پارامتر فرستاده‌شده عوض می‌شود؛ «-» یعنی پاک کردن. (سازگاری: قبول/مردود در result هم دوره‌ی دوم است.)"""
    entry = db.get(models.SanjeshEntry, entry_id)
    if not entry:
        raise HTTPException(404, "ردیف سنجش پیدا نشد")
    if not auth.can_edit_entry(me, entry):  # D-127
        raise HTTPException(403, "این داوطلب مال کارشناس دیگری است")
    period = db.get(models.SanjeshPeriod, entry.period_id)
    # D-144: نظام «هردو»: side=ak نتیجه‌ی ثبت‌نام علمی‌کاربردی را ثبت می‌کند (پیش‌فرض/ga = غیرانتفاعی)
    if side not in (None, "", "ga", "ak", "pv"):
        raise HTTPException(422, "side باید ga، ak یا pv باشد")
    if side == "ak" and entry.education_system != "هردو":
        raise HTTPException(409, "نتیجه‌ی جدای علمی‌کاربردی فقط برای نظام «هردو» است")
    if side == "pv" and not services.has_peyvaste_track(entry):  # D-149
        raise HTTPException(409, "نتیجه‌ی جدای پیوسته فقط برای کاردانی‌کارشناسی (۰۵) با «هم‌زمان در پیوسته» است")
    sfx = {"ak": "_ak", "pv": "_pv"}.get(side or "", "")
    f1, f2, fu = "result" + sfx, "result2" + sfx, "accepted_university" + sfx
    if result in models.SANJESH_STAGE2 and result2 is None:
        result, result2 = None, result
    if result is not None:
        if result not in models.SANJESH_STAGE1 + ("-", ""):
            raise HTTPException(422, "نتیجه‌ی دوره‌ی اول یکی از این‌هاست: " + "، ".join(models.SANJESH_STAGE1))
        setattr(entry, f1, result if result not in ("-", "") else None)
    if result2 is not None:
        if result2 not in models.SANJESH_STAGE2 + ("-", ""):
            raise HTTPException(422, "نتیجه‌ی دوره‌ی دوم یکی از این‌هاست: " + "، ".join(models.SANJESH_STAGE2))
        setattr(entry, f2, result2 if result2 not in ("-", "") else None)
        if getattr(entry, f2) == "قبول" and not getattr(entry, f1):
            setattr(entry, f1, "مجاز")  # قبولی دوره‌ی دوم یعنی دوره‌ی اول مجاز بوده
    if services._side_failed(getattr(entry, f1), getattr(entry, f2)):
        if accepted_university:
            raise HTTPException(422, "دانشگاه پذیرفته‌شده برای غیرمجاز / مردود معنا ندارد")
        setattr(entry, fu, None)
    elif accepted_university is not None:
        setattr(entry, fu, services.check_university(db, accepted_university or None, getattr(entry, fu)))
    if not getattr(entry, f1) and not getattr(entry, f2):
        setattr(entry, fu, None)  # بدون نتیجه، «دانشگاه پذیرفته‌شده» معنا ندارد (دانشگاه انتخابی در university است)
    if getattr(entry, fu) and not getattr(entry, f1):
        setattr(entry, f1, "مجاز")
    db.flush()
    if entry.case_id:
        services.assign_staff_officers(db, [db.get(models.Case, entry.case_id)])  # D-127
    db.commit()
    db.refresh(entry)
    return _to_entry_out(entry, period)


@router.patch("/entries/{entry_id}", response_model=schemas.SanjeshEntryOut)
def update_entry(entry_id: int, payload: schemas.SanjeshEntryUpdate, db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """
    ویرایش ردیف سنجش: ثبت شماره‌ی پیگیری/پرونده (رفع آلارم ۴۲ ساعته)، تغییر وضعیت
    ثبت‌نام (از جمله «کنسل_کرده»، D-49)، تکمیل رشته/دانشگاه/کارشناس و …
    فقط فیلدهای فرستاده‌شده عوض می‌شوند. نتیجه از /entries/{id}/result ثبت می‌شود.
    """
    entry = db.get(models.SanjeshEntry, entry_id)
    if not entry:
        raise HTTPException(404, "ردیف سنجش پیدا نشد")
    if not auth.can_edit_entry(me, entry):  # D-127
        raise HTTPException(403, "این داوطلب مال کارشناس دیگری است")
    period = db.get(models.SanjeshPeriod, entry.period_id)

    data = payload.model_dump(exclude_unset=True)
    _clean_birth(data)
    if "accepted_university" in data:  # D-110
        data["accepted_university"] = services.check_university(db, data["accepted_university"], entry.accepted_university)
    if "university" in data:  # D-128
        data["university"] = services.check_university(db, data["university"], entry.university)
    if "advisor_id" in data and data["advisor_id"] != entry.advisor_id and me.role not in auth.ADMIN_ROLES \
            and not (entry.case is not None and entry.case.staff_officer_id == me.id):
        raise HTTPException(403, "کارشناس جذب را فقط کارشناس ستادی، مدیر یا دسترسی کل عوض می‌کند")
    new_level = data.get("level", entry.level)
    if period.season != "سالانه_ارشد" and not new_level:
        raise HTTPException(422, "مقطع برای لیست‌های غیر ارشد اجباری است")
    # D-143: از «هردو» به «علمی‌کاربردی»: اطلاعات ثبت‌نام علمی‌کاربردی به ستون‌های اصلی می‌آید (از دست نمی‌رود)
    if entry.education_system == "هردو" and data.get("education_system") == "علمی‌کاربردی":
        for k in ("tracking_no", "file_no", "majors"):
            if k not in data or data[k] == getattr(entry, k):
                ak = data.get(f"{k}_ak", getattr(entry, f"{k}_ak"))
                if ak:
                    data[k] = ak
    for field, value in data.items():
        setattr(entry, field, value)
    services.log_action(
        db, user_id=entry.advisor_id, entity_type="sanjesh_entries", entity_id=entry.id,
        action="SANJESH_ENTRY_UPDATED", detail={"fields": sorted(data)},
    )
    db.flush()
    if entry.case_id:
        services.assign_staff_officers(db, [db.get(models.Case, entry.case_id)])  # D-127
    db.commit()
    db.refresh(entry)
    return _to_entry_out(entry, period)


class NoteIn(BaseModel):
    note: str = Field(default="", max_length=2000)


@router.put("/entries/{entry_id}/note", response_model=schemas.SanjeshEntryOut)
def set_note(entry_id: int, payload: NoteIn, db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """D-128: توضیحِ ردیف سنجش (ابر روی ردیف). خواندن برای هر کسی که ردیف را می‌بیند؛ نوشتن برای کسی که ردیف را تغییر می‌دهد."""
    from datetime import datetime, timezone
    entry = db.get(models.SanjeshEntry, entry_id)
    if not entry:
        raise HTTPException(404, "ردیف سنجش پیدا نشد")
    if not auth.can_edit_entry(me, entry):
        raise HTTPException(403, "شما فقط می‌توانید توضیح این داوطلب را بخوانید")
    text = payload.note.strip()
    entry.note = text or None
    entry.note_by = me.full_name if text else None
    entry.note_at = datetime.now(timezone.utc) if text else None
    services.log_action(db, user_id=me.id, entity_type="sanjesh_entries", entity_id=entry.id, action="SANJESH_NOTE",
                        detail={"note": text[:200]})
    db.commit()
    db.refresh(entry)
    out = _to_entry_out(entry, db.get(models.SanjeshPeriod, entry.period_id))
    out.can_edit = True
    return out


@router.get("/orphans")
def list_orphans(db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """D-188: پرونده‌هایی که «در سنجش» هستند ولی در هیچ لیست سنجشی ردیف ندارند (مرحله‌ی آخر ثبت‌نام
    «ثبت در لیست سنجش» زده نشده) — در صفحه‌ی سنجش دیده نمی‌شوند؛ هشدار می‌گیرند تا ثبت شوند."""
    # D-191: ردیف واردشده از اکسل case_id ندارد و فقط با person_id / کد ملی وصل است — آن هم «در لیست» حساب می‌شود
    has, pids, nids = set(), set(), set()
    for cid, pid, nid in db.query(models.SanjeshEntry.case_id, models.SanjeshEntry.person_id, models.SanjeshEntry.national_id):
        if cid is not None:
            has.add(cid)
        else:
            pids.add(pid)
            nids.add(nid)
    out = []
    for c in db.query(models.Case).filter(models.Case.status == "SANJESH").order_by(models.Case.id.desc()):
        if c.id in has or c.person is None or not auth.can_view_case(me, c):
            continue
        if c.person_id in pids or (c.person.national_id and c.person.national_id in nids):
            continue
        out.append({"case_id": c.id, "full_name": f"{c.person.first_name or ''} {c.person.last_name or ''}".strip(),
                    "code": c.institute_code or c.agency_code, "level": c.level,
                    "advisor": c.advisor.full_name if getattr(c, "advisor", None) else None,
                    "created_at": str(c.created_at or "")[:10]})
    return out


@router.get("/alarms", response_model=list[schemas.SanjeshEntryOut])
def list_alarms(db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """D-48: همه‌ی ردیف‌هایی که کمتر از ۴۲ ساعت به نتایج مانده و هنوز شماره ندارند."""
    out = []
    periods = db.query(models.SanjeshPeriod).filter(models.SanjeshPeriod.results_announce_at.is_not(None)).all()
    for period in periods:
        for entry in period.active_entries:
            if services.sanjesh_needs_alarm(entry, period) and auth.can_view_entry(me, entry):
                out.append(_to_entry_out(entry, period))
    return out


def can_transfer(db: Session, me: models.User, entry: models.SanjeshEntry) -> bool:
    """D-144: انتقال به لیست خدمات (همیشه دستی) فقط با مدیر، دسترسی کل یا کارشناس ستادیِ دانشگاه قبولی
    (برای «هردو»: دانشگاه هر کدام از ثبت‌نام‌های قبول‌شده؛ دیپلم و مهارت: کارشناس ستادیِ «مدارس»)."""
    if me.role in ("مدیر", "دسترسی_کل"):
        return True
    level = entry.level or (entry.case.level if entry.case_id and entry.case is not None else None)
    for s in services.sanjesh_sides(entry):
        if s["side"] in services.sanjesh_passed_sides(entry) and me.id in services.staff_of_university(db, s["accepted_university"], level):
            return True
    return False


@router.post("/entries/{entry_id}/to-services", response_model=schemas.SanjeshEntryOut)
def transfer_to_services(entry_id: int, payload: schemas.TransferToServicesIn, db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """
    D-88: بعد از اعلام نتیجه‌ی «مجاز»، داوطلبی که پرونده دارد با یک دکمه وارد
    لیست خدمات فعال می‌شود: دوره‌ی خدمت تازه + وضعیت پرونده «فعال». برای ۰۵ در
    مرحله‌ی کارشناسی، همان پرونده‌ی فعال یک دوره‌ی خدمت دیگر می‌گیرد (D-80).
    """
    entry = db.get(models.SanjeshEntry, entry_id)
    if not entry:
        raise HTTPException(404, "ردیف سنجش پیدا نشد")
    if not can_transfer(db, me, entry):  # D-144
        raise HTTPException(403, "انتقال به لیست خدمات فقط با مدیر، دسترسی کل یا کارشناس ستادیِ دانشگاه قبولی است")
    if not services.sanjesh_passed(entry):
        raise HTTPException(409, "فقط داوطلب «مجاز» (قبول/مجوز/مجاز/مجازشم) وارد لیست خدمات می‌شود")
    # D-144: «هردو»: کدام ثبت‌نام قبولی نهایی است؛ اگر هر دو قبول است باید انتخاب شود
    # D-149: ۰۵ + پیوسته هم چند ثبت‌نام دارد (کاردانی‌کارشناسی و پیوسته)؛ پذیرش نهایی انتخاب می‌شود
    passed = services.sanjesh_passed_sides(entry)
    sides = services.sanjesh_sides(entry)
    side = payload.side
    if len(sides) > 1:
        if side is None:
            if len(passed) > 1:
                raise HTTPException(422, "در بیش از یک ثبت‌نام قبول شده؛ انتخاب کنید پذیرش نهایی کدام است ("
                                         + "، ".join(services.SIDE_SYSTEM[s] for s in passed) + ")")
            side = passed[0]
        if side not in passed:
            raise HTTPException(409, f"در ثبت‌نام {services.SIDE_SYSTEM.get(side, side)} قبول نشده است")
    else:
        side = None
    chosen = next((s for s in sides if s["side"] == (side or "main")), sides[0])
    if not entry.case_id:
        raise HTTPException(409, "این داوطلب هنوز پرونده و کد ندارد؛ اول ثبت‌نام و تشکیل پرونده انجام شود (D-53)")
    if entry.transferred_period_id:
        raise HTTPException(409, "این ردیف قبلاً به لیست خدمات منتقل شده است")
    case = db.get(models.Case, entry.case_id)
    if case.status in ("CANCELLED", "DORMANT"):
        raise HTTPException(409, "پرونده در کنسلی/راکد است؛ اول از همان‌جا «برگشت» بزنید")
    level = chosen.get("level") or payload.level or entry.level or case.level  # D-149: پذیرش پیوسته ← ۰۶
    if case.level in ("05", "06") and level == "05":  # D-205: پیوسته هم کاردانی/کارشناسی را پوشش می‌دهد
        had_kardani = db.query(models.ServicePeriod).filter(models.ServicePeriod.case_id == case.id,
                                                            models.ServicePeriod.level == "02").count()
        level = "03" if had_kardani else "02"  # D-80: ۰۵ اول کاردانی، بعد کارشناسی
    # D-161: پرونده‌ی فارغ‌التحصیلی که قراردادش این مقطع را هنوز پوشش می‌دهد (کاردانیِ ۰۵ تمام، حالا کارشناسی) ← ادامه با همان کد
    services.check_contract_covers(db, case, level)
    from .service_periods import close_period, open_periods
    opened = open_periods(db, case.id)
    if opened and not payload.close_previous_reason:
        raise HTTPException(409, "این پرونده دوره‌ی خدمتِ باز دارد؛ بگویید دوره‌ی قبلی به چه دلیلی بسته شود "
                                 "(فارغ‌التحصیل، تغییر رشته، تغییر دانشگاه، تغییر قرارداد، انصراف یا سایر)")
    for old_sp in opened:
        close_period(db, case, old_sp, payload.close_previous_reason, payload.close_previous_note, me)
    db.flush()
    accepted = services.check_university(db, payload.accepted_university, chosen["accepted_university"]) or chosen["accepted_university"]
    system, majors = chosen["system"], chosen["majors"]  # D-143/D-144: نظام و رشته‌ی همان ثبت‌نام
    if system in (None, "هردو", "ندارد"):
        system = services.system_of_university(db, accepted) or case.education_system
    sp = models.ServicePeriod(
        case_id=case.id, entry_year=payload.entry_year, entry_term=payload.entry_term, level=level,
        education_system=payload.education_system or system,
        accepted_university=accepted,
        major=payload.major or (majors[0] if majors else None),
        university_student_id=payload.university_student_id, status="خدمات",
    )
    services.require_university_major(level, sp.accepted_university, sp.major)
    db.add(sp)
    db.flush()
    entry.transferred_period_id = sp.id
    entry.final_side = side
    case.status = "ACTIVE"
    services.sync_person_from_sanjesh(db, case.person, entry)  # D-170
    services.log_action(db, user_id=None, entity_type="cases", entity_id=case.id, action="TRANSFERRED_TO_SERVICES",
                        detail={"sanjesh_entry": entry.id, "level": level, "university": sp.accepted_university})
    db.flush()
    if entry.case_id:
        services.assign_staff_officers(db, [db.get(models.Case, entry.case_id)])  # D-127
    db.commit()
    db.refresh(entry)
    period = db.get(models.SanjeshPeriod, entry.period_id)
    out = _to_entry_out(entry, period)
    out.can_transfer = can_transfer(db, me, entry)
    return out


# ---------------------------------------------------------------- D-151: انتقال به سنجش بعدی

MOVE_FIELDS = ("full_name", "phone", "level", "majors", "education_system", "same_time_peyvaste", "majors_ak", "majors_pv",
               "case_id", "person_id", "id_number", "birth_year", "university")


def can_move_next(db: Session, me: models.User, entry: models.SanjeshEntry) -> bool:
    """D-151: مدیر، دسترسی کل، کارشناس جذبِ همین داوطلب، یا کارشناس ستادی: کارشناس ستادیِ پرونده، یا دانشگاهی که داوطلب انتخاب کرده/قبول شده
    (دیپلم و مهارت ← «مدارس»). داوطلبی که هنوز به هیچ دانشگاهی وصل نیست را هر کارشناس ستادی می‌تواند ببرد."""
    if me.role in auth.ADMIN_ROLES or entry.advisor_id == me.id:  # کارشناس جذبِ خود داوطلب هم (هنوز دست ستادی نرسیده)
        return True
    mine = auth.user_uni_keys(me)
    if not mine:
        return False  # کارشناس ستادی نیست
    if entry.case_id and entry.case is not None and (entry.case.staff_officer_id == me.id or mine & auth.case_uni_keys(entry.case)):
        return True
    names = {entry.university, *(s["accepted_university"] for s in services.sanjesh_sides(entry))} - {None, ""}
    if entry.level in services.SCHOOL_LEVELS:
        names.add(services.SCHOOLS_NAME)
    keys = {services.uni_key(n) for n in names}
    return not keys or bool(mine & keys)


@router.post("/entries/{entry_id}/move-next", response_model=schemas.SanjeshEntryOut)
def move_to_next_period(entry_id: int, payload: schemas.MoveNextIn, db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """D-151: «انتقال به سنجش بعدی»: شخص در دوره‌ی انتخابی ثبت می‌شود. اگر آنجا ردیف دارد (همان کد ملی)، روی همان ردیف
    می‌نشیند و فقط خانه‌های خالی‌اش پر می‌شود؛ وگرنه ردیف تازه (بدون نتیجه و شماره‌ی پیگیری/پرونده، ثبت‌نام «در انتظار»).
    D-208: ردیف این دوره با نتیجه‌اش فقط برای سابقه می‌ماند (برچسب «سنجش بعدی») و دیگر جزء لیست و آمار این دوره نیست."""
    entry = db.get(models.SanjeshEntry, entry_id)
    if not entry or entry.withdrawn_id:
        raise HTTPException(404, "ردیف سنجش پیدا نشد")
    if not can_move_next(db, me, entry):
        raise HTTPException(403, "انتقال به سنجش بعدی فقط با مدیر، دسترسی کل، کارشناس جذبِ همین داوطلب یا کارشناس ستادی است")
    target = db.get(models.SanjeshPeriod, payload.period_id)
    if not target:
        raise HTTPException(404, "دوره‌ی سنجش مقصد پیدا نشد")
    if target.id == entry.period_id:
        raise HTTPException(409, "دوره‌ی مقصد همان دوره‌ی فعلی است؛ یک لیست سنجش دیگر انتخاب کنید")
    data = {k: getattr(entry, k) for k in MOVE_FIELDS}
    if target.season == "سالانه_ارشد":
        data["level"] = None
    elif not data["level"] and entry.case is not None:
        data["level"] = entry.case.level
    if target.season != "سالانه_ارشد" and not data["level"]:
        raise HTTPException(422, "مقطع این داوطلب معلوم نیست؛ اول مقطع را روی ردیف ثبت کنید")
    same = (db.query(models.SanjeshEntry)
            .filter_by(period_id=target.id, national_id=entry.national_id, withdrawn_id=None).first())
    if same is not None:
        filled = [k for k, v in data.items() if v not in (None, "", [], "ندارد") and getattr(same, k, None) in (None, "", [], "ندارد")]
        for k in filled:
            setattr(same, k, data[k])
        same.moved_to_period_id = None  # D-208: اگر قبلاً از مقصد رفته بود، حالا برگشته
        dest, merged = same, True
    else:
        dest = models.SanjeshEntry(period_id=target.id, national_id=entry.national_id, advisor_id=entry.advisor_id,
                                   registration_status="در_انتظار", **data)
        db.add(dest)
        filled, merged = list(data), False
    entry.moved_to_period_id = target.id
    db.flush()
    services.log_action(db, user_id=me.id, entity_type="sanjesh_entries", entity_id=dest.id, action="SANJESH_MOVED_NEXT",
                        detail={"from_entry": entry.id, "from_period": entry.period_id, "to_period": target.id,
                                "merged": merged, "filled": filled})
    db.commit()
    db.refresh(dest)
    out = _to_entry_out(dest, target)
    out.merged = merged
    return out


@router.post("/entries/{entry_id}/undo-move", response_model=schemas.SanjeshEntryOut)
def undo_move(entry_id: int, db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """D-208: لغو انتقال: ردیف دوباره جزء همین لیست می‌شود. ردیفِ لیست مقصد دست نمی‌خورد (شاید آنجا کار شده)."""
    entry = db.get(models.SanjeshEntry, entry_id)
    if not entry or entry.withdrawn_id or not entry.moved_on:
        raise HTTPException(404, "ردیف منتقل‌شده پیدا نشد")
    if not can_move_next(db, me, entry):
        raise HTTPException(403, "لغو انتقال فقط با مدیر، دسترسی کل، کارشناس جذبِ همین داوطلب یا کارشناس ستادی است")
    services.log_action(db, user_id=me.id, entity_type="sanjesh_entries", entity_id=entry.id, action="SANJESH_MOVE_UNDONE",
                        detail={"to_period": entry.moved_to_period_id})
    entry.moved_to_period_id = None
    db.commit()
    db.refresh(entry)
    return _to_entry_out(entry, db.get(models.SanjeshPeriod, entry.period_id))



# ---------------------------------------------------------------- D-162: تشکیل پرونده از لیست سنجش

def _entry_person(db: Session, entry: models.SanjeshEntry):
    if entry.person_id and entry.person is not None:
        return entry.person
    return db.query(models.Person).filter_by(national_id=entry.national_id).first()


def _entry_level(entry: models.SanjeshEntry, period) -> str | None:
    if period is not None and period.season == "سالانه_ارشد":
        return "04"
    return entry.level


def _covers(db: Session, case: models.Case, level: str | None) -> bool:
    if not level or case.status in ("CANCELLED", "DORMANT"):
        return False
    lv = level
    if case.level in ("05", "06") and level == "05":  # D-205: پیوسته هم کاردانی/کارشناسی را پوشش می‌دهد
        lv = "03" if any(sp.level == "02" for sp in case.service_periods) else "02"
    try:
        services.check_contract_covers(db, case, lv)
        return True
    except HTTPException:
        return False


@router.get("/entries/{entry_id}/case-options")
def case_options(entry_id: int, db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """D-162: برای ردیف بی‌پرونده: پرونده‌های قبلی همین شخص و اینکه قراردادشان این مقطع را پوشش می‌دهد یا نه،
    و پیشنهاد: «ادامه با همان کد» یا «پرونده‌ی تازه با نوع قرارداد»."""
    from ..engines import code_engine
    entry = db.get(models.SanjeshEntry, entry_id)
    if not entry:
        raise HTTPException(404, "ردیف سنجش پیدا نشد")
    period = db.get(models.SanjeshPeriod, entry.period_id)
    level = _entry_level(entry, period)
    person = _entry_person(db, entry)
    cases = []
    for c in (person.cases if person is not None else []):
        cases.append({"case_id": c.id, "code": c.institute_code or c.agency_code, "level": c.level,
                      "level_name": code_engine.LEVELS.get(c.level, c.level), "status": c.status,
                      "covers": _covers(db, c, level),
                      "periods": [f"{code_engine.LEVELS.get(sp.level, sp.level)} · {sp.status}" for sp in c.service_periods]})
    cover = [c for c in cases if c["covers"]]
    import re
    t = (period.title if period else "").translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
    m = re.search(r"14\d\d", t) or re.search(r"(?<!\d)(4\d\d)(?!\d)", t)
    year = (int(m.group(0)) + (1000 if len(m.group(0)) == 3 else 0)) if m else services.today_jalali()[0]
    term = period.season if period and period.season in ("مهر", "بهمن") else ("بهمن" if "بهمن" in t else "مهر")
    return {"person_id": person.id if person else None, "level": level, "level_name": code_engine.LEVELS.get(level or "", level),
            "cases": cases, "suggest": ({"mode": "continue", "case_id": cover[0]["case_id"]} if len(cover) == 1 else
                                        {"mode": "new", "contract_level": level}),
            "ambiguous": len(cover) > 1, "entry_year": year, "entry_term": term}


@router.post("/entries/{entry_id}/form-case", response_model=schemas.SanjeshEntryOut)
def form_case(entry_id: int, payload: schemas.FormCaseIn, db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """D-162: «تشکیل پرونده» از لیست سنجش. ادامه: ردیف به پرونده‌ی قبلی (همان کد) وصل می‌شود؛ پرونده‌ی فارغ‌التحصیل
    «در سنجش» می‌شود. تازه: شخص (اگر نیست، از همین ردیف) + پرونده با نوع قرارداد انتخابی + کد موسسه (اختیاری)."""
    entry = db.get(models.SanjeshEntry, entry_id)
    if not entry or entry.withdrawn_id:
        raise HTTPException(404, "ردیف سنجش پیدا نشد")
    if not can_move_next(db, me, entry):
        raise HTTPException(403, "تشکیل پرونده از لیست سنجش با کارشناس جذبِ همین داوطلب، کارشناس ستادی، مدیر یا دسترسی کل است")
    if entry.case_id:
        raise HTTPException(409, "این ردیف از قبل پرونده دارد")
    period = db.get(models.SanjeshPeriod, entry.period_id)
    if payload.mode == "continue":
        case = db.get(models.Case, payload.case_id or 0)
        person = _entry_person(db, entry)
        if not case or person is None or case.person_id != person.id:
            raise HTTPException(404, "پرونده‌ی این شخص پیدا نشد")
        if not _covers(db, case, _entry_level(entry, period)):
            raise HTTPException(409, "قرارداد این پرونده این مقطع را پوشش نمی‌دهد؛ «پرونده‌ی تازه» با نوع قرارداد درست بسازید")
        if case.status == "GRADUATED":
            case.status = "SANJESH"
        action = "SANJESH_CASE_CONTINUED"
    else:
        level = payload.contract_level
        if not level:
            raise HTTPException(422, "نوع قرارداد (مقطع پرونده) را انتخاب کنید")
        person = _entry_person(db, entry)
        if person is None:
            first, _, last = (entry.full_name or "").strip().partition(" ")
            person = models.Person(national_id=entry.national_id, first_name=first or entry.full_name or "", last_name=last,
                                   phone_mobile=entry.phone, id_number=entry.id_number)
            db.add(person)
            db.flush()
        case = models.Case(person_id=person.id, level=level, advisor_id=entry.advisor_id or me.id, status="SANJESH",
                           education_system=entry.education_system if entry.education_system in ("علمی‌کاربردی", "غیرانتفاعی") else "ندارد",
                           finance_approval="PENDING", manager_approval="PENDING")
        db.add(case)
        db.flush()
        services.ensure_document_checklist(db, case)
        services.copy_documents_from_previous(db, case)
        if payload.issue_code:
            if not payload.entry_year or not payload.entry_term:
                raise HTTPException(422, "برای صدور کد، سال و ورودی (مهر/بهمن) لازم است")
            from ..engines import code_engine
            try:
                services.allocate_code_for_case(db, case, payload.entry_year, "01" if payload.entry_term == "مهر" else "02")
            except (code_engine.CodeError, ValueError) as e:
                raise HTTPException(422, str(e))
            services.promote_folder_to_code(db, case)
        action = "SANJESH_CASE_FORMED"
    entry.case_id = case.id
    entry.person_id = case.person_id
    services.sync_person_from_sanjesh(db, case.person, entry)  # D-170
    if case.education_system in (None, "ندارد") and entry.education_system in ("علمی‌کاربردی", "غیرانتفاعی"):
        case.education_system = entry.education_system
    services.log_action(db, user_id=me.id, entity_type="cases", entity_id=case.id, action=action,
                        detail={"sanjesh_entry": entry.id, "code": case.institute_code or case.agency_code, "level": case.level})
    db.commit()
    db.refresh(entry)
    out = _to_entry_out(entry, period)
    out.can_transfer = can_transfer(db, me, entry)
    out.can_move_next = can_move_next(db, me, entry)
    return out

"""
D-165: صفحه‌ی «اصلاح داده» — همه‌ی کمبودها و ناهمخوانی‌ها در یک جا، با شمارنده‌ای که باید به صفر برسد.
بخش‌ها: کد ملی موقت، تکراری‌های احتمالی، منتظر تعیین قرارداد/کد (به‌ویژه ۱۴۰۲)، کد و مقطع ناهمخوان، کد ملی نامعتبر،
بدون کارشناس، بدون موبایل؛ و درصد «تأییدشده» برای کد، قرارداد و کد ملی.
"""
from collections import defaultdict

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, selectinload

from .. import auth, models, services
from ..database import get_db
from ..engines import code_engine

router = APIRouter(prefix="/data-quality", tags=["data-quality"])
LIMIT = 300


def _name(p) -> str:
    return f"{p.first_name or ''} {p.last_name or ''}".strip()


def _duplicates(people, distinct: set = frozenset()) -> list:
    from ..code_master import name_match, _name_tokens, _clean
    buckets = defaultdict(set)
    for p in people:
        for t in _name_tokens(_clean(_name(p))):
            if len(t) >= 3:
                buckets[t].add(p.id)
    by_id = {p.id: p for p in people}
    seen, out = set(), []
    for ids in buckets.values():
        if len(ids) > 60:  # کلمه‌های خیلی رایج (محمد، علی…) جفت مستقل نمی‌سازند؛ کلمه‌ی دیگرِ نام کار را می‌کند
            continue
        ids = sorted(ids)
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                if (a, b) in seen:
                    continue
                seen.add((a, b))
                pa, pb = by_id[a], by_id[b]
                if services.pair_key(pa.national_id, pb.national_id) in distinct:  # D-202: تأیید شده دو نفرند
                    continue
                if name_match(_name(pa), _name(pb)):
                    real = [x for x in (pa, pb) if not services.is_temp_national_id(x.national_id)]
                    out.append({"a": {"person_id": pa.id, "name": _name(pa), "national_id": pa.national_id},
                                "b": {"person_id": pb.id, "name": _name(pb), "national_id": pb.national_id},
                                "likely": len(real) <= 1,  # دو کد ملی واقعی متفاوت ← احتمالاً دو نفرند
                                "case_id": next((c.id for c in (pa.cases or pb.cases or [])), None)})
    out.sort(key=lambda d: (not d["likely"], d["a"]["name"]))
    return out


@router.get("")
def data_quality(db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    see_all = auth.can(me, "view_all") or auth.can(me, "edit_all_cases")
    cases = db.query(models.Case).options(selectinload(models.Case.person), selectinload(models.Case.service_periods),
                                          selectinload(models.Case.advisor)).all()
    if not see_all:
        cases = [c for c in cases if auth.in_scope(me, c)]
    people = {c.person.id: c.person for c in cases if c.person is not None}
    first_case = {}
    for c in sorted(cases, key=lambda c: c.id):
        first_case.setdefault(c.person_id, c)

    def item(c, detail=""):
        p = c.person
        sp = max(c.service_periods, key=lambda s: s.id) if c.service_periods else None
        return {"case_id": c.id, "person_id": c.person_id, "name": _name(p) if p else "", "national_id": p.national_id if p else "",
                "code": c.institute_code or c.agency_code, "level": code_engine.LEVELS.get(c.level, c.level), "status": c.status,
                "entry": f"{sp.entry_term} {sp.entry_year}" if sp else "", "year": sp.entry_year if sp else None, "detail": detail}

    live = [c for c in cases if c.status != "CANCELLED"]
    sec = {}
    sec["temp_nid"] = [item(first_case[p.id]) for p in people.values() if services.is_temp_national_id(p.national_id)]
    sec["invalid_nid"] = [item(first_case[p.id], "رقم کنترل کد ملی جور نیست") for p in people.values()
                          if not services.is_temp_national_id(p.national_id) and not services.valid_national_id(p.national_id)
                          and not p.foreign_nationality]
    no_code = [c for c in live if not (c.institute_code or c.agency_code)]
    sec["no_contract"] = sorted([item(c, "نوع قرارداد را از روی قرارداد کاغذی تعیین و کد صادر کنید") for c in no_code],
                                key=lambda x: (x["year"] or 0, x["name"]))
    mism = []
    for c in live:
        code = c.institute_code or c.agency_code
        if not code:
            continue
        try:
            lv = code_engine.parse(code).level
        except code_engine.CodeError:
            mism.append(item(c, "کد ساختار درستی ندارد"))
            continue
        if lv != c.level:
            mism.append(item(c, f"مقطع داخل کد «{code_engine.LEVELS.get(lv, lv)}» است ولی پرونده «{code_engine.LEVELS.get(c.level, c.level)}»"))
    sec["code_level"] = mism
    sec["no_advisor"] = [item(c) for c in live if c.advisor is None or not c.advisor.active or (c.advisor.full_name or "").startswith("ثبت از اکسل")]
    from ..engines import edu_engine as ee  # D-204: مدرک قبلیِ لازم برای مرحله‌ی فعلی ناقص است
    edu_gaps = []
    for c in live:
        if c.status not in ("ACTIVE", "SANJESH") or c.person is None:
            continue
        edu = c.person.education_info or {}
        gaps = ee.missing(edu, ee.required_degrees(ee.stage_level(c), edu))
        if gaps:
            edu_gaps.append(item(c, "؛ ".join(f"{ee.DEGREES[d][0]}: {'، '.join(g)}" for d, g in gaps.items())))
    sec["edu_missing"] = sorted(edu_gaps, key=lambda x: (x["year"] or 0, x["name"]))
    sec["no_phone"] = [item(first_case[p.id]) for p in people.values() if not (p.phone_mobile or "").strip()]
    sec["duplicates"] = _duplicates(list(people.values()), services.distinct_pairs(db)) if len(people) < 6000 else []
    total_codes = sum(1 for c in live if c.institute_code or c.agency_code)
    verified = {
        "code": [sum(1 for c in live if c.code_verified_by), total_codes],
        "contract": [sum(1 for c in live if c.contract_verified_by), len(live)],
        "nid": [sum(1 for p in people.values() if p.nid_verified_by), len(people)],
    }
    counts = {k: len(v) for k, v in sec.items()}
    return {"counts": counts, "total": sum(counts.values()), "verified": verified,
            "sections": {k: v[:LIMIT] for k, v in sec.items()}}


@router.get("/similar")
def similar_people(name: str = "", national_id: str = "", db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """D-165: پیش از ساخت شخص یا پرونده‌ی تازه: هم‌نام‌ها و هم‌کدملی‌ها، و درستی رقم کنترل کد ملی."""
    from ..code_master import name_match
    nid = "".join(ch for ch in national_id if ch.isdigit())
    out = []
    if len(name.strip()) >= 3:
        for p in db.query(models.Person).all():
            if (nid and p.national_id == nid) or name_match(name, _name(p), strict=False):
                out.append({"person_id": p.id, "name": _name(p), "national_id": p.national_id,
                            "cases": [{"case_id": c.id, "code": c.institute_code or c.agency_code, "level": code_engine.LEVELS.get(c.level, c.level),
                                       "status": c.status} for c in p.cases]})
    elif nid:
        p = db.query(models.Person).filter_by(national_id=nid).first()
        if p:
            out.append({"person_id": p.id, "name": _name(p), "national_id": p.national_id, "cases": []})
    return {"matches": out[:20], "nid_valid": services.valid_national_id(nid) if nid else None}

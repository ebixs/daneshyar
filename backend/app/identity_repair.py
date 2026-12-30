"""
D-167: «یک نفر، یک ثبت، یک پرونده» — تعمیر ثبت‌های دوگانه‌ای که ورود اکسل ساخته بود.

مشکل (نگار نمونه‌پور): پرونده‌ی واقعی (کد ملی واقعی، مدارک بارگذاری‌شده) بی‌کد مانده بود و همگام‌سازی برای
همان آدم یک «شخص» دیگر با کد ملی موقت TMP+کد موسسه ساخته و کد را به آن داده بود. چون پرونده‌ی موقت تازه بود، هر بار
همگام‌سازی کد را «از قبل ثبت‌شده» می‌دید و پرونده‌ی واقعی هیچ‌وقت کد نمی‌گرفت.

تعمیر (خودکار، بی‌خطر، تکرارپذیر): شخص با کد ملی موقت ← اگر دقیقاً یک شخص با کد ملی واقعی و «همان نام» (همه‌ی کلمه‌ها،
بی‌توجه به ترتیب و ی/ي و نیم‌فاصله) هست، و او در همان گروه مقطع پرونده‌ی بی‌کد دارد یا اصلاً پرونده ندارد، دو ثبت یکی
می‌شوند و پرونده‌ی خالیِ موقت (بی مدرک، بی قرارداد، بی اقساط) کدش را به پرونده‌ی واقعی می‌دهد و حذف می‌شود.
هر جا شک هست (چند هم‌نام، پرونده‌ی موقت مدرک یا قرارداد دارد، نفر واقعی کد دیگری در همان گروه دارد) دست نمی‌خورد
و در صفحه‌ی «اصلاح داده» می‌ماند.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from sqlalchemy.orm import Session

from . import models, services

UNI = {"02", "03", "05", "06"}


def group(level: str | None) -> set:
    return UNI if level in UNI else {level}


def name_key(first: str | None, last: str | None) -> tuple:
    t = f"{first or ''} {last or ''}".replace("ي", "ی").replace("ك", "ک").replace("ئ", "ی").replace("آ", "ا").replace("ة", "ه")
    t = re.sub(r"[‌‏ـ\-_.]", " ", t)
    words = [w for w in t.split() if w]
    # «نمونه زاده» = «نمونه‌زاده»: بی‌فاصله، به ترتیب نام و فامیل؛ دست‌کم دو کلمه یا ۸ حرف (نام تنها کافی نیست)
    joined = "".join(words)
    return (joined,) if len(words) >= 2 and len(joined) >= 6 else ()


def code_of(c) -> str | None:
    return c.institute_code or c.agency_code


def case_is_empty(db: Session, c) -> bool:
    """پرونده‌ای که فقط ورود اکسل ساخته: هیچ فایلی بارگذاری نشده، قرارداد/اقساط/فارغ‌التحصیلی/کنسلی ندارد."""
    if db.query(models.Document).filter(models.Document.case_id == c.id, models.Document.file_path.isnot(None)).first():
        return False
    for m in (models.Contract, models.Graduation, models.Cancellation):
        if db.query(m).filter_by(case_id=c.id).first():
            return False
    if c.folder_path:
        p = Path(c.folder_path)
        if p.is_dir() and any(f.is_file() for f in p.rglob("*")):
            return False
    return True


def _give_code(db: Session, src, dst, user_id=None) -> None:
    """کد پرونده‌ی خالی src به پرونده‌ی واقعی dst می‌رسد؛ ردیف‌های سنجش و کنسلی/راکد هم؛ src حذف می‌شود."""
    from .engines import code_engine, folder_engine
    from .config import FILES_ROOT
    code = code_of(src)
    ic, ac, aid = src.institute_code, src.agency_code, src.agency_id
    src.institute_code = src.agency_code = None  # کد یکتاست؛ اول از پرونده‌ی خالی آزاد شود
    db.flush()
    dst.institute_code, dst.agency_code, dst.agency_id = ic, ac, aid
    dst.previous_codes = list(dict.fromkeys([*(dst.previous_codes or []), *(src.previous_codes or [])])) or None
    if src.code_verified_by and not dst.code_verified_by:
        dst.code_verified_by = src.code_verified_by
    if code and len(code) == 11 and not dst.contract_verified_by:  # کد حسابداری مقطع قرارداد را می‌گوید (D-160)
        try:
            lv = code_engine.parse(code).level
        except code_engine.CodeError:
            lv = None
        if lv and lv != dst.level and lv in group(dst.level):
            dst.level = lv
    if dst.status != "SANJESH":  # پرونده‌ی در سنجش دوره‌ی ساختگیِ حسابداری نمی‌گیرد
        had = list(dst.service_periods)
        seen = {(sp.level, sp.entry_year, sp.entry_term) for sp in had}
        for sp in list(src.service_periods):
            # D-172: پرونده‌ی مقصد دوره دارد ← سابقه‌ی بسته‌شده (فارغ‌التحصیل/انصراف) هم می‌ماند؛ دوره‌ی تکراری یا بازِ دوم نه
            if not had or ((sp.level, sp.entry_year, sp.entry_term) not in seen and sp.status != "خدمات"):
                sp.case = dst  # از مجموعه‌ی src بیرون می‌رود و با حذف src پاک نمی‌شود
    for e in db.query(models.SanjeshEntry).filter_by(case_id=src.id):
        e.case_id, e.person_id = dst.id, dst.person_id
    for w in db.query(models.Withdrawal).filter_by(case_id=src.id):
        w.case_id = dst.id
    old_folder = Path(src.folder_path) if src.folder_path else None
    db.flush()
    db.delete(src)
    db.flush()
    if old_folder and old_folder.is_dir() and not any(f.is_file() for f in old_folder.rglob("*")):
        shutil.rmtree(old_folder, ignore_errors=True)
    # پوشه‌ی پرونده‌ی واقعی به نام کد (اگر مقصد آزاد است)
    if dst.person is not None and code:
        kw = {}
        if dst.agency_id is not None and dst.agency:
            kw = dict(agency_name=dst.agency.name, agency_code=dst.agency.code)
        dest = folder_engine.case_folder_path(FILES_ROOT, first_name=dst.person.first_name, last_name=dst.person.last_name,
                                              code=code, level=dst.level, **kw)
        src_dir = Path(dst.folder_path) if dst.folder_path else None
        if src_dir is not None and src_dir != dest and not dest.exists() and code not in src_dir.name:
            try:
                services._move_case_folder(db, dst, src_dir, dest, f"کد {code} از ثبت تکراری رسید (D-167)")
            except OSError:
                pass
    if code:
        services.log_action(db, user_id=user_id, entity_type="cases", entity_id=dst.id, action="CODE_CORRECTED",
                            detail={"from": None, "to": code, "reason": "ثبت تکراریِ همین نفر با کد ملی موقت یکی شد؛ کد به پرونده‌ی اصلی رسید (D-167)"})


def combine_cases(db: Session, person_id: int, user_id=None) -> int:
    """دو پرونده‌ی یک نفر در یک گروه مقطع: یکی خالیِ کددار (از اکسل) و یکی بی‌کدِ واقعی ← یکی می‌شوند."""
    n = 0
    while True:
        cases = db.query(models.Case).filter_by(person_id=person_id).all()
        pair = None
        for a in cases:
            if not case_is_empty(db, a):
                continue
            if code_of(a):
                mates = [b for b in cases if b.id != a.id and not code_of(b) and b.status != "CANCELLED" and b.level in group(a.level)]
            else:  # دو پرونده‌ی بی‌کدِ هم‌مقطع و هم‌وضعیت = همان پرونده دو بار؛ خالی‌تر (یا تازه‌تر) کنار می‌رود
                mates = [b for b in cases if b.id != a.id and not code_of(b) and b.level == a.level and b.status == a.status
                         and (not case_is_empty(db, b) or b.id < a.id)]
            if len(mates) == 1:
                pair = (a, mates[0])
                break
        if not pair:
            return n
        _give_code(db, pair[0], pair[1], user_id)
        n += 1


def merge_people(db: Session, keep: str, drop: str, user_id=None) -> dict:
    """D-153: دو ثبت یک نفر یکی می‌شوند (جاهای خالی پر، پرونده‌ها و ردیف‌های سنجش به یک نفر). D-167: بعد، پرونده‌ی
    خالیِ کددار و پرونده‌ی بی‌کدِ واقعیِ همان گروه مقطع هم یکی می‌شوند. commit با صدازننده است."""
    from .routers.people import _ENTRY_SKIP, _PERSON_SKIP, _fill
    P, E = models.Person, models.SanjeshEntry
    pk, pd = db.query(P).filter_by(national_id=keep).first(), db.query(P).filter_by(national_id=drop).first()
    entries = db.query(E).filter(E.national_id.in_((keep, drop))).all()
    filled_person: list[str] = []
    moved_cases = 0
    if pk is None and pd is not None:
        pd.national_id, pk, pd = keep, pd, None
    elif pk is not None and pd is not None:
        filled_person = _fill(pk, pd, _PERSON_SKIP)
        for c in db.query(models.Case).filter_by(person_id=pd.id):
            c.person_id = pk.id
            moved_cases += 1
        for w in db.query(models.Withdrawal).filter_by(person_id=pd.id):
            w.person_id = pk.id
    pid = pk.id if pk is not None else None
    by_period: dict = {}
    merged_entries = 0
    for e in sorted(entries, key=lambda x: (x.withdrawn_id is not None, x.id)):
        e.national_id = keep
        if pid:
            e.person_id = pid
        first = by_period.get(e.period_id)
        if first is None:
            by_period[e.period_id] = e
            continue
        _fill(first, e, _ENTRY_SKIP)
        if first.case_id is None and e.case_id:
            first.case_id = e.case_id
        for w in db.query(models.Withdrawal).filter_by(entry_id=e.id):
            w.entry_id = first.id
        db.delete(e)
        merged_entries += 1
    if pd is not None:
        db.flush()
        db.delete(pd)
    db.flush()
    combined = combine_cases(db, pid, user_id) if pid else 0
    services.log_action(db, user_id=user_id, entity_type="people", entity_id=pid or 0, action="PEOPLE_MERGED",
                        detail={"kept": keep, "dropped": drop, "filled": filled_person, "cases": moved_cases,
                                "merged_entries": merged_entries, "combined_cases": combined})
    return {"national_id": keep, "dropped": drop, "person_id": pid, "filled": filled_person,
            "moved_cases": moved_cases, "merged_entries": merged_entries, "combined_cases": combined}


def repair_temp_duplicates(db: Session, commit: bool = True) -> list[dict]:
    """شخص با کد ملی موقت که همان نفرِ دارای کد ملی واقعی است ← یکی (با قاعده‌های سخت‌گیرانه‌ی بالای فایل)."""
    people = db.query(models.Person).all()
    real_by_name: dict = {}
    temp_by_name: dict = {}
    for p in people:
        k = name_key(p.first_name, p.last_name)
        if not k:
            continue
        (temp_by_name if services.is_temp_national_id(p.national_id) else real_by_name).setdefault(k, []).append(p)
    done = []
    for k, temps in temp_by_name.items():
        reals = real_by_name.get(k) or []
        if len(temps) != 1 or len(reals) != 1:
            continue  # چند هم‌نام: انسان تصمیم می‌گیرد («اصلاح داده»)
        t, r = temps[0], reals[0]
        pt, pr = (t.phone_mobile or "")[-10:], (r.phone_mobile or "")[-10:]
        if pt and pr and pt != pr:
            continue  # هم‌نام ولی شماره‌ی همراه فرق دارد: شاید دو نفرند
        t_cases = db.query(models.Case).filter_by(person_id=t.id).all()
        r_cases = db.query(models.Case).filter_by(person_id=r.id).all()
        if any(not case_is_empty(db, c) for c in t_cases):
            continue  # روی ثبت موقت کار شده (مدرک/قرارداد)؛ خودکار یکی نمی‌شود
        ok = True
        for c in t_cases:
            g = group(c.level)
            same = [x for x in r_cases if x.level in g]
            if any(code_of(x) and code_of(x) != code_of(c) for x in same):
                ok = False  # نفر واقعی در همین گروه کد دیگری دارد: شاید آدم دیگری است
        if not ok:
            continue
        res = merge_people(db, r.national_id, t.national_id)
        done.append({"name": f"{r.first_name} {r.last_name}", "national_id": r.national_id, "temp": t.national_id,
                     "codes": [code_of(c) for c in t_cases if code_of(c)], "combined_cases": res["combined_cases"]})
    if done and commit:
        db.commit()
    return done

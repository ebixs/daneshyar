"""
D-158: فایل کدهای حسابداری «مبنا»ست. کد هر پرونده با فایل حسابداری مقایسه و اصلاح می‌شود:
  - کد پرونده در حسابداری مال همین نفر است ← درست است.
  - همین نفر (همان مقطع) در حسابداری کد دیگری دارد ← کد پرونده به کد حسابداری عوض می‌شود.
  - کد پرونده در حسابداری مال شخص دیگری است و این نفر در حسابداری نیست ← کد برداشته می‌شود (پرونده بی‌کد).
  - پرونده‌ی بی‌کد که در حسابداری کد دارد ← کد می‌گیرد.
  - کد حسابداری که هیچ پرونده‌ای ندارد ← بعد از اصلاح، ورود فایل (D-157) پرونده‌ی جاافتاده می‌سازد.
کدهای نامعتبر یا تکراریِ خود فایل حسابداری مبنا نیستند و فقط گزارش می‌شوند. اول پیش‌نمایش، بعد اعمال (با پشتیبان).
"""
from __future__ import annotations

import re
from collections import defaultdict

import openpyxl
from sqlalchemy.orm import Session

from . import models, services
from .engines import code_engine
from .importer import _name_tokens, _s, norm, same_person_name

LEVEL_PREFIX = ("دیپلم", "کاردانی", "کارشناسی", "ارشد", "مهارت")


def _clean(name: str) -> str:
    t = re.sub(r"[\u200b-\u200f\u202a-\u202e\ufeff]", "", name or "")  # نویسه‌های نامرئی (مثل ZWJ در «‍صادق»)
    return re.sub(r"\s+", " ", re.sub(r"\([^)]*\)", " ", t)).strip(" -")


def name_match(a: str, b: str, strict: bool = False, loose: bool = False) -> bool:
    """یک نفرند؟
    سخت (strict): نام یکسان با جابه‌جایی کلمه‌ها و فاصله («فرضی کامران» = «کامران فرضی»)، نیم‌فاصله و نویسه‌ی نامرئی،
    «وو/و»، یا نام کوتاه‌تر (≥۲ کلمه) داخل نام بلندتر.
    نرم: به‌علاوه‌ی غلط املایی — دو کلمه‌ی یکسان و بقیه ≥۷۵٪ شبیه، یا کل نام ≥۹۰٪ شبیه («انسیه/انیسه»، «عل/علی»).
    شل (loose؛ فقط برای «این کد مال همین نفر است؟» پیش از برداشتن کد): جابه‌جایی + غلط («کاظمی رضا/رضا کاظمیان»)."""
    import difflib
    from itertools import permutations
    ta = [re.sub("وو", "و", t) for t in _name_tokens(_clean(a))]
    tb = [re.sub("وو", "و", t) for t in _name_tokens(_clean(b))]
    if not ta or not tb:
        return False
    ja, jb = "".join(ta), "".join(tb)
    if ja == jb:
        return True
    if len(ta) <= 6 and len(tb) <= 6 and {"".join(x) for x in permutations(ta)} & {"".join(x) for x in permutations(tb)}:
        return True
    short, long_ = sorted((ja, jb), key=len)
    if min(len(ta), len(tb)) >= 2 and len(short) >= 6 and short in long_:
        return True
    if min(len(ta), len(tb)) >= 2 and (set(ta) <= set(tb) or set(tb) <= set(ta)):
        return True
    if strict:
        return False
    same = [t for t in ta if t in tb]
    if len(same) >= 2:
        ra, rb = "".join(t for t in ta if t not in same), "".join(t for t in tb if t not in same)
        if ra and rb and difflib.SequenceMatcher(None, ra, rb).ratio() >= (0.6 if loose else 0.75):
            return True
    if loose and difflib.SequenceMatcher(None, "".join(sorted(ta)), "".join(sorted(tb))).ratio() >= 0.9:
        return True
    return difflib.SequenceMatcher(None, ja, jb).ratio() >= 0.9


def find_named(name: str, candidates, key) -> list:
    """اول تطبیق سخت؛ اگر هیچ نبود، تطبیق نرم."""
    hard = [x for x in candidates if name_match(name, key(x), strict=True)]
    if hard:
        return hard
    soft = [x for x in candidates if name_match(name, key(x))]
    if soft:
        return soft
    loose = [x for x in candidates if name_match(name, key(x), loose=True)]
    return loose if len(loose) == 1 else []  # «ایمان آزمونی» = «ایمان آزمونی فر» فقط وقتی تنها گزینه است


def _valid(code: str) -> bool:
    try:
        return len(code) == 11 and code_engine.parse(code) is not None
    except code_engine.CodeError:
        return False


def zero_fix(code: str, sheet: str = "") -> str | None:
    """D-160: حسابداری گاهی یک «۰» کم یا زیاد گذاشته (1404013001 ← 14040103001). همه‌ی حالت‌های «یک صفر اضافه/کم»
    که کد معتبر می‌سازند؛ اگر نام شیت سال است، سال کد هم باید همان باشد. فقط وقتی دقیقاً یک حالت درست است."""
    cands = set()
    if len(code) == 10:
        cands = {code[:k] + "0" + code[k:] for k in range(len(code) + 1)}
    elif len(code) == 12:
        # D-198: کد ۱۲ رقمی خودکار اصلاح نمی‌شود — 140501030254 به‌اشتباه 14050103254 شد (درستش 025 بود)؛
        # معلوم نیست کدام رقم اضافه است، پس برای بررسی دستی در «مشکلات» می‌ماند.
        return None
    elif len(code) == 11:  # یک صفر جابه‌جا: یکی کم و یکی جای دیگر اضافه
        for k in range(11):
            if code[k] == "0":
                rest = code[:k] + code[k + 1:]
                cands |= {rest[:j] + "0" + rest[j:] for j in range(11)}
        cands.discard(code)
    year = re.sub(r"\D", "", sheet or "")
    ok = sorted(c for c in cands if _valid(c) and (len(year) != 4 or c.startswith(year)))
    return ok[0] if len(ok) == 1 else None


def read_accounting(paths) -> tuple[dict, list]:
    """کدهای معتبر و یکتا ← {کد: {name, sheet, row}}؛ بقیه ← problems."""
    rows, problems = [], []
    for path in paths:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        for ws in wb.worksheets:
            hr = None
            for i, row in enumerate(ws.iter_rows(min_row=1, max_row=8, values_only=True), start=1):
                if any(norm(_s(v)) == norm("نام حساب تفصیلی") for v in row if v is not None):
                    hr = i
                    break
            if hr is None:
                continue
            for i, row in enumerate(ws.iter_rows(min_row=hr + 1, values_only=True), start=hr + 1):
                cells = [_s(v) for v in row if v is not None and _s(v)]
                txt = next((c for c in cells if re.search(r"[آ-ی]", c) and len(c.split()) >= 2 and not c.startswith(LEVEL_PREFIX)), None)
                if not txt:
                    continue
                d = str(txt).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
                m = re.search(r"\d{8,12}", d)
                name = _clean(d[:m.start()] if m else d)
                if not m:
                    problems.append({"sheet": ws.title, "row": i, "name": name, "code": "", "problem": "در حسابداری کد ندارد"})
                    continue
                code = m.group(0)
                try:
                    ok = len(code) == 11 and code_engine.parse(code) is not None
                except code_engine.CodeError:
                    ok = False
                if not ok:
                    fixed = zero_fix(code, ws.title)
                    if fixed:
                        problems.append({"sheet": ws.title, "row": i, "name": name, "code": code, "fixed": fixed,
                                         "problem": f"صفرِ جاافتاده/اضافه — خودکار {fixed} در نظر گرفته شد"})
                        rows.append({"code": fixed, "name": name, "sheet": ws.title, "row": i, "typo_of": code})
                        continue
                    problems.append({"sheet": ws.title, "row": i, "name": name, "code": code, "problem": "کد حسابداری نامعتبر است (۱۱ رقم نیست/ساختار غلط)؛ مبنا قرار نگرفت"})
                    continue
                rows.append({"code": code, "name": name, "sheet": ws.title, "row": i})
    by_code = defaultdict(list)
    for r in rows:
        by_code[r["code"]].append(r)
    acc = {}
    for code, rs in by_code.items():
        names = {_clean(r["name"]) for r in rs}
        if len(rs) > 1 and not all(name_match(rs[0]["name"], r["name"]) for r in rs[1:]):
            for r in rs:
                problems.append({**r, "problem": "این کد در خود فایل حسابداری برای چند نفر آمده؛ مبنا قرار نگرفت",
                                 "other": "، ".join(sorted(names - {_clean(r['name'])}))})
            continue
        acc[code] = rs[0]
    return acc, problems


def _pname(p) -> str:
    return f"{p.first_name or ''} {p.last_name or ''}".strip()


def plan(db: Session, acc: dict) -> dict:
    cases = db.query(models.Case).all()
    acc_by_level = defaultdict(list)
    for code, r in acc.items():
        acc_by_level[code[6:8]].append(code)
    changes, notes = [], []
    final: dict[int, str | None] = {}  # case_id → کد نهایی (فقط موسسه، ۱۱ رقم)
    for c in cases:
        if c.agency_code or c.person is None:
            continue
        name = _pname(c.person)
        cur = c.institute_code
        if c.code_verified_by:  # D-165: کد تأییدشده خودکار عوض نمی‌شود
            final[c.id] = cur
            continue
        if cur and cur in acc and name_match(name, acc[cur]["name"], loose=True):
            final[c.id] = cur
            lv = cur[6:8]
            if lv != c.level and not c.contract_verified_by:  # D-160: کد درست است ولی مقطع پرونده با مقطع قراردادِ داخل کد نمی‌خواند
                changes.append({"case_id": c.id, "name": name, "level": c.level, "old": cur, "new": cur, "new_level": lv,
                                "action": f"مقطع قرارداد ← {code_engine.LEVELS.get(lv, lv)}",
                                "reason": f"کد {cur} درست است؛ مقطع پرونده «{code_engine.LEVELS.get(c.level, c.level)}» بود"})
            continue
        mine = find_named(name, acc_by_level.get(c.level, []), lambda k: acc[k]["name"])
        if not mine and not c.contract_verified_by:
            # D-160: مقطع پرونده ممکن است فقط «جایی که آن لحظه بوده» باشد (کاردانیِ قرارداد ۰۵)؛ کد حسابداری مقطع قرارداد را می‌گوید
            taken = set(acc_owner_names(cases))
            uni = {"02", "03", "05", "06"}  # فقط بین مقطع‌های کاردانی/کارشناسی؛ ارشد، دیپلم و مهارت قرارداد جدا هستند
            pool = [k for k in acc if k[6:8] in uni and k[6:8] != c.level] if c.level in uni else []
            mine = [k for k in find_named(name, pool, lambda k: acc[k]["name"])
                    if k not in taken and not _has_level(c.person, k[6:8], c.id)]
        if len(mine) == 1:
            final[c.id] = mine[0]
            lv = mine[0][6:8]
            changes.append({"case_id": c.id, "name": name, "level": c.level, "old": cur, "new": mine[0],
                            "new_level": lv if lv != c.level else None,
                            "action": ("اصلاح کد" if cur else "کد گرفت") + (f" + مقطع قرارداد ← {code_engine.LEVELS.get(lv, lv)}" if lv != c.level else ""),
                            "reason": (f"کد {cur} در حسابداری مال «{acc[cur]['name']}» است" if cur in acc else
                                       f"کد {cur} در حسابداری نیست" if cur else "پرونده کد نداشت") + f"؛ کد این نفر در حسابداری {mine[0]} است"})
            continue
        if len(mine) > 1:
            final[c.id] = cur
            notes.append({"case_id": c.id, "name": name, "code": cur, "note": f"در حسابداری چند کد هم‌نام در این مقطع: {'، '.join(mine)}؛ دست نخورد"})
            continue
        if cur and cur in acc:  # کد مال شخص دیگری است و این نفر در حسابداری نیست
            final[c.id] = None
            changes.append({"case_id": c.id, "name": name, "level": c.level, "old": cur, "new": None, "action": "کد برداشته شد",
                            "reason": f"کد {cur} در حسابداری مال «{acc[cur]['name']}» است و «{name}» در حسابداری کد ندارد"})
            continue
        final[c.id] = cur
        if cur:
            notes.append({"case_id": c.id, "name": name, "code": cur, "note": "این کد در حسابداری نیست و این نفر هم در حسابداری پیدا نشد؛ دست نخورد"})
    # D-167: کدی برداشته نمی‌شود مگر صاحبِ حسابداری‌اش در سامانه پیدا شده باشد و همان کد را بگیرد؛ وگرنه (نام در سامانه
    # کمی فرق دارد، یا صاحبش هنوز ثبت نشده) کد سر جایش می‌ماند و فقط گزارش می‌شود — پرونده‌ی با مدارک بی‌کد نمی‌شود
    claimed = {code for cid, code in final.items() if code}
    keep_ch = []
    for ch in changes:
        if ch["new"] is None and ch["old"] and ch["old"] not in claimed and _same_first(ch["name"], acc[ch["old"]]["name"]):
            final[ch["case_id"]] = ch["old"]
            notes.append({"case_id": ch["case_id"], "name": ch["name"], "code": ch["old"],
                          "note": f"در حسابداری این کد به نام «{acc[ch['old']]['name']}» است ولی چنین کسی جدا در سامانه نیست؛ "
                                  "احتمالاً همین نفر با نام کمی متفاوت است — کد دست نخورد، نام را بررسی کنید"})
        else:
            keep_ch.append(ch)
    changes = keep_ch
    # برخورد: یک کد نهایی برای دو پرونده ← هیچ‌کدام عوض نمی‌شوند
    owners = defaultdict(list)
    for cid, code in final.items():
        if code:
            owners[code].append(cid)
    clash = {code: ids for code, ids in owners.items() if len(ids) > 1}
    if clash:
        names = {c.id: _pname(c.person) for c in cases if c.person is not None}

        def exact(a, b):
            ta, tb = sorted(_name_tokens(_clean(a))), sorted(_name_tokens(_clean(b)))
            return ta == tb

        bad = set()
        for code, ids in clash.items():
            winners = [cid for cid in ids if exact(names.get(cid, ""), acc[code]["name"])]
            # «بهنام تستی گر» و «بهنام تستی»: کد مال کسی است که نامش دقیقاً همان نام حسابداری است
            bad |= set(ids) - set(winners if len(winners) == 1 else [])
        keep = []
        for ch in changes:
            if ch["case_id"] in bad:
                notes.append({"case_id": ch["case_id"], "name": ch["name"], "code": ch["old"],
                              "note": f"کد {ch['new']} برای چند پرونده (احتمالاً دو پرونده‌ی یک نفر) پیدا شد؛ دست نخورد — ادغام/بررسی کنید"})
            else:
                keep.append(ch)
        changes = keep
    return {"changes": changes, "notes": notes}


def _same_first(a: str, b: str) -> bool:
    """نام کوچک یکی است («لیلا …» و «لیلا …»): کد را از پرونده برنداریم، شاید فقط فامیل فرق دارد. «علی …»/«حسن …» نه."""
    ta, tb = _name_tokens(_clean(a)), _name_tokens(_clean(b))
    return bool(ta and tb) and (ta[0] == tb[0] or ta[0] in tb[:2] or tb[0] in ta[:2])


def acc_owner_names(cases):
    """کدهایی که هم‌اکنون روی پرونده‌ای نشسته‌اند (برای جستجوی بین‌مقطعی دوباره داده نشوند)."""
    return [c.institute_code for c in cases if c.institute_code]


def _has_level(person, level: str, except_id: int) -> bool:
    return any(k.level == level and k.id != except_id for k in (person.cases or []))


def apply_plan(db: Session, changes: list, user_id: int | None) -> int:
    by_id = {ch["case_id"]: ch for ch in changes}
    cases = {c.id: c for c in db.query(models.Case).filter(models.Case.id.in_(list(by_id)))}
    for cid, c in cases.items():  # مرحله‌ی ۱: کد قبلی آزاد شود (جابه‌جایی دوطرفه)
        c.institute_code = None
    db.flush()
    n = 0
    for cid, c in cases.items():
        ch = by_id[cid]
        c.institute_code = ch["new"]
        old = ch["old"]
        if old and old != ch["new"]:
            c.previous_codes = [*(c.previous_codes or []), old] if old not in (c.previous_codes or []) else c.previous_codes
        if ch.get("new_level"):  # D-160: مقطع قرارداد از روی کد حسابداری
            c.level = ch["new_level"]
            if c.level != "05":
                c.same_time_peyvaste = None
        p = c.person
        if p is not None and old and p.national_id == services.temp_national_id(old) and ch["new"]:
            tmp = services.temp_national_id(ch["new"])
            if not db.query(models.Person).filter_by(national_id=tmp).first():
                p.national_id = tmp
        db.flush()
        services.log_action(db, user_id=user_id, entity_type="cases", entity_id=c.id, action="CODE_CORRECTED",
                            detail={"from": old, "to": ch["new"], "level": ch.get("new_level"),
                                    "reason": "مبنا: فایل کدهای حسابداری — " + ch["reason"]})
        if old and ch["new"] and old != ch["new"]:
            try:
                services.move_folder_after_code_fix(db, c, old)
            except Exception:  # پوشه مهم است ولی نباید اصلاح کد را بشکند
                pass
        n += 1
    db.commit()
    return n

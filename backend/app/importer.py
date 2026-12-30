"""
ورود داده‌ی واقعی موسسه از اکسل‌های فعلی (D-02: اکسل فقط Legacy/Import؛ D-73: اشکالات
قدیمی دست نمی‌خورد، فقط گزارش می‌شود).

دو فایل پشتیبانی می‌شود (هر شیت بر اساس سرستون‌هایش شناخته می‌شود، نه اسمش):
  ۱) «خدمات مشتری»:
       - شیت دانشجویان (سرستون: کد ملی، مقطع، وضعیت، کارشناس، ...) → شخص + پرونده + دوره‌ی خدمت
       - شیت‌های «لیست سنجش …» (شماره پرونده سنجش/شماره پیگیری) → دوره و ردیف‌های سنجش
       - شیت‌های ارشد (رشته، شماره پرونده، نتیجه) → دوره‌ی سنجش ارشد
  ۲) «بایگانی و اختصاص کد»: کد داوطلب + وضعیت مدارک → روی پرونده‌ی همان نفر (تطبیق با نام)

همیشه اول «پیش‌نمایش» (dry run): هیچ چیز ذخیره نمی‌شود و گزارش کامل برمی‌گردد.
با apply=True همان کار واقعاً انجام می‌شود. دوباره اجرا کردن تکراری نمی‌سازد
(شخص با کد ملی، پرونده با شخص+مقطع، ردیف سنجش با دوره+کد ملی).

اجرای دستی روی سیستم موسسه (داده هیچ‌وقت به گیت‌هاب نمی‌رود):
    python -m app.importer "D:/اکسل/خدمات مشتری.xlsx" "D:/اکسل/بایگانی.xlsx"          # پیش‌نمایش
    python -m app.importer --apply "D:/اکسل/خدمات مشتری.xlsx" "D:/اکسل/بایگانی.xlsx"  # ورود واقعی
"""
from __future__ import annotations

import re
import secrets
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Iterable, Optional

import openpyxl
from sqlalchemy.orm import Session

from . import models, services
from .engines import code_engine
from .engines.news_engine import norm, to_en_digits
from .security import hash_password

LEVEL_MAP = {
    "دیپلم": "01", "مهارت": "07", "کاردانی": "02", "کارشناسی": "03", "کارشناسی نا پیوسته": "03",
    "کارشناسی ناپیوسته": "03", "کارشناسی ارشد": "04", "ارشد": "04", "کاردانی و کارشناسی": "05",
    "کاردانی،کارشناسی": "05", "کاردانی، کارشناسی": "05", "کارشناسی پیوسته": "06",
}
STATUS_MAP = {"خدمات": ("ACTIVE", "خدمات"), "فارق التحصیل": ("GRADUATED", "فارغ‌التحصیل"),
              "فارغ التحصیل": ("GRADUATED", "فارغ‌التحصیل"), "انصراف": ("CANCELLED", "انصراف")}
TERM_COLS = {"انتخاب واحد ترم اول": "ترم۱", "انتخاب واحد ترم دوم": "ترم۲", "انتخاب واحد ترم سوم": "ترم۳",
             "انتخاب واحد ترم چهارم": "ترم۴", "تابستان اول": "تابستان۱", "تابستان دوم": "تابستان۲"}
# D-118: ارشد — ترم ۱ تا ۳، تابستان، پایان‌نامه (ترم چهارم ارشد همان پایان‌نامه است)
ARSHAD_TERM_COLS = {"انتخاب واحد ترم اول": "ترم۱", "انتخاب واحد ترم دوم": "ترم۲", "انتخاب واحد ترم سوم": "ترم۳",
                    "تابستان": "تابستان", "تابستان اول": "تابستان", "پایان نامه": "پایان‌نامه", "پایان‌نامه": "پایان‌نامه",
                    "انتخاب واحد ترم چهارم": "پایان‌نامه"}
ARCHIVE_DOCS = {"شناسنامه صفحه اول": "شناسنامه", "شناسنامه صفحه توضیحات": "شناسنامه", "کارت ملی": "کارت ملی",
                "پایان خدمت": "پایان خدمت / معافیت", "مدرک تحصیلی": "مدرک تحصیلی"}
PLACEHOLDER_ADVISOR = "ثبت از اکسل (کارشناس نامعلوم)"


def _s(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return norm(to_en_digits(str(v)))


def national_id(v, extra_zeros: bool = False) -> str:
    d = re.sub(r"\D", "", _s(v))
    # D-144 (فقط لیست سنجش): اکسل گاهی صفر اضافه جلوی کد ملی می‌گذارد («00099000016»)؛ صفرهای اضافه‌ی اول برداشته می‌شود
    while extra_zeros and len(d) > 10 and d.startswith("0"):
        d = d[1:]
    return d.zfill(10) if 6 <= len(d) <= 10 else ""


def sanjesh_temp_nid(code: str, tracking: Optional[str], file_no: Optional[str], name: str) -> str:
    """D-144: ردیف سنجشِ بدون کد ملی معتبر با کد ملی موقت وارد می‌شود (نه اینکه کنار گذاشته شود)، تا با نام پیدا شود.
    ثابت است تا ورود دوباره تکراری نسازد: از کد موسسه (مثل D-136)، وگرنه شماره پیگیری/پرونده، وگرنه نام."""
    if code:
        return services.temp_national_id(code)
    for prefix, v in (("S", tracking), ("F", file_no)):
        d = re.sub(r"\D", "", v or "")
        if d:
            return f"TMP{prefix}{d}"
    import hashlib
    return "TMPN" + hashlib.sha1(_key(name).encode("utf-8")).hexdigest()[:10]


def compatible_levels(level: str) -> set:
    """D-164: کاردانی/کارشناسی/۰۵/پیوسته یک گروه‌اند (قرارداد یکی است، مرحله فرق دارد)؛ ارشد، دیپلم و مهارت جدا."""
    uni = {"02", "03", "05", "06"}
    return uni if level in uni else {level}


def _name_tokens(name: str) -> list[str]:
    t = _s(name).replace("ي", "ی").replace("ك", "ک").replace("ئ", "ی").replace("آ", "ا")
    return [w for w in re.sub(r"[\u200cـ]", "", t).split() if w]


def same_person_name(a: str, b: str) -> bool:
    """D-152: دو نام مال یک نفرند؟ (جابه‌جایی نام و فامیل، نیم‌فاصله، غلط املایی، نام کوتاه‌تر = یک نفر)"""
    import difflib
    ta, tb = _name_tokens(a), _name_tokens(b)
    if not ta or not tb or set(ta) <= set(tb) or set(tb) <= set(ta):
        return True
    r1 = difflib.SequenceMatcher(None, "".join(sorted(ta)), "".join(sorted(tb))).ratio()
    r2 = difflib.SequenceMatcher(None, "".join(ta), "".join(tb)).ratio()
    return max(r1, r2) >= 0.6


def phone(v) -> str:
    d = re.sub(r"\D", "", _s(v))
    if len(d) == 10 and d.startswith("9"):
        d = "0" + d
    return d


def jdate(v) -> Optional[str]:
    d = re.sub(r"\D", "", _s(v))
    if len(d) == 8:
        y, m, day = int(d[:4]), int(d[4:6]), int(d[6:])
        if 1300 <= y <= 1499 and 1 <= m <= 12 and 1 <= day <= 31:
            return f"{y:04d}/{m:02d}/{day:02d}"
    return None


def level_of(v) -> Optional[str]:
    t = _s(v)
    return LEVEL_MAP.get(t) or LEVEL_MAP.get(t.replace(" ", ""))


def _key(name: str) -> str:
    """تطبیق نام: بدون فاصله و نیم‌فاصله و عنوان."""
    t = re.sub(r"^(خانم|آقای|آقا|سید|سیده)\s+", "", _s(name))
    return t.replace(" ", "")


@dataclass
class Report:
    sheets: list = field(default_factory=list)
    counts: Counter = field(default_factory=Counter)
    warnings: list = field(default_factory=list)
    unmatched_codes: list = field(default_factory=list)
    advisors: dict = field(default_factory=dict)
    code_diffs: list = field(default_factory=list)  # D-157: اختلاف کد فایل حسابداری با سامانه (کاربر تصمیم می‌گیرد)
    missing: list = field(default_factory=list)  # D-156: ردیف‌های اکسل سنجش که بعد از ورود در لیست سامانه دیده نمی‌شوند

    def warn(self, sheet: str, row: int, msg: str):
        if len(self.warnings) < 400:
            self.warnings.append({"sheet": sheet, "row": row, "message": msg})
        self.counts["هشدار"] += 1

    def as_dict(self) -> dict:
        return {"sheets": self.sheets, "counts": dict(self.counts), "warnings": self.warnings,
                "unmatched_codes": self.unmatched_codes[:300], "advisors": self.advisors,
                "missing": self.missing[:400], "code_diffs": self.code_diffs[:600]}


def _header(ws, must: Iterable[str], scan: int = 6):
    """ردیف سرستون و نقشه‌ی «نام ستون → شماره» (بی‌توجه به ی/ک عربی و فاصله)."""
    must = [norm(m) for m in must]
    for i, row in enumerate(ws.iter_rows(min_row=1, max_row=scan, values_only=True), start=1):
        cols = {_s(v).replace("،", "، ").replace("  ", " "): j for j, v in enumerate(row) if v is not None}
        flat = {k.replace(" ", ""): j for k, j in cols.items()}
        if all(m.replace(" ", "") in flat for m in must):
            return i, {k: j for k, j in flat.items()}
    return None, None


def _get(row, cols, name):
    j = cols.get(norm(name).replace(" ", ""))
    return row[j] if j is not None and j < len(row) else None


def _pick(row, cols, *names, contains: str = "", exclude: tuple = ()):
    """D-114: اولین ستون پرشده از میان نام‌های ممکن؛ وگرنه هر ستونی که نامش «contains» دارد
    (مثل «شماره پیگیری»، «کد پیگیری»، «ش. پیگیری») — سرستون‌ها در اکسل‌های مختلف یکسان نیستند."""
    for n in names:
        v = _get(row, cols, n)
        if _s(v):
            return v
    if contains:
        key = norm(contains).replace(" ", "")
        for h, j in cols.items():
            if key in h and not any(norm(x).replace(" ", "") in h for x in exclude) and j < len(row) and _s(row[j]):
                return row[j]
    return None


def _num_str(v) -> str:
    """شماره پیگیری/پرونده: عدد بزرگ اکسل (حتی 1.40501E+15) بدون «.0» و نماد علمی؛ متن همان‌طور."""
    if isinstance(v, float):
        return str(int(round(v))) if v == v else ""
    return re.sub(r"\s+", "", _s(v))


def result_of(v):
    """D-114: نتیجه‌ی سنجش با املاهای مختلف اکسل ← یکی از models.SANJESH_RESULTS (وگرنه خالی)."""
    t = _s(v).replace("\u200c", "").replace(" ", "")
    if not t:
        return None
    if t.startswith("غیرمجاز") or t in ("غیرمجار", "نامجاز"):
        return "غیرمجاز"
    if t in ("مردود", "ردشد", "ردشده", "قبولنشد", "قبولنشده", "نشد"):
        return "مردود"
    for r in models.SANJESH_RESULTS:
        if t == r.replace(" ", ""):
            return r
    return None


_SYS_RE = re.compile(r"(جامع\s*)?غیر[\s\u200c-]*انتفاعی|(جامع\s*)?علمی[\s\u200c-]*کاربردی|ناپیوسته|پیوسته")


def parse_system(text) -> Optional[str]:
    """D-117: نظام آموزشی با املاهای مختلف (علمی کاربردی، علمی-کاربردی، جامع علمی کاربردی، غیر انتفاعی…)."""
    t = _s(text).replace("\u200c", " ")
    if not t:
        return None
    ga, el = bool(re.search(r"غیر[\s-]*انتفاعی|غیرانتفاعی", t)), bool(re.search(r"علمی[\s-]*کاربردی|علمیکاربردی|^علمی$", t))
    return "هردو" if (ga and el) or "هردو" in t or "هر دو" in t else "غیرانتفاعی" if ga else "علمی‌کاربردی" if el else ("ندارد" if t in ("ندارد", "-") else None)


def split_university(text) -> tuple[Optional[str], str]:
    """«علمی کاربردی - صنایع» ← («علمی‌کاربردی»، «صنایع»)؛ «برج آوران» ← (None، «برج آوران»)."""
    t = _s(text)
    system = parse_system(t)
    rest = " ".join(re.sub(r"[-–،,/()]", " ", _SYS_RE.sub(" ", t.replace("\u200c", " "))).split())
    return system, rest


def _id_number(row, cols) -> Optional[str]:
    """D-118: «شماره شناسنامه» / «ش شناسنامه» / هر ستونی که «شناسنامه» دارد (نه صفحه‌ی شناسنامه)."""
    v = _s(_pick(row, cols, "شماره شناسنامه", "ش شناسنامه", contains="شناسنامه", exclude=("صفحه",)))
    return v or None


def _birth(row, cols) -> tuple[Optional[str], Optional[str]]:
    """D-118: (تاریخ کامل شمسی یا None، سال تولد یا None) از «تاریخ تولد» / «سال تولد»."""
    raw = _pick(row, cols, "تاریخ تولد", "سال تولد", contains="تولد", exclude=("محل",))
    if raw is None or not _s(raw):
        return None, None
    full = jdate(raw)
    return full, services.birth_year_of(full or raw)


def withdraw_space(title: str) -> Optional[str]:
    """D-119: شیت «پرونده های راکد» → dormant؛ «کنسل ها و حذفی ها» / انصرافی → cancel."""
    t = norm(title or "")
    if "راکد" in t:
        return "dormant"
    if any(k in t for k in ("کنسل", "حذفی", "انصراف")):
        return "cancel"
    return None


DORMANT_REASON_WORDS = (("سرباز", "سربازی"), ("نظام وظیفه", "سربازی"), ("بیمار", "بیماری / درمان"), ("درمان", "بیماری / درمان"),
                        ("مالی", "مالی"), ("پول", "مالی"), ("خانواد", "شخصی / خانوادگی"), ("شخصی", "شخصی / خانوادگی"))


def results_of(row, cols):
    """D-117: (نتیجه‌ی دوره‌ی اول، نتیجه‌ی دوره‌ی دوم) از ستون‌های «نتیجه دوره اول/دوم» یا یک ستون «نتیجه»."""
    r1 = result_of(_pick(row, cols, "نتیجه دوره اول", "نتیجه مرحله اول", "نتیجه اول", "نتیجه 1", "نتیجه ۱"))
    r2 = result_of(_pick(row, cols, "نتیجه دوره دوم", "نتیجه مرحله دوم", "نتیجه دوم", "نتیجه نهایی", "نتیجه 2", "نتیجه ۲"))
    one = result_of(_get(row, cols, "نتیجه"))
    if one in models.SANJESH_STAGE2:
        r2 = r2 or one
    elif one:
        r1 = r1 or one
    if r1 in models.SANJESH_STAGE2:  # «قبول/مردود» در ستون دوره‌ی اول
        r1, r2 = None, r2 or r1
    if r2 and r2 not in models.SANJESH_STAGE2:
        r1, r2 = r1 or r2, None
    if r2 == "قبول" and not r1:
        r1 = "مجاز"
    return r1, r2


def _tracking(row, cols):
    return _num_str(_pick(row, cols, "شماره پیگیری سنجش", "شماره پیگیری", "کد پیگیری", "ش. پیگیری", "ش پیگیری", contains="پیگیری")) or None


def _file_no(row, cols):
    return _num_str(_pick(row, cols, "شماره پرونده سنجش", "شماره پرونده", "ش. پرونده", "شماره ئرونده", contains="پرونده",
                          exclude=("کد", "کارشناس"))) or None


class Importer:
    def __init__(self, db: Session, apply: bool, update: bool = False):
        # update=True: اصلاحاتی که در اکسل انجام شده روی رکوردهای موجود هم اعمال می‌شود (D-91)
        self.db, self.apply, self.update, self.r = db, apply, update, Report()
        self.users = {_key(u.full_name): u for u in db.query(models.User).all()}
        self.agencies = {_key(a.name): a for a in db.query(models.Agency).all()}
        self.people = {p.national_id: p for p in db.query(models.Person).all()}
        self.by_name: dict[str, list] = defaultdict(list)
        self.cases_of: dict[int, list] = defaultdict(list)
        self.by_code: dict[str, models.Case] = {}
        for c in db.query(models.Case).all():
            self.cases_of[c.person_id].append(c)
            for code in (c.institute_code, c.agency_code):
                if code:
                    self.by_code[code] = c
        self._new_ids = 0
        self.sanjesh_by_name: dict[str, list] = defaultdict(list)  # نام → ردیف‌های سنجش (برای کدهای بایگانی)
        for e in db.query(models.SanjeshEntry).all():
            self.sanjesh_by_name[_key(e.full_name)].append(e)
        # D-110: نام دانشگاه‌های شناخته‌شده (فهرست قرارداد + دوره‌های خدمت)؛ در لیست سنجش ستون «دانشگاه»
        # بیشتر نظام آموزشی است و فقط گاهی نام دانشگاه هم دارد (مثل «غیر انتفاعی - ایوانکی»)
        self.uni_names: dict[str, str] = {}
        self.uni_system_of: dict[str, str] = {}
        for n, es in db.query(models.University.name, models.University.education_system):
            self.uni_names[services.uni_key(n)] = n
            if es:
                self.uni_system_of[services.uni_key(n)] = es
        for (n,) in db.query(models.ServicePeriod.accepted_university).filter(models.ServicePeriod.accepted_university.isnot(None)):
            self.uni_names.setdefault(services.uni_key(n), n)
        # D-128: دانشگاه‌های طرف قرارداد (اگر فهرست خالی است، هر نامی پذیرفته می‌شود)
        self.contracted = {services.uni_key(u.name): u.name for u in db.query(models.University).filter_by(active=True)
                           if not u.is_schools}  # D-139: «مدارس» دانشگاه نیست
        self.uni_note = None

    def system_and_university(self, text: str):
        """ستون «دانشگاه» لیست سنجش (قدیمی) بیشتر نظام آموزشی است: «غیر انتفاعی - ایوانکی» → («غیرانتفاعی»، «ایوانکی»).
        نام فقط اگر دانشگاه شناخته‌شده باشد (از فهرست قرارداد/دوره‌های خدمت)."""
        edu, rest = split_university(text)
        uni = self.uni_names.get(services.uni_key(rest)) if rest else None
        return edu or "ندارد", uni

    def uni_system(self, name: Optional[str]) -> Optional[str]:
        """D-117: نظام آموزشی از روی دانشگاه طرف قرارداد (تنظیمات ← دانشگاه‌ها)."""
        return self.uni_system_of.get(services.uni_key(name)) if name else None

    def sanjesh_uni(self, row, cols) -> tuple[str, Optional[str], Optional[str]]:
        """D-128: ستون دانشگاهِ سنجش فقط دانشگاه طرف قرارداد؛ متن دیگر به «توضیح» ردیف می‌رود (self.uni_note)."""
        edu, known, raw = self._sanjesh_uni(row, cols)
        self.uni_note = None
        if raw and self.contracted:
            hit = self.contracted.get(services.uni_key(raw))
            if not hit:
                self.uni_note = f"دانشگاه در اکسل: {raw}"
            raw = hit
        return edu, known, raw

    def _sanjesh_uni(self, row, cols) -> tuple[str, Optional[str], Optional[str]]:
        """D-117: (نظام، دانشگاه شناخته‌شده، دانشگاه خام) برای ردیف سنجش. اگر اکسل ستون جدای «نظام آموزشی» دارد
        (مثل خروجی خود سامانه)، نظام از آن و دانشگاه از «دانشگاه»؛ وگرنه روش قدیمی (دانشگاه = نظام)."""
        sys_cell = _pick(row, cols, "نظام آموزشی", "نظام")
        uni_cell = _get(row, cols, "دانشگاه")
        if "نظامآموزشی" in cols or "نظام" in cols:
            s1, rest = split_university(uni_cell)
            known = self.uni_names.get(services.uni_key(rest)) if rest else None
            edu = parse_system(sys_cell) or s1 or self.uni_system(known or rest) or "ندارد"
            return edu, known, (known or rest or None)
        edu, known = self.system_and_university(uni_cell)
        if edu == "ندارد":
            edu = self.uni_system(known) or "ندارد"
        _, rest = split_university(uni_cell)
        return edu, known, known

    # ------------------------------------------------------------ کمکی‌ها
    def _flush(self, obj):
        if self.apply:
            self.db.add(obj)
            self.db.flush()
        else:
            self._new_ids -= 1
            obj.id = self._new_ids

    def advisor(self, raw) -> tuple[Optional[models.User], Optional[models.Agency]]:
        name = _s(raw)
        if not name or name == "موسسه":
            return self._user(PLACEHOLDER_ADVISOR, active=False), None
        k = _key(name)
        if k in self.agencies:
            return self._user(PLACEHOLDER_ADVISOR, active=False), self.agencies[k]
        if not re.match(r"^(خانم|آقای|آقا)\s", name):
            # بدون «خانم/آقای» = نام نمایندگی (قم، نمایندگی ۳…) یا مقدار نامربوط (مثل «کنسل»)
            if name not in self.r.advisors:
                self.r.advisors[name] = "نمایندگی/مقدار نامعلوم؛ کارشناس «نامعلوم» گذاشته شد — اگر نمایندگی است اول در تنظیمات تعریفش کنید"
            return self._user(PLACEHOLDER_ADVISOR, active=False), None
        for uk, u in self.users.items():  # «کارشناس ۱» = «کارشناس ۱»
            if uk == k or uk.endswith(k) or k.endswith(uk):
                return u, None
        return self._user(name), None

    def _user(self, full_name: str, active: bool = True) -> models.User:
        k = _key(full_name)
        if k in self.users:
            return self.users[k]
        u = models.User(full_name=full_name, role="کارشناس", username=f"excel_{len(self.users) + 1}_{secrets.token_hex(2)}",
                        password_hash=hash_password(secrets.token_urlsafe(12)), active=active)
        self._flush(u)
        self.users[k] = u
        self.r.advisors[full_name] = "کاربر جدید (رمز را دسترسی‌کل از تنظیمات بگذارد)" if active else "کاربر جای‌نگهدار غیرفعال"
        self.r.counts["کاربر کارشناس ساخته‌شده"] += 1
        return u

    def _set(self, obj, field_name: str, value, label: str) -> bool:
        """فقط اگر مقدار اکسل خالی نیست و با سامانه فرق دارد؛ تغییر در گزارش شمرده می‌شود."""
        if value in (None, "", []) or getattr(obj, field_name) == value:
            return False
        if self.apply:
            setattr(obj, field_name, value)
        self.r.counts[f"به‌روزرسانی {label}"] += 1
        return True

    def person(self, nid: str, first: str, last: str, **extra) -> tuple[models.Person, bool]:
        if nid in self.people:
            p = self.people[nid]
            for k, v in {"first_name": first, "last_name": last, **extra}.items():
                if self.update:
                    self._set(p, k, v, "شخص")
                elif getattr(p, k, None) in (None, "", []):  # D-163: هر همگام‌سازی جاهای خالیِ اطلاعات فردی را پر می‌کند
                    self._set(p, k, v, "شخص (جای خالی)")
            return p, False
        # D-137: نام/فامیل خالی بماند (نه «؟») تا کاربر خودش پر کند؛ داشبورد آن را ناقص نشان می‌دهد
        p = models.Person(national_id=nid, first_name=first or "", last_name=last or "", **{k: v for k, v in extra.items() if v})
        self._flush(p)
        self.people[nid] = p
        self.r.counts["شخص جدید"] += 1
        return p, True

    # ------------------------------------------------------------ شیت دانشجویان (خدمات)
    def students(self, ws):
        if withdraw_space(ws.title):
            return False
        hr, cols = _header(ws, ["کد ملی", "مقطع", "وضعیت", "کارشناس"])
        if not hr:
            return False
        self.r.sheets.append({"sheet": ws.title, "type": "دانشجویان (لیست خدمات)"})
        existing_cases = {(c.person_id, c.level): c for c in self.db.query(models.Case).all()}
        for i, row in enumerate(ws.iter_rows(min_row=hr + 1, values_only=True), start=hr + 1):
            full = _s(_get(row, cols, "نام ، نام خانوادگی") or _get(row, cols, "نام، نام خانوادگی")
                      or _get(row, cols, "نام و نام خانوادگی"))  # D-137: هدر خروجی خود سامانه
            raw_nid = _s(_get(row, cols, "کد ملی")).upper()
            # D-137: کد ملی موقت (TMPxxxx) از فایل خدمات هم پذیرفته می‌شود تا پرونده با نام پیدا شود
            nid = raw_nid if services.is_temp_national_id(raw_nid) else national_id(raw_nid)
            if not full and not nid:
                continue
            # D-153: هیچ‌کس جا نمی‌ماند؛ ردیف ایراددار با کد ملی موقت / مقطع حدسی وارد می‌شود و هشدار + آلارم داشبورد دارد
            raw_code = re.sub(r"\D", "", _s(_get(row, cols, "کد موسسه")))
            raw_code = raw_code if len(raw_code) in (10, 11) else ""
            if not nid:
                if not re.search(r"[آ-یءئؤ]", full):
                    self.r.warn(ws.title, i, f"«{full}» نام ندارد؛ وارد نشد")
                    continue
                nid = sanjesh_temp_nid(raw_code, None, None, full)
                self.r.warn(ws.title, i, f"«{full}» کد ملی معتبر ندارد{f' («{raw_nid}»)' if raw_nid else ''}؛ با کد ملی موقت {nid} وارد شد، کد ملی را تکمیل کنید")
                self.r.counts["دانشجو با کد ملی موقت"] += 1
            elif nid in self.people and full and not (raw_code and any(
                    (c.institute_code or c.agency_code) == raw_code for c in self.cases_of.get(self.people[nid].id, []))) \
                    and not same_person_name(  # D-167: کد موسسه‌ی همین ردیف روی پرونده‌ی صاحب کد ملی است ← همان نفر
                    (f"{_s(_get(row, cols, 'اسم'))} {_s(_get(row, cols, 'فامیل'))}".strip() or full),  # ستون «اسم/فامیل» مقدم (D-164)
                    f"{self.people[nid].first_name} {self.people[nid].last_name}"):
                other = self.people[nid]
                tmp = sanjesh_temp_nid(raw_code, None, None, full)
                self.r.warn(ws.title, i, f"کد ملی {nid} مال «{other.first_name} {other.last_name}» است ولی اینجا «{full}» آمده؛ "
                                         f"«{full}» با کد ملی موقت {tmp} جدا وارد شد. کد ملی یکی از این دو اشتباه است؛ بررسی و اصلاح کنید")
                self.r.counts["دانشجو با کد ملی تکراری (نام دیگر)"] += 1
                nid = tmp
            level = level_of(_get(row, cols, "مقطع"))
            if not level:
                guess = raw_code[6:8] if len(raw_code) == 11 else raw_code[5:7] if len(raw_code) == 10 else ""
                level = guess if guess in code_engine.LEVELS else "02"
                self.r.warn(ws.title, i, f"مقطع «{_s(_get(row, cols, 'مقطع'))}» شناخته نشد؛ «{code_engine.LEVELS[level]}» "
                                         f"{'از کد موسسه' if guess == level else 'گذاشته شد'}، بررسی کنید")
            if not services.is_temp_national_id(nid) and not services_valid_nid(nid):
                self.r.warn(ws.title, i, "کد ملی با رقم کنترل جور نیست (وارد شد، بررسی کنید)")
            first, last = _s(_get(row, cols, "اسم")), _s(_get(row, cols, "فامیل"))
            if not first and full:
                first, _, last = full.partition(" ")
            p, _ = self.person(nid, first, last, birth_date=jdate(_get(row, cols, "تاریخ تولد")),
                               phone_mobile=phone(_get(row, cols, "شماره تلفن")))
            self.by_name[_key(f"{p.first_name}{p.last_name}")].append(p)
            status_raw = _s(_get(row, cols, "وضعیت"))
            case_status, sp_status = STATUS_MAP.get(status_raw, ("ACTIVE", "خدمات"))
            if status_raw and status_raw not in STATUS_MAP:
                self.r.warn(ws.title, i, f"وضعیت «{status_raw}» شناخته نشد؛ «خدمات» گذاشته شد")
            advisor, agency = self.advisor(_get(row, cols, "کارشناس"))
            staff, _ = self.advisor(_get(row, cols, "کارشناس ستادی")) if _get(row, cols, "کارشناس ستادی") else (None, None)
            case = existing_cases.get((p.id, level))
            if case is None:
                # D-163/D-164: لیست خدمات «جایی که آن لحظه بوده» را نوشته (کاردانی)؛ قرارداد (و کد حسابداری) ممکن است ۰۵ یا
                # کارشناسی باشد. اگر همین نفر در همین گروه مقطع فقط یک پرونده دارد، همان است؛ پرونده‌ی دوم ساخته نمی‌شود
                group = compatible_levels(level)
                same = [c for (pid, lv), c in existing_cases.items() if pid == p.id and lv in group]
                if len(same) == 1:
                    case = same[0]
            if case is None:
                case = models.Case(person_id=p.id, level=level, advisor_id=advisor.id, status=case_status,
                                   staff_officer_id=staff.id if staff and staff.active else None,
                                   agency_id=agency.id if agency else None,
                                   finance_approval="APPROVED", manager_approval="APPROVED")  # قدیمی‌ها قبلاً تأیید شده‌اند
                self._flush(case)
                existing_cases[(p.id, level)] = case
                self.cases_of[p.id].append(case)
                if self.apply:
                    case.person = p
                    services.ensure_document_checklist(self.db, case)
                self.r.counts["پرونده‌ی جدید"] += 1
            else:
                self.r.counts["پرونده‌ی موجود (دوباره ساخته نشد)"] += 1
                if self.update:
                    self._set(case, "status", case_status if status_raw else None, "وضعیت پرونده")
                    if advisor.active:
                        self._set(case, "advisor_id", advisor.id, "کارشناس")
                    if staff and staff.active:
                        self._set(case, "staff_officer_id", staff.id, "کارشناس ستادی")
            year = _s(_get(row, cols, "سال"))
            term = _s(_get(row, cols, "ورودی"))
            if year.isdigit() and term in ("مهر", "بهمن"):
                y = int(year) + (1000 if len(year) == 3 else 0)
                sp = None
                if self.apply:
                    sp = self.db.query(models.ServicePeriod).filter_by(case_id=case.id, entry_year=y, entry_term=term, level=level).first()
                # D-117: «دانشگاه» ممکن است نظام را هم داشته باشد («علمی کاربردی صنایع»)؛ ستون «نظام آموزشی» اگر هست مقدم است
                sys_in_uni, uni_name = split_university(_get(row, cols, "دانشگاه"))
                uni_raw = self.uni_names.get(services.uni_key(uni_name), uni_name) if uni_name else ""
                if uni_raw:
                    self.uni_names.setdefault(services.uni_key(uni_raw), uni_raw)
                sp_system = (parse_system(_pick(row, cols, "نظام آموزشی", "نظام")) or sys_in_uni
                             or self.uni_system(uni_raw) or "ندارد")
                if sp_system != "ندارد" and (case.education_system or "ندارد") == "ندارد" and self.apply:
                    case.education_system = sp_system
                if sp is not None and (self.update or (sp.education_system or "ندارد") == "ندارد"):
                    self._set(sp, "education_system", sp_system if sp_system != "ندارد" else None, "دوره‌ی خدمت")
                if sp is not None and self.update:
                    self._set(sp, "accepted_university", uni_raw or None, "دوره‌ی خدمت")
                    self._set(sp, "major", _s(_get(row, cols, "رشته")) or None, "دوره‌ی خدمت")
                    self._set(sp, "university_student_id", _s(_get(row, cols, "شماره دانشجویی")) or None, "دوره‌ی خدمت")
                    self._set(sp, "status", sp_status if status_raw else None, "دوره‌ی خدمت")
                elif sp is not None:  # D-163: فقط جاهای خالی
                    for k, v in (("accepted_university", uni_raw or None), ("major", _s(_get(row, cols, "رشته")) or None),
                                 ("university_student_id", _s(_get(row, cols, "شماره دانشجویی")) or None)):
                        if getattr(sp, k) in (None, ""):
                            self._set(sp, k, v, "دوره‌ی خدمت (جای خالی)")
                if sp is None:
                    sp = models.ServicePeriod(case_id=case.id, entry_year=y, entry_term=term, level=level,
                                              accepted_university=uni_raw or None, education_system=sp_system,
                                              major=_s(_get(row, cols, "رشته")) or None,
                                              university_student_id=_s(_get(row, cols, "شماره دانشجویی")) or None,
                                              status=sp_status)
                    self._flush(sp)
                    self.r.counts["دوره‌ی خدمت"] += 1
                    seen_labels = set()
                    for col, label in (ARSHAD_TERM_COLS if level == "04" else TERM_COLS).items():
                        val = _s(_get(row, cols, col))
                        if val and self.apply and label not in seen_labels:
                            seen_labels.add(label)
                            self.db.add(models.TermRecord(service_period_id=sp.id, term_label=label, unit_selection_status="انجام‌شد", note=val))
            else:
                self.r.warn(ws.title, i, "سال/ورودی ندارد؛ پرونده بدون دوره‌ی خدمت وارد شد")
        return True

    # ------------------------------------------------------------ لیست سنجش: کد موسسه → پرونده
    def _sanjesh_case(self, sheet, i, code_raw, nid, name, level_hint, advisor, extra) -> Optional[models.Case]:
        """
        ستون «کد موسسه» لیست سنجش: ردیف به پرونده‌ی همان کد وصل می‌شود (D-88). اگر هنوز پرونده‌ای
        با این کد نیست، پرونده‌ی همان شخص و مقطع کد می‌گیرد؛ وگرنه شخص و پرونده‌ی «در سنجش» ساخته می‌شود.
        """
        raw = _s(code_raw)
        code = re.sub(r"\D", "", raw)
        if not code:
            return None  # «کد ندارد» / خالی = کد موسسه ندارد
        if code in self.by_code:
            hit = self.by_code[code]
            owner = hit.person if self.apply else None
            owner = owner or next((p for p in self.people.values() if p.id == hit.person_id), None)
            if owner is not None and owner.national_id != nid and not same_person_name(name, f"{owner.first_name} {owner.last_name}"):
                # D-156: کد موسسه‌ی این ردیف مال شخص دیگری است (اشتباه در اکسل)؛ قبلاً ردیف به پرونده‌ی او وصل می‌شد
                self.r.warn(sheet, i, f"کد موسسه {code} مال «{owner.first_name} {owner.last_name}» است ولی اینجا برای «{name}» آمده؛ "
                                      f"به آن پرونده وصل نشد. کد یکی از این دو اشتباه است؛ بررسی و اصلاح کنید")
                self.r.counts["کد موسسه‌ی تکراری (شخص دیگر)"] += 1
                return None
            return hit
        try:
            parsed = code_engine.parse(code)
        except code_engine.CodeError:
            self.r.warn(sheet, i, f"کد موسسه‌ی «{raw}» برای «{name}» ۱۰ یا ۱۱ رقم نیست؛ وصل نشد")
            return None
        level = parsed.level if parsed.level in code_engine.LEVELS else level_hint
        agency = None
        if len(code) == 10:
            agency = next((a for a in self.agencies.values() if a.code == parsed.agency), None)
            if agency is None:
                self.r.warn(sheet, i, f"کد نمایندگی {parsed.agency} در کد {code} تعریف نشده (تنظیمات ← نمایندگی‌ها)؛ وصل نشد")
                return None
        if nid in self.people:
            p = self.people[nid]
        else:
            first, _, last = name.partition(" ")
            p, _ = self.person(nid, first, last, **extra)
        group = compatible_levels(level)
        mine = [c for c in self.cases_of.get(p.id, []) if c.level in group and c.status != "CANCELLED"]
        cands = sorted([c for c in mine if not (c.institute_code or c.agency_code)], key=lambda c: c.level != level)
        coded = sorted([c for c in mine if c.institute_code or c.agency_code], key=lambda c: c.level != level)
        if coded and not cands:
            # D-164: همین نفر در همین گروه مقطع پرونده‌ی کددار دارد؛ کد سامانه مبناست، پرونده‌ی دوم ساخته نمی‌شود
            hit = coded[0]
            self.r.warn(sheet, i, f"کد موسسه‌ی اکسل ({code}) با کد سامانه‌ی «{name}» ({hit.institute_code or hit.agency_code}) فرق دارد؛ "
                                  f"ردیف به همان پرونده وصل شد (کد سامانه مبناست)")
            self.r.counts["کد اکسل با کد سامانه فرق دارد (وصل به پرونده‌ی موجود)"] += 1
            return hit
        if cands:
            case = cands[0]
            if case.level != level:  # مقطع قرارداد = مقطع داخل کد
                case.level = level
            self.r.counts["کد از لیست سنجش روی پرونده نشست"] += 1
        else:
            case = models.Case(person_id=p.id, level=level, advisor_id=advisor.id, status="SANJESH",
                               agency_id=agency.id if agency else None,
                               finance_approval="APPROVED", manager_approval="APPROVED")
            self._flush(case)
            self.cases_of[p.id].append(case)
            if self.apply:
                case.person = p
                services.ensure_document_checklist(self.db, case)
            self.r.counts["پرونده‌ی «در سنجش» از لیست سنجش"] += 1
        if len(code) == 11:
            case.institute_code = code
        else:
            case.agency_code = code
        self.by_code[code] = case
        return case

    # ------------------------------------------------------------ لیست سنجش
    def sanjesh(self, ws):
        if withdraw_space(ws.title):  # D-119: «کنسل ها و حذفی ها» شبیه لیست سنجش است ولی نیست
            return False
        arshad = "ارشد" in ws.title
        must = ["نام و نام خانوادگی", "کد ملی", "رشته"] if arshad else ["نام و نام خانوادگی", "کد ملی"]
        hr, cols = _header(ws, must)
        if not hr:
            return False
        # D-114: لیست سنجش (غیرارشد) = ستون پیگیری یا پرونده‌ی سنجش دارد (نام دقیق ستون مهم نیست)
        if not arshad and not any(("پیگیری" in h or "پرونده" in h) for h in cols):
            return False
        first_cell = next(ws.iter_rows(min_row=1, max_row=1, values_only=True))
        title = next((_s(v) for v in first_cell if v), "") or ws.title
        self.r.sheets.append({"sheet": ws.title, "type": "سنجش ارشد" if arshad else "سنجش"})
        period = None
        if self.apply:
            # D-154: لیستی که در سامانه تغییر نام داده شده دوباره ساخته نمی‌شود: عنوان اکسل، عنوان، وگرنه همان فصل/سال/نوع
            allp = self.db.query(models.SanjeshPeriod).order_by(models.SanjeshPeriod.id).all()
            period = (next((p for p in allp if p.excel_title == title), None) or next((p for p in allp if p.title == title), None))
            if period is None:
                key = services.sanjesh_period_key(title, "سالانه_ارشد" if arshad else None)
                same = [p for p in allp if key and services.sanjesh_period_key(p.title, p.season) == key and not p.excel_title]
                period = same[0] if same else None
                if len(same) > 1:
                    self.r.warn(ws.title, 1, f"چند لیست سنجش شبیه «{title}» در سامانه هست؛ ردیف‌ها به «{period.title}» رفت. "
                                             f"لیست‌های تکراری را از «ویرایش لیست ← ادغام» یکی کنید")
            if period is not None and not period.excel_title:
                period.excel_title = title
        if period is None:
            season = "سالانه_ارشد" if arshad else ("بهمن" if "بهمن" in title else "مهر")
            period = models.SanjeshPeriod(title=title, season=season, level="04" if arshad else None, excel_title=title)
            self._flush(period)
            self.r.counts["دوره‌ی سنجش"] += 1
        seen_name: dict = {}  # D-152: کد ملی ← نام ردیفی که اول با آن کد ملی آمد
        if self.apply and period.id > 0:
            seen_name = {e.national_id: e.full_name for e in self.db.query(models.SanjeshEntry).filter_by(period_id=period.id)}
        seen = set(seen_name)
        excel_rows = []  # D-156: (ردیف، نام، کد ملی نهایی) برای مقایسه‌ی اکسل با سامانه
        for i, row in enumerate(ws.iter_rows(min_row=hr + 1, values_only=True), start=hr + 1):
            name = _s(_get(row, cols, "نام و نام خانوادگی"))
            nid = national_id(_get(row, cols, "کد ملی"), extra_zeros=True)
            if not name:
                continue
            if nid and len(re.sub(r"\D", "", _s(_get(row, cols, "کد ملی")))) > 10:
                self.r.warn(ws.title, i, f"کد ملی «{_s(_get(row, cols, 'کد ملی'))}» صفر اضافه داشت؛ {nid} ثبت شد، بررسی کنید")
            if not nid:
                if not re.search(r"[آ-یءئؤ]", name):  # «315»، «73»: ردیف شماره، نه نام
                    self.r.warn(ws.title, i, f"«{name}» نام ندارد؛ وارد نشد")
                    continue
                # D-144: بدون کد ملی معتبر هم وارد می‌شود (کد ملی موقت) تا در سامانه پیدا و بعداً تکمیل شود
                raw_code = re.sub(r"\D", "", _s(_get(row, cols, "کد موسسه")))
                nid = sanjesh_temp_nid(raw_code if len(raw_code) in (10, 11) else "", _tracking(row, cols), _file_no(row, cols), name)
                bad = _s(_get(row, cols, "کد ملی"))
                self.r.warn(ws.title, i, f"«{name}» کد ملی معتبر ندارد{f' («{bad}»)' if bad else ''}؛ با کد ملی موقت {nid} وارد شد، کد ملی را تکمیل کنید")
                self.r.counts["ردیف سنجش با کد ملی موقت"] += 1
            if nid in seen and not same_person_name(name, seen_name.get(nid, name)):
                # D-152: همین کد ملی در همین لیست برای شخص دیگری آمده (اشتباه تایپ در اکسل). قبلاً این ردیف بی‌صدا کنار
                # می‌رفت و شخص در سامانه نبود؛ حالا با کد ملی موقت وارد می‌شود تا با نام پیدا شود و کد ملی درستش ثبت شود.
                raw_code = re.sub(r"\D", "", _s(_get(row, cols, "کد موسسه")))
                tmp = sanjesh_temp_nid(raw_code if len(raw_code) in (10, 11) else "", _tracking(row, cols), _file_no(row, cols), name)
                self.r.warn(ws.title, i, f"کد ملی {nid} در همین لیست برای «{seen_name.get(nid)}» هم آمده؛ «{name}» با کد ملی موقت {tmp} "
                                         f"وارد شد. کد ملی یکی از این دو اشتباه است؛ بررسی و اصلاح کنید")
                self.r.counts["ردیف سنجش با کد ملی تکراری (نام دیگر)"] += 1
                nid = tmp
            excel_rows.append((i, name, nid))
            if nid in seen:
                # D-114: حتی بدون «به‌روزرسانی»، شماره‌ی پیگیری/پرونده‌ای که در سامانه خالی است از اکسل پر می‌شود
                if not self.update and self.apply and period.id > 0:
                    old = self.db.query(models.SanjeshEntry).filter_by(period_id=period.id, national_id=nid).first()
                    if old is not None:
                        if not old.tracking_no:
                            self._set(old, "tracking_no", _tracking(row, cols), "شماره پیگیری سنجش")
                        if not old.file_no:
                            self._set(old, "file_no", _file_no(row, cols), "شماره پرونده سنجش")
                        # D-117: نظام، دانشگاه و نتیجه‌ای که در سامانه خالی است هم از اکسل پر می‌شود
                        _edu, _uni, _raw = self.sanjesh_uni(row, cols)
                        if _edu != "ندارد" and (old.education_system or "ندارد") == "ندارد":
                            self._set(old, "education_system", _edu, "نظام آموزشی ردیف سنجش")
                        _r1, _r2 = results_of(row, cols)
                        if _r1 and not old.result:
                            self._set(old, "result", _r1, "نتیجه‌ی دوره‌ی اول")
                        if _r2 and not old.result2:
                            self._set(old, "result2", _r2, "نتیجه‌ی دوره‌ی دوم")
                        _idn = _id_number(row, cols)
                        _bfull, _by = _birth(row, cols)
                        if _idn and not old.id_number:
                            self._set(old, "id_number", _idn, "شماره شناسنامه ردیف سنجش")
                        if _by and not old.birth_year:
                            self._set(old, "birth_year", _by, "سال تولد ردیف سنجش")
                        if self.uni_note and not old.note:
                            self._set(old, "note", self.uni_note, "توضیح ردیف سنجش")
                        if _raw and not old.accepted_university and not old.university:
                            if old.result and not services.sanjesh_failed(old):
                                self._set(old, "accepted_university", _raw, "دانشگاه ردیف سنجش")
                            else:
                                self._set(old, "university", _raw, "دانشگاه ردیف سنجش")
                if self.update and self.apply and period.id > 0:
                    old = self.db.query(models.SanjeshEntry).filter_by(period_id=period.id, national_id=nid).first()
                    if old is not None:
                        if not old.case_id:
                            adv0, _ = self.advisor(_get(row, cols, "کارشناس"))
                            c0 = self._sanjesh_case(ws.title, i, _get(row, cols, "کد موسسه"), nid, name,
                                                    level_of(_get(row, cols, "مقطع")) or "02", adv0,
                                                    {"phone_mobile": phone(_get(row, cols, "شماره تماس")),
                                                     "id_number": _s(_get(row, cols, "شماره شناسنامه")) or None})
                            if c0 is not None:
                                old.case_id, old.person_id = c0.id, c0.person_id
                                self.r.counts["به‌روزرسانی اتصال ردیف سنجش به پرونده"] += 1
                        res, res2 = results_of(row, cols)
                        reg = _s(_get(row, cols, "ثبت نام"))
                        self._set(old, "phone", phone(_get(row, cols, "شماره تماس")), "ردیف سنجش")
                        self._set(old, "tracking_no", _tracking(row, cols), "ردیف سنجش")
                        self._set(old, "file_no", _file_no(row, cols), "ردیف سنجش")
                        self._set(old, "result", res, "ردیف سنجش")
                        self._set(old, "result2", res2, "ردیف سنجش")
                        _edu, _uni, _raw = self.sanjesh_uni(row, cols)
                        if _edu != "ندارد" and (self.update or (old.education_system or "ندارد") == "ندارد"):
                            self._set(old, "education_system", _edu, "ردیف سنجش")
                        if _raw and old.result and not services.sanjesh_failed(old) and (self.update or not old.accepted_university):
                            self._set(old, "accepted_university", _raw, "ردیف سنجش")
                        elif _raw and (self.update or not old.university):
                            self._set(old, "university", _raw, "ردیف سنجش")
                        _idn = _id_number(row, cols)
                        _bfull, _by = _birth(row, cols)
                        if _idn:
                            self._set(old, "id_number", _idn, "ردیف سنجش")
                        if _by:
                            self._set(old, "birth_year", _by, "ردیف سنجش")
                        if reg:
                            self._set(old, "registration_status", "انجام_شد" if reg == "انجام شد" else "کنسل_کرده" if reg.startswith("کنسل") else "در_انتظار", "ردیف سنجش")
                continue
            seen.add(nid)
            seen_name[nid] = name
            _p0 = self.people.get(nid)
            if _p0 is not None and not same_person_name(name, f"{_p0.first_name} {_p0.last_name}"):
                self.r.warn(ws.title, i, f"کد ملی {nid} در سامانه مال «{_p0.first_name} {_p0.last_name}» است ولی اینجا «{name}» آمده؛ "
                                         f"ردیف به همان شخص وصل شد، اگر دو نفرند کد ملی را اصلاح کنید")
            advisor, _ = self.advisor(_get(row, cols, "کارشناس"))
            reg = _s(_get(row, cols, "ثبت نام"))
            result, result2 = results_of(row, cols)
            failed = result == "غیرمجاز" or result2 == "مردود"
            edu, uni, uni_raw = self.sanjesh_uni(row, cols)
            entry = models.SanjeshEntry(
                period_id=period.id, full_name=name, national_id=nid, phone=phone(_get(row, cols, "شماره تماس")),
                tracking_no=_tracking(row, cols),
                file_no=_file_no(row, cols),
                level="04" if arshad else level_of(_get(row, cols, "مقطع")),
                majors=[m for m in [_s(_get(row, cols, "رشته"))] if m], education_system=edu, advisor_id=advisor.id,
                registration_status="انجام_شد" if reg == "انجام شد" else "کنسل_کرده" if reg.startswith("کنسل") else "در_انتظار",
                result=result, result2=result2, accepted_university=uni_raw if not failed and result else None,
                university=uni_raw if not (not failed and result) else None, note=self.uni_note,
                id_number=_id_number(row, cols), birth_year=_birth(row, cols)[1],
            )
            if not arshad and not entry.level:
                entry.level = "02"
                self.r.warn(ws.title, i, "مقطع خالی/نامعلوم؛ «کاردانی» گذاشته شد، بررسی کنید")
            case = self._sanjesh_case(ws.title, i, _get(row, cols, "کد موسسه"), nid, name, entry.level or "04", advisor,
                                      {"phone_mobile": entry.phone or None, "id_number": entry.id_number,
                                       **({"birth_date": _birth(row, cols)[0]} if _birth(row, cols)[0] else {})})
            if case is not None:
                entry.case_id = case.id
                self.r.counts["ردیف سنجش وصل به پرونده"] += 1
            p = self.people.get(nid)
            if p:
                entry.person_id = p.id
            self._flush(entry)
            self.sanjesh_by_name[_key(name)].append(entry)
            self.r.counts["ردیف سنجش"] += 1
        if self.apply and period.id > 0:
            self._check_missing(ws.title, period, excel_rows)
        return True

    def _check_missing(self, sheet: str, period, excel_rows: list):
        """D-156: هر ردیف اکسل که بعد از ورود، نه با کد ملی و نه با نام در این لیست سامانه دیده نمی‌شود، با دلیلش گزارش می‌شود."""
        self.db.flush()
        ents = self.db.query(models.SanjeshEntry).filter_by(period_id=period.id).all()
        live = {e.national_id for e in ents if not e.withdrawn_id}
        gone = {e.national_id: e for e in ents if e.withdrawn_id}
        names = {_key(e.full_name) for e in ents if not e.withdrawn_id}
        for i, name, nid in excel_rows:
            if nid in live or _key(name) in names:
                continue
            if nid in gone:
                why = "در کنسلی/راکد است (از لیست برداشته شده)؛ برای برگرداندن از صفحه‌ی کنسلی «بازگرداندن» را بزنید"
            else:
                why = "وارد نشد؛ این ردیف را بررسی کنید"
            self.r.missing.append({"sheet": sheet, "row": i, "name": name, "national_id": nid, "period": period.title, "reason": why,
                                   "withdrawn": nid in gone})
            if nid not in gone:
                self.r.warn(sheet, i, f"«{name}» ({nid}) در «{period.title}» سامانه نیست: {why}")

    # ------------------------------------------------------------ بایگانی و کد
    def archive(self, ws):
        hr, cols = _header(ws, ["کد داوطلب", "مقطع"])
        if not hr:
            return False
        self.r.sheets.append({"sheet": ws.title, "type": "بایگانی و اختصاص کد"})
        taken = {c for (c,) in self.db.query(models.Case.institute_code).filter(models.Case.institute_code.is_not(None))}
        taken |= {c for (c,) in self.db.query(models.Case.agency_code).filter(models.Case.agency_code.is_not(None))}
        taken |= set(self.by_code)
        taken |= set(services.previous_codes_all(self.db))  # D-211
        for i, row in enumerate(ws.iter_rows(min_row=hr + 1, values_only=True), start=hr + 1):
            code = re.sub(r"\D", "", _s(_get(row, cols, "کد داوطلب")))
            name = _s(_get(row, cols, "نام ،نام خانوادگی") or _get(row, cols, "نام، نام خانوادگی"))
            if not code:
                continue
            if code in taken:
                self.r.counts["کد از قبل ثبت بود"] += 1
                continue
            level = code[6:8] if len(code) == 11 else code[5:7] if len(code) == 10 else None
            matches = {id(p): p for p in (self.by_name.get(_key(name)) or self._people_named(name))}.values()
            all_cases = [c for p in matches for c in self.cases_of.get(p.id, [])]
            same_level = [c for c in all_cases if c.level == level]
            cases = same_level or (all_cases if len(all_cases) == 1 else [])
            if not all_cases and self._archive_from_sanjesh(ws.title, i, code, name, level):
                taken.add(code)
                continue
            # D-136: دیپلم و مهارت مستقیم به لیست خدمات می‌روند؛ اگر فقط در بایگانی‌اند، پرونده‌شان همین‌جا ساخته می‌شود
            if not all_cases and level in ("01", "07") and name:
                if self._archive_school_case(ws.title, i, code, name, level, matches):
                    taken.add(code)
                    continue
            if len(cases) != 1:
                self.r.unmatched_codes.append({"sheet": ws.title, "row": i, "code": code, "name": name,
                                               "reason": "نامی در لیست خدمات پیدا نشد" if not all_cases else "چند پرونده‌ی هم‌نام/هم‌مقطع"})
                self.r.counts["کد بدون تطبیق"] += 1
                continue
            if cases[0].level != level:
                self.r.warn(ws.title, i, f"کد {code} مقطع {level} دارد ولی پرونده‌ی «{name}» در لیست خدمات مقطع {cases[0].level} است؛ کد نشست، بررسی کنید")
            case = cases[0]
            if case.institute_code or case.agency_code:
                self.r.counts["پرونده از قبل کد داشت"] += 1
                continue
            if len(code) == 11:
                case.institute_code = code
            else:
                case.agency_code = code
            taken.add(code)
            self.by_code[code] = case
            if self.apply:
                for col, doc_name in ARCHIVE_DOCS.items():
                    v = _s(_get(row, cols, col))
                    if v == "دارد":
                        doc = self.db.query(models.Document).filter_by(case_id=case.id, doc_type=doc_name).first()
                        if doc and doc.status == "MISSING":
                            doc.status, doc.note = "VERIFIED", "بایگانی فیزیکی (ورود از اکسل)"
            self.r.counts["کد روی پرونده نشست"] += 1
        return True

    def _archive_school_case(self, sheet, i, code, name, level, matches) -> bool:
        """D-136: دیپلم/مهارت فقط با نام و کد موسسه: پرونده‌ی «فعال» همان کد. شخص تکراری نیست؛ کد ملی موقت می‌گیرد."""
        people = list(matches)
        if len(people) > 1:
            return False
        if people:
            p = people[0]
        else:
            first, _, last = name.partition(" ")
            p, _ = self.person(services.temp_national_id(code), first, last)
            self.r.warn(sheet, i, f"«{name}» کد ملی ندارد؛ کد ملی موقت گذاشته شد. از پروفایل کد ملی و اطلاعات را کامل کنید")
        adv = self._user(PLACEHOLDER_ADVISOR, active=False)
        case = models.Case(person_id=p.id, level=level, advisor_id=adv.id, status="ACTIVE", institute_code=code,
                           finance_approval="APPROVED", manager_approval="APPROVED")
        self._flush(case)
        self.cases_of[p.id].append(case)
        self.by_code[code] = case
        if self.apply:
            case.person = p
            services.ensure_document_checklist(self.db, case)
        self.r.counts["پرونده‌ی دیپلم/مهارت از بایگانی (فعال)"] += 1
        return True

    def _archive_from_sanjesh(self, sheet, i, code, name, level) -> bool:
        """کد بایگانی برای کسی که فقط در لیست سنجش است (نه لیست خدمات): از کد ملی ردیف سنجش پرونده ساخته/وصل می‌شود."""
        entries = self.sanjesh_by_name.get(_key(name)) or []
        nids = {e.national_id for e in entries}
        if len(nids) != 1:
            return False
        nid = nids.pop()
        adv = next((u for u in self.users.values() if u.id == entries[0].advisor_id), None) or self._user(PLACEHOLDER_ADVISOR, active=False)
        case = self._sanjesh_case(sheet, i, code, nid, entries[0].full_name, level or entries[0].level or "02", adv,
                                  {"phone_mobile": entries[0].phone or None})
        if case is None:
            return False
        for e in entries:
            if not e.case_id:
                e.case_id, e.person_id = case.id, case.person_id
        self.r.counts["کد بایگانی از راه لیست سنجش نشست"] += 1
        return True

    # ------------------------------------------------------------ D-119: کنسلی‌ها و راکدها
    def withdrawals(self, ws):
        space = withdraw_space(ws.title)
        if not space:
            return False
        hr, cols = _header(ws, ["کد ملی", "توضیح"])
        if not hr:
            return False
        self.r.sheets.append({"sheet": ws.title, "type": "راکدها" if space == "dormant" else "کنسلی‌ها و حذفی‌ها"})
        heads = [(j, re.sub(r"\s+", " ", _s(v)).strip()) for j, v in
                 enumerate(next(ws.iter_rows(min_row=hr, max_row=hr, values_only=True))) if _s(v)]
        existing = {w.excel_key: w for w in self.db.query(models.Withdrawal).filter(models.Withdrawal.imported.is_(True))}

        def col(row, *words):
            for j, h in heads:
                if all(w in h for w in words) and j < len(row) and _s(row[j]):
                    return row[j]
            return None

        for i, row in enumerate(ws.iter_rows(min_row=hr + 1, values_only=True), start=hr + 1):
            name = re.sub(r"\s+", " ", _s(col(row, "نام") or "")).strip()
            if not name:
                continue
            excel = {h: (_s(row[j]) if j < len(row) and row[j] is not None else "") for j, h in heads}
            nid = national_id(col(row, "کد ملی"))
            code = re.sub(r"\D", "", _s(col(row, "کد موسسه") or col(row, "کد داوطلب")))
            note = _s(col(row, "توضیح"))
            date = jdate(col(row, "تاریخ")) or None
            key = f"{space}|{nid or _key(name)}"
            person = self.people.get(nid) if nid else None
            case = self.by_code.get(code) if code else None
            if case is None and person is not None:
                live = [c for c in self.cases_of.get(person.id, []) if c.status not in ("GRADUATED",)]
                case = max(live, key=lambda c: c.id) if live else None
            if person is None and case is not None:
                person = case.person
            if person is None and nid:  # مثل درخواست کنسلی از لیست سنجش: شخص از همین ردیف ساخته می‌شود تا برگشت ممکن باشد
                first, _, last = name.partition(" ")
                person, _ = self.person(nid, first, last, phone_mobile=phone(col(row, "تماس")) or None,
                                        id_number=_s(col(row, "شناسنامه")) or None)
            if not nid:
                self.r.warn(ws.title, i, f"«{name}» کد ملی ندارد؛ فقط در فهرست {('راکد' if space == 'dormant' else 'کنسلی')} ثبت شد (به پرونده‌ای وصل نیست)")
            if space == "dormant":
                kind = next((k for w, k in DORMANT_REASON_WORDS if w in note), "سایر")
            else:
                kind = "انصراف" if "انصراف" in note else "فسخ" if ("فسخ" in note or "فصخ" in note) else "کنسلی"
            from_list = _s(col(row, "از لیست"))
            source = "sanjesh" if ("سنجش" in from_list or (case is not None and case.status == "SANJESH")) else "services"
            w = existing.get(key)
            if w is None and person is not None and self.apply:
                # D-123: کنسلی/راکدی که خود سامانه ثبت کرده (و در اکسل نوشته) دوباره ساخته نمی‌شود
                w = (self.db.query(models.Withdrawal).filter_by(person_id=person.id, status="APPROVED")
                     .filter(models.Withdrawal.space.in_([space]) if space == "dormant"
                             else (models.Withdrawal.space == "cancel") | models.Withdrawal.space.is_(None))
                     .order_by(models.Withdrawal.id.desc()).first())
                if w is not None and not w.imported:
                    self.r.counts["کنسلی/راکد از قبل در سامانه"] += 1
                    continue
            if w is not None:
                if self.apply:
                    w.excel, w.full_name, w.reason = excel, name, note or w.reason
                    if person is not None and w.person_id is None:
                        w.person_id = person.id
                self.r.counts["به‌روزرسانی ردیف کنسلی/راکد"] += 1
                continue
            w = models.Withdrawal(kind=kind, space=space, source=source, person_id=person.id if person else None,
                                  case_id=case.id if case else None, reason=note or "ورود از اکسل موسسه", status="APPROVED",
                                  withdraw_date=date, decision_note="ورود از اکسل موسسه", imported=True, excel=excel,
                                  excel_key=key, full_name=name)
            self._flush(w)
            existing[key] = w
            self.r.counts["راکد از اکسل" if space == "dormant" else "کنسلی از اکسل"] += 1
            st: dict = {"hidden_entries": []}
            if case is not None and case.status in ("SANJESH", "ACTIVE"):
                st["case_status"] = case.status
                if space == "cancel":
                    closed = [sp for sp in case.service_periods if sp.status == "خدمات"]
                    st["closed_periods"] = [sp.id for sp in closed]
                    if self.apply:
                        for sp in closed:
                            sp.status = "انصراف"
                if self.apply:
                    case.status = "DORMANT" if space == "dormant" else "CANCELLED"
                    # D-120: کل پوشه‌ی فرد به «<سال>/کنسلی ها» یا «<سال>/راکد ها»
                    try:
                        moved = services.move_case_folder_to_space(self.db, case, space)
                    except Exception as e:  # پوشه‌ی قفل/ناموجود: پرونده منتقل می‌شود، پوشه بعداً از «بایگانی»
                        moved = None
                        self.r.warn(ws.title, i, f"پوشه‌ی «{name}» جابه‌جا نشد: {e}")
                    if moved:
                        st.update(previous_folder=str(moved[0]), new_folder=str(moved[1]))
                        self.r.counts["پوشه به راکد ها رفت" if space == "dormant" else "پوشه به کنسلی ها رفت"] += 1
                self.r.counts["پرونده به راکد رفت" if space == "dormant" else "پرونده به کنسلی رفت"] += 1
            if person is not None and self.apply:
                q = self.db.query(models.SanjeshEntry).filter(models.SanjeshEntry.withdrawn_id.is_(None))
                hits = q.filter((models.SanjeshEntry.person_id == person.id) | (models.SanjeshEntry.national_id == person.national_id)).all()
                if hits:
                    self.r.counts["ردیف سنجش از لیست‌ها برداشته شد (کنسلی/راکد)"] += len(hits)
                for e in hits:
                    e.withdrawn_id = w.id
                st["hidden_entries"] = [e.id for e in hits]
            if self.apply:
                w.prev_state = st
        return True

    # ------------------------------------------------------------ D-157: فایل کامل کدها (حسابداری)
    def accounting(self, ws):
        """فایل حسابداری («کد معین» + «نام حساب تفصیلی» = «نام 14040203001-حرف»): فقط کدهای جاافتاده پرونده می‌سازند.
        هر اختلاف (کد مال کس دیگر، همین نفر در سامانه کد دیگری دارد، کد نامعتبر، کد تکراری در خود فایل) ساخته نمی‌شود و
        در «اختلاف کدها» گزارش می‌شود تا کاربر بگوید کدام درست است."""
        hr = None
        for i, row in enumerate(ws.iter_rows(min_row=1, max_row=8, values_only=True), start=1):
            if any(norm(_s(v)) == norm("نام حساب تفصیلی") for v in row if v is not None):
                hr = i
                break
        if hr is None:
            return False
        self.r.sheets.append({"sheet": ws.title, "type": "کدهای حسابداری"})
        seen: dict = {}

        def diff(i, name, code, kind, other=""):
            self.r.code_diffs.append({"sheet": ws.title, "row": i, "name": name, "code": code, "kind": kind, "other": other})
            self.r.counts["اختلاف کد (حسابداری)"] += 1

        for i, row in enumerate(ws.iter_rows(min_row=hr + 1, values_only=True), start=hr + 1):
            cells = [_s(v) for v in row if v is not None and _s(v)]
            txt = next((c for c in cells if re.search(r"[آ-ی]", c) and len(c.split()) >= 2
                        and not c.startswith(("دیپلم", "کاردانی", "کارشناسی", "ارشد", "مهارت"))), None)
            if not txt:
                continue
            digits = str(txt).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
            m = re.search(r"\d{8,12}", digits)
            name = re.sub(r"\s+", " ", digits[:m.start()] if m else digits).strip(" -")
            if not m:
                diff(i, name, "", "کد ندارد")
                continue
            code = m.group(0)
            try:
                parsed = code_engine.parse(code) if len(code) == 11 else None
            except code_engine.CodeError:
                parsed = None
            if parsed is None:
                near = [c for c in self.by_code if any(same_person_name(name, f"{q.first_name} {q.last_name}") for q in self._case_people(c))]
                diff(i, name, code, "کد نامعتبر (۱۱ رقم نیست یا ساختارش غلط است)", "، ".join(near[:3]))
                continue
            if code in seen:
                if not same_person_name(name, seen[code]):
                    diff(i, name, code, "کد تکراری در خود فایل حسابداری", seen[code])
                continue
            seen[code] = name
            if code in self.by_code:
                owner = next(iter(self._case_people(code)), None)
                from .code_master import name_match as _nm
                if owner is not None and not _nm(name, f"{owner.first_name} {owner.last_name}", loose=True):
                    diff(i, name, code, "این کد در سامانه مال شخص دیگری است", f"{owner.first_name} {owner.last_name}")
                else:
                    self.r.counts["کد حسابداری از قبل در سامانه"] += 1
                continue
            from .code_master import find_named, name_match
            name_match_ = name_match
            people = find_named(name, list(self.people.values()), lambda q: f"{q.first_name} {q.last_name}")
            if not people:
                # D-167: نام در سامانه کمی فرق دارد ولی ردیف سنجشِ هم‌نام کد ملی واقعی دارد و آن کد ملی در سامانه هست ←
                # همان شخص است (قبلاً اینجا برای همان آدم یک شخص تازه با کد ملی موقت ساخته می‌شد)
                _n = {e.national_id for es in self.sanjesh_by_name.values() for e in es
                      if not services.is_temp_national_id(e.national_id) and name_match(name, e.full_name)}
                if len(_n) == 1 and next(iter(_n)) in self.people:
                    people = [self.people[next(iter(_n))]]
            other = [c for q in people for c in self.cases_of.get(q.id, []) if c.level == parsed.level and (c.institute_code or c.agency_code)]
            if other:
                diff(i, name, code, "همین نفر در سامانه با کد دیگری هست", "، ".join(sorted({c.institute_code or c.agency_code for c in other})))
                continue
            bare = [c for q in people for c in self.cases_of.get(q.id, []) if c.level == parsed.level and not (c.institute_code or c.agency_code)]
            if len(bare) == 1:
                bare[0].institute_code = code
                self.by_code[code] = bare[0]
                self.r.counts["کد حسابداری روی پرونده‌ی بی‌کد نشست"] += 1
                continue
            if len(bare) > 1:
                diff(i, name, code, "چند پرونده‌ی بی‌کدِ هم‌نام در همین مقطع؛ کد ننشست (اول تکراری‌ها را ادغام کنید)",
                     "، ".join(f"{c.person.national_id}" for c in bare if self.apply and c.person))
                continue
            # D-159: هیچ‌کس دو بار ساخته نمی‌شود — اول همان شخصِ موجود (کد ملی واقعی مقدم)، بعد کد ملی ردیف سنجشِ هم‌نام
            real = [q for q in people if not services.is_temp_national_id(q.national_id)]
            if len(real) > 1:
                diff(i, name, code, "چند نفر هم‌نام با کد ملی واقعی در سامانه؛ معلوم نیست کد مال کدام است", "، ".join(q.national_id for q in real))
                continue
            if people:
                q = (real or people)[0]
                loose = [c for c in self.cases_of.get(q.id, []) if not (c.institute_code or c.agency_code)]
                if len(loose) == 1 and not any(c.level == parsed.level for c in self.cases_of.get(q.id, [])):
                    # مقطع پرونده با کد حسابداری (مبنا) فرق دارد؛ همان پرونده کد و مقطع درست را می‌گیرد، پرونده‌ی دوم ساخته نمی‌شود
                    c0 = loose[0]
                    old_level = c0.level
                    c0.institute_code, c0.level = code, parsed.level
                    for sp0 in (c0.service_periods if self.apply else []):
                        if sp0.level == old_level:
                            sp0.level = parsed.level
                    self.by_code[code] = c0
                    self.r.counts["کد حسابداری روی پرونده‌ی بی‌کد نشست"] += 1
                    self.r.warn(ws.title, i, f"«{name}»: پرونده‌ی بی‌کد مقطع {code_engine.LEVELS.get(old_level, old_level)} داشت؛ "
                                             f"طبق حسابداری کد {code} و مقطع {code_engine.LEVELS.get(parsed.level)} گرفت")
                    continue
            else:
                nids = {e.national_id for k, es in self.sanjesh_by_name.items() for e in es
                        if not services.is_temp_national_id(e.national_id) and name_match_(name, e.full_name)}
                nid0 = next(iter(nids)) if len(nids) == 1 and next(iter(nids)) not in self.people else services.temp_national_id(code)
                first, _, last = name.partition(" ")
                q, _ = self.person(nid0, first, last)
            # جاافتاده: پرونده‌ی تازه (فعال، دوره‌ی خدمت از سال و ورودی کد)
            adv = self._user(PLACEHOLDER_ADVISOR, active=False)
            case = models.Case(person_id=q.id, level=parsed.level, advisor_id=adv.id, status="ACTIVE", institute_code=code,
                               finance_approval="APPROVED", manager_approval="APPROVED")
            self._flush(case)
            self.cases_of[q.id].append(case)
            self.by_code[code] = case
            sp = models.ServicePeriod(case_id=case.id, entry_year=parsed.year, entry_term="مهر" if parsed.entry == "01" else "بهمن",
                                      level=parsed.level, education_system="ندارد", status="خدمات")
            self._flush(sp)
            if self.apply:
                case.person = q
                services.ensure_document_checklist(self.db, case)
            self.r.counts["پرونده‌ی جاافتاده از فایل حسابداری"] += 1
            self.r.warn(ws.title, i, f"«{name}» با کد {code} در سامانه نبود؛ پرونده‌ی فعال با کد ملی موقت ساخته شد، اطلاعاتش را کامل کنید")
        return True

    def _case_people(self, code):
        c = self.by_code.get(code)
        if c is None:
            return []
        p = c.person if self.apply and c.person is not None else next((x for x in self.people.values() if x.id == c.person_id), None)
        return [p] if p else []

    def _people_named(self, name):
        k = _key(name)
        return [p for p in self.people.values() if _key(f"{p.first_name}{p.last_name}") == k]

    # ------------------------------------------------------------ اجرا
    def run(self, paths: list) -> dict:
        books = [openpyxl.load_workbook(p, read_only=True, data_only=True) for p in paths]
        try:
            return self._run(books)
        finally:  # D-190: read_only فایل را باز نگه می‌دارد؛ در ویندوز نوشتنِ بعدی سامانه روی همان اکسل قفل می‌شد
            for wb in books:
                wb.close()

    def _run(self, books: list) -> dict:
        sheets = [ws for wb in books for ws in wb.worksheets]
        # ترتیب مهم است: اول دانشجویان (شخص/پرونده)، بعد سنجش، بعد کدها
        for handler in (self.students, self.sanjesh, self.archive, self.withdrawals, self.accounting):
            for ws in sheets:
                if any(s["sheet"] == ws.title for s in self.r.sheets):
                    continue
                handler(ws)
        if self.apply:
            # D-167: ثبت موقتِ همان نفرِ دارای کد ملی واقعی ← یکی؛ کد به پرونده‌ی اصلی (با مدارک) می‌رسد
            from .identity_repair import repair_temp_duplicates
            self.db.flush()
            for d in repair_temp_duplicates(self.db, commit=False):
                self.r.counts["ثبت تکراری با کد ملی موقت یکی شد"] += 1
                self.r.warn("—", 0, f"«{d['name']}»: ثبت موقت {d['temp']} با کد ملی {d['national_id']} یکی شد"
                                    + (f"؛ کد {'، '.join(d['codes'])} به پرونده‌ی اصلی رسید" if d["codes"] else ""))
            services.log_action(self.db, user_id=None, entity_type="import", entity_id=0, action="IMPORT",
                                detail={"counts": dict(self.r.counts)})
            self.db.commit()
        else:
            self.db.rollback()
        out = self.r.as_dict()
        out["applied"] = self.apply
        out["skipped_sheets"] = [ws.title for ws in sheets if not any(s["sheet"] == ws.title for s in self.r.sheets)]
        return out


def archive_code_rows(paths: list) -> list[dict]:
    """همه‌ی کدهای شیت‌های «بایگانی و اختصاص کد» (برای ساخت پوشه حتی اگر نفر هنوز پرونده ندارد)."""
    out = []
    for path in paths:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            out.extend(_archive_rows(wb))
        finally:
            wb.close()  # D-190
    return out


def _archive_rows(wb) -> list[dict]:
    out = []
    for ws in wb.worksheets:
        hr, cols = _header(ws, ["کد داوطلب", "مقطع"])
        if not hr:
            continue
        for row in ws.iter_rows(min_row=hr + 1, values_only=True):
            code = re.sub(r"\D", "", _s(_get(row, cols, "کد داوطلب")))
            name = _s(_get(row, cols, "نام ،نام خانوادگی") or _get(row, cols, "نام، نام خانوادگی"))
            if code and name and len(code) in (10, 11):
                out.append({"code": code, "name": name, "sheet": ws.title})
    return out


def services_valid_nid(nid: str) -> bool:
    if not re.fullmatch(r"\d{10}", nid) or len(set(nid)) == 1:
        return False
    s = sum(int(nid[i]) * (10 - i) for i in range(9)) % 11
    return int(nid[9]) == (s if s < 2 else 11 - s)


def run_import(db: Session, paths: list, apply: bool, update: bool = False) -> dict:
    # D-123: آنچه از اکسل خوانده می‌شود دوباره در اکسل نوشته نمی‌شود
    prev = db.info.get("no_excel")
    db.info["no_excel"] = True
    try:
        return Importer(db, apply, update).run(paths)
    finally:
        if prev is None:
            db.info.pop("no_excel", None)
        else:
            db.info["no_excel"] = prev


if __name__ == "__main__":
    import json
    import sys

    from .database import Base, SessionLocal, engine
    from .services import seed_document_types

    args = sys.argv[1:]
    apply = "--apply" in args
    update = "--update" in args
    files = [a for a in args if not a.startswith("--")]
    if not files:
        print(__doc__)
        sys.exit(1)
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed_document_types(db)
        rep = run_import(db, files, apply, update)
    print(json.dumps({k: rep[k] for k in ("applied", "sheets", "counts", "skipped_sheets", "advisors")}, ensure_ascii=False, indent=2))
    print(f"هشدارها: {len(rep['warnings'])} (۱۰ تای اول)")
    for w in rep["warnings"][:10]:
        print(" -", w)
    print(f"کدهای بدون تطبیق: {len(rep['unmatched_codes'])}")
    if not apply:
        print("\nاین فقط پیش‌نمایش بود. برای ورود واقعی همین دستور را با --apply اجرا کنید.")

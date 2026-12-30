"""
موتور کدگذاری داوطلبان — مؤسسه و نمایندگی  (v0.3 — منطق خالص، بدون دیتابیس)

قواعد (به CODE_RULES.md مراجعه شود):
  مؤسسه   : سال(۴) + ورودی(۲) + مقطع(۲) + شمارنده(۳)  = ۱۱ رقم   مثال 14050103001
  نمایندگی: سال(۳) + نمایندگی(۲) + مقطع(۲) + شمارنده(۳) = ۱۰ رقم   مثال 4050306978

دامنه‌ی شمارنده:
  مؤسسه   : (سال، مقطع)            — مهر و بهمن یک شمارنده‌ی مشترک دارند
  نمایندگی: (سال، نمایندگی، مقطع)  — ورودی مهر/بهمن در کد نیست
اجرای مستقیم فایل، خودآزمایی را اجرا می‌کند:  python code_engine.py
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

MAX_COUNTER = 999
OUTLIER_GAP = 50  # D-198
YEAR_MIN, YEAR_MAX = 1390, 1499  # بازه‌ی معقول سال شمسی (کد نمایندگی سال را ۳ رقمی نگه می‌دارد)

LEVELS = {
    "01": "دیپلم",
    "02": "کاردانی",
    "03": "کارشناسی",
    "04": "کارشناسی ارشد",
    "05": "کاردانی، کارشناسی",  # D-80: قرارداد از کاردانی تا کارشناسی، نه «کاردانی به کارشناسی»
    "06": "کارشناسی پیوسته",
    "07": "مهارت",
}
ENTRIES = {"01": "مهر", "02": "بهمن"}
# نام نمایندگی‌های شناخته‌شده فقط برای نمایش است. فهرست واقعی در جدول agencies
# دیتابیس است؛ کد هر نمایندگی ۰۱ تا ۹۹ معتبر است (B4، بازبینی 1405/07/20: قبلاً
# نمایندگی جدیدی مثل ۰۴ در دیتابیس ساخته می‌شد ولی کدش صادر نمی‌شد).
AGENCIES = {"01": "نمایندگی ۱", "02": "نمایندگی ۲", "03": "نمایندگی ۳"}


def is_valid_agency_code(agency: str) -> bool:
    return isinstance(agency, str) and len(agency) == 2 and agency.isdigit() and agency != "00"


class CodeError(ValueError):
    """کد نامعتبر یا ساختار اشتباه."""


class CounterExhausted(CodeError):
    """شمارنده‌ی این دامنه به 999 رسیده است."""


# ---------------------------------------------------------------- نرمال‌سازی ورودی
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_CHARS = str.maketrans({"ي": "ی", "ك": "ک", "\u200c": " "})


def norm_digits(value) -> str:
    """ارقام فارسی/عربی را به لاتین برمی‌گرداند و فاصله‌های اطراف را حذف می‌کند."""
    return str(value).strip().translate(_DIGITS)


def norm_text(value) -> str:
    """ي/ك عربی را یکدست و فاصله‌ها را تمیز می‌کند."""
    return " ".join(str(value).translate(_CHARS).split())


_LEVEL_ALIASES = {
    "دیپلم": "01",
    "کاردانی": "02",
    "کارشناسی": "03",
    "کارشناسی ارشد": "04",
    "کاردانی، کارشناسی": "05",
    "کاردانی،کارشناسی": "05",
    "کاردانی و کارشناسی": "05",  # نام رایج در اکسل
    "کارشناسی پیوسته": "06",
    "مهارت": "07",
    "مهارت دیپلم": "07",  # در اکسل ۱۴۰۴ با کد 07 آمده است
}


def level_code(text) -> str:
    """نام مقطع (با هر املای رایج) → کد دو رقمی."""
    key = norm_text(text)
    if key not in _LEVEL_ALIASES:
        raise CodeError(f"مقطع ناشناخته: {text!r}")
    return _LEVEL_ALIASES[key]


# ---------------------------------------------------------------- مدل کدها
def _check_common(year: int, level: str, counter: int) -> None:
    if not (YEAR_MIN <= year <= YEAR_MAX):
        raise CodeError(f"سال {year} خارج از بازه‌ی {YEAR_MIN}–{YEAR_MAX}")
    if level not in LEVELS:
        raise CodeError(f"کد مقطع نامعتبر: {level!r}")
    if not (1 <= counter <= MAX_COUNTER):
        raise CodeError(f"شمارنده باید بین 1 و {MAX_COUNTER} باشد، نه {counter}")


@dataclass(frozen=True)
class InstituteCode:
    year: int  # 1405
    entry: str  # "01" مهر | "02" بهمن
    level: str  # "01".."07"
    counter: int  # 1..999

    def __post_init__(self):
        _check_common(self.year, self.level, self.counter)
        if self.entry not in ENTRIES:
            raise CodeError(f"کد ورودی نامعتبر: {self.entry!r}")

    def __str__(self) -> str:
        return f"{self.year:04d}{self.entry}{self.level}{self.counter:03d}"

    @property
    def scope(self) -> tuple:
        return ("institute", self.year, self.level)


@dataclass(frozen=True)
class AgencyCode:
    year: int  # سال کامل (1405)؛ در کد فقط سه رقم آخر می‌آید (405)
    agency: str  # "03"
    level: str
    counter: int

    def __post_init__(self):
        _check_common(self.year, self.level, self.counter)
        if not is_valid_agency_code(self.agency):
            raise CodeError(f"کد نمایندگی نامعتبر (باید ۰۱ تا ۹۹ باشد): {self.agency!r}")

    def __str__(self) -> str:
        return f"{self.year % 1000:03d}{self.agency}{self.level}{self.counter:03d}"

    @property
    def scope(self) -> tuple:
        return ("agency", self.year, self.agency, self.level)


# ---------------------------------------------------------------- تجزیه
def parse(code) -> InstituteCode | AgencyCode:
    """طول کد نوع آن را مشخص می‌کند: ۱۱ رقم = مؤسسه، ۱۰ رقم = نمایندگی."""
    c = norm_digits(code)
    if not c.isdigit():
        raise CodeError(f"کد باید فقط رقم باشد: {code!r}")
    if len(c) == 11:
        return InstituteCode(int(c[:4]), c[4:6], c[6:8], int(c[8:]))
    if len(c) == 10:
        return AgencyCode(1000 + int(c[:3]), c[3:5], c[5:7], int(c[7:]))
    raise CodeError(f"طول کد {len(c)} رقم است؛ باید ۱۱ (مؤسسه) یا ۱۰ (نمایندگی) باشد: {code!r}")


# ---------------------------------------------------------------- تخصیص
def next_counter(existing: Iterable[str], scope: tuple, reserved: Iterable[str] = ()) -> int:
    """
    شماره‌ی بعدی = بیشترین شمارنده‌ی موجود در همان دامنه + 1.
    جای خالی (شماره‌ی سوخته/ابطال‌شده) هرگز دوباره استفاده نمی‌شود.
    کدهای نامعتبر نادیده گرفته می‌شوند؛ گزارش آن‌ها با validate_excel.py است.
    """
    counters = set()
    for c in existing:
        try:
            p = parse(c)
        except CodeError:
            continue
        if p.scope == scope:
            counters.add(p.counter)
    # D-198: یک کد پرتِ غلط (مثلاً ۲۵۴ وقتی بقیه تا ۰۲۸ هستند) نباید شمارنده را جهش بدهد.
    # شماره‌ای که بیش از OUTLIER_GAP از شماره‌ی قبلی‌اش جلوتر است «پرت» حساب می‌شود و مبنا نیست؛
    # ولی خودش هم هرگز دوباره داده نمی‌شود (تکراری نمی‌شود).
    ordered = sorted(counters)
    while len(ordered) >= 2 and ordered[-1] - ordered[-2] > OUTLIER_GAP:
        ordered.pop()
    # D-211: «کدهای قبلی» پرونده‌ها (reserved) هرگز دوباره صادر نمی‌شوند، ولی مبنای شمارنده هم نیستند
    # (کد قبلیِ غلطِ پرت مثل ۲۵۴ شمارنده را جهش نمی‌دهد). کد قبلی که دستی پاک شود آزاد می‌شود.
    held = set()
    for c in reserved:
        try:
            p = parse(c)
        except CodeError:
            continue
        if p.scope == scope:
            held.add(p.counter)
    n = (ordered[-1] if ordered else 0) + 1
    while n in counters or n in held:
        n += 1
    if n > MAX_COUNTER:
        raise CounterExhausted(f"شمارنده‌ی دامنه‌ی {scope} به {MAX_COUNTER} رسیده است")
    return n


def allocate_institute(existing: Iterable[str], year: int, entry: str, level: str, reserved: Iterable[str] = ()) -> InstituteCode:
    existing = list(existing)
    n = next_counter(existing, ("institute", year, level), reserved)
    return InstituteCode(year, entry, level, n)


def allocate_agency(existing: Iterable[str], year: int, agency: str, level: str, reserved: Iterable[str] = ()) -> AgencyCode:
    existing = list(existing)
    n = next_counter(existing, ("agency", year, agency, level), reserved)
    return AgencyCode(year, agency, level, n)


# ---------------------------------------------------------------- خودآزمایی
def _selftest() -> None:
    def raises(fn, *a):
        try:
            fn(*a)
        except CodeError:
            return True
        return False

    # مثال‌های رسمی
    p = parse("14050103001")
    assert p == InstituteCode(1405, "01", "03", 1) and str(p) == "14050103001"
    p = parse("14050203002")
    assert p.entry == "02" and p.counter == 2 and p.scope == ("institute", 1405, "03")
    p = parse("4050306978")
    assert p == AgencyCode(1405, "03", "06", 978) and str(p) == "4050306978"
    p = parse("4050202001")
    assert p == AgencyCode(1405, "02", "02", 1) and str(p) == "4050202001"
    p = parse("4050305001")
    assert p.level == "05" and p.counter == 1

    # رفت‌وبرگشت
    for c in ("14050103001", "14040202060", "14040207001", "4050303001", "4050306999"):
        assert str(parse(c)) == c

    # ارقام فارسی
    assert str(parse("۱۴۰۵۰۱۰۳۰۰۱")) == "14050103001"

    # کدهای نامعتبر
    assert raises(parse, "40522001")  # ۸ رقم
    assert raises(parse, "140501004076")  # ۱۲ رقم
    assert raises(parse, "14050903001")  # ورودی 09
    assert raises(parse, "14050108001")  # مقطع 08
    assert raises(parse, "14050103000")  # شمارنده صفر
    assert raises(parse, "4050003001")  # نمایندگی ۰۰ نامعتبر
    assert parse("4050403001").agency == "04"  # نمایندگی جدید (فقط در دیتابیس) هم معتبر است
    assert str(allocate_agency([], 1405, "04", "02")) == "4050402001"

    # تخصیص: مهر و بهمن شمارنده‌ی مشترک دارند
    existing = ["14050103001"]
    c2 = allocate_institute(existing, 1405, "02", "03")
    assert str(c2) == "14050203002", c2
    # مقطع دیگر مستقل است
    assert str(allocate_institute(existing + [str(c2)], 1405, "01", "05")) == "14050105001"
    # سال جدید از 1 شروع می‌شود
    assert str(allocate_institute(existing, 1406, "01", "03")) == "14060103001"
    # جای خالی پر نمی‌شود
    assert str(allocate_institute(["14050103001", "14050103003"], 1405, "01", "03")) == "14050103004"
    # D-211: کد قبلی دوباره صادر نمی‌شود ولی کد قبلیِ پرت شمارنده را جهش نمی‌دهد
    assert str(allocate_institute(["14050103001"], 1405, "01", "03", reserved=["14050103002"])) == "14050103003"
    assert str(allocate_institute(["14050103001"], 1405, "01", "03", reserved=["14050103254", "14050203255"])) == "14050103002"
    # نمایندگی: ورودی در دامنه نیست، از مؤسسه هم جداست
    ag = allocate_agency(["4050306978", "14050106040"], 1405, "03", "06")
    assert str(ag) == "4050306979", ag
    assert str(allocate_agency([], 1405, "03", "03")) == "4050303001"
    # سقف شمارنده
    try:
        allocate_agency(["4050306999"], 1405, "03", "06")
        raise AssertionError("باید CounterExhausted می‌داد")
    except CounterExhausted:
        pass

    # مقطع از روی متن
    assert level_code("کارداني و کارشناسي ") == "05"
    assert level_code("کارشناسی ارشد") == "04"
    print("همه‌ی خودآزمایی‌ها موفق بود ✔")


if __name__ == "__main__":
    _selftest()

"""
موتور قسط‌بندی قرارداد (v0.3 — منطق خالص، بدون دیتابیس و بدون رابط)

جریان ویزارد (تأییدشده):
  1. مبلغ کل قرارداد
  2. تخفیف مدیریت؟ (0 اگر ندارد — فقط وقتی >0 است جمله‌ی تخفیف در قرارداد چاپ می‌شود)
  3. مبلغ پیش‌پرداخت
  4. تاریخ پیش‌پرداخت
  5. شناسه‌ی پرداخت (اختیاری؛ اگر داده شود باید دقیقاً ۴ یا ۶ رقم باشد)
  6. مبلغ قسط ماهانه‌ی مدنظر
  7. روز پرداخت اقساط (یک عدد بین ۱ تا ۲۹ — سیستم اصلاً اجازه‌ی وارد کردن ۳۰ یا ۳۱ را نمی‌دهد)

همه‌ی مبالغ **ریال** و عدد صحیح‌اند (مثلاً 30/000/000 ریال = ۳ میلیون تومان).

قواعد محاسبه:
  ۱. مانده‌ی اقساط = کل − تخفیف − پیش‌پرداخت
  ۲. تعداد اقساط = ceil(مانده / قسط ماهانه)؛ کاربر تعداد یا تاریخ پایان را وارد نمی‌کند، سیستم خودش حساب و نمایش می‌دهد
  ۳. اولین قسط، یک ماه بعد از تاریخ پیش‌پرداخت (یا تاریخ قرارداد اگر پیش‌پرداختی نبود) است، در همان «روز پرداخت اقساط»
  ۴. چون روز همیشه بین ۱ تا ۲۹ است، در هیچ ماهی (۲۹ تا ۳۱ روزه) کم نمی‌آید؛ نیازی به جابه‌جایی «آخر ماه» نیست
  ۵. یک قسط «متفاوت» = مانده − (n−1)×قسط‌ماهانه: اگر از قسط ماهانه بیشتر بود اول اقساط، اگر کمتر بود آخر اقساط می‌آید
  ۶. قسط اسفند بعد از ۱۵ نباشد و قسط فروردین قبل از ۱۵ نباشد
  ۷. قسطی که مبلغ یا تاریخش با بقیه فرق دارد «استثنا» علامت می‌خورد (در فیش بولد می‌شود)
  ۸. پیش از تحویل هر برنامه، verify() جمع‌ها و ترتیب و قواعد را دوباره و مستقل چک می‌کند

اجرای مستقیم فایل، خودآزمایی را اجرا می‌کند:  python installment_engine.py
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

JDate = tuple  # (سال، ماه، روز)

ESFAND, FARVARDIN = 12, 1
ESFAND_MAX_DAY = 15  # قسط اسفند بعد از این روز نباشد
FARVARDIN_MIN_DAY = 15  # قسط فروردین قبل از این روز نباشد
INSTALLMENT_DAY_MIN, INSTALLMENT_DAY_MAX = 1, 29  # روز پرداخت اقساط؛ ۳۰/۳۱ اصلاً قابل ورود نیست
ODD_MAX_RATIO = 2.0  # هشدار: قسط متفاوت بیش از ۲ برابر عادی
ODD_MIN_RATIO = 0.25  # هشدار: قسط متفاوت کمتر از یک‌چهارم عادی

EXC_LABELS = {
    "amount_higher": "مبلغ بیشتر از قسط عادی",
    "amount_lower": "مبلغ کمتر از قسط عادی",
    "date_esfand": "تاریخ به ۱۵ اسفند اصلاح شد",
    "date_farvardin": "تاریخ به ۱۵ فروردین اصلاح شد",
}


class PlanError(ValueError):
    """داده‌ی ورودی نامعتبر یا برنامه‌ی قسط ناسازگار."""


# ---------------------------------------------------------------- ورودی‌ها
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def parse_rial(value) -> int:
    """'30/000/000 ریال' یا '30,000,000' یا ۳۰۰۰۰۰۰۰ → 30000000"""
    if isinstance(value, bool):
        raise PlanError("مبلغ نامعتبر")
    if isinstance(value, int):
        return value
    t = str(value).translate(_DIGITS)
    t = re.sub(r"[\s,/٬،.]|ریال", "", t)
    if not t.isdigit():
        raise PlanError(f"مبلغ نامعتبر: {value!r}")
    return int(t)


def fmt_rial(n: int, sep: str = "/") -> str:
    return f"{n:,}".replace(",", sep)


def to_toman(n_rial: int) -> int:
    return n_rial // 10


def parse_payment_ref(value) -> str:
    """شناسه‌ی پرداخت: دقیقاً ۴ یا ۶ رقم."""
    t = str(value).strip().translate(_DIGITS)
    if not t.isdigit() or len(t) not in (4, 6):
        raise PlanError(f"شناسه‌ی پرداخت باید دقیقاً ۴ یا ۶ رقم باشد: {value!r}")
    return t


def parse_installment_day(value) -> int:
    t = str(value).strip().translate(_DIGITS)
    if not t.isdigit():
        raise PlanError(f"روز پرداخت اقساط نامعتبر: {value!r}")
    d = int(t)
    if not (INSTALLMENT_DAY_MIN <= d <= INSTALLMENT_DAY_MAX):
        raise PlanError(f"روز پرداخت اقساط باید بین {INSTALLMENT_DAY_MIN} تا {INSTALLMENT_DAY_MAX} باشد؛ روز ۳۰/۳۱ مجاز نیست (دریافت شد: {value!r})")
    return d


# ---------------------------------------------------------------- تقویم شمسی
def is_leap(y: int) -> bool:
    """قاعده‌ی چرخه‌ی ۳۳ ساله؛ برای سال‌های نزدیک (۱۳۰۰ تا ۱۵۰۰) درست است."""
    return y % 33 in (1, 5, 9, 13, 17, 22, 26, 30)


def month_len(y: int, m: int) -> int:
    if m <= 6:
        return 31
    if m <= 11:
        return 30
    return 30 if is_leap(y) else 29


def check_date(dt) -> JDate:
    try:
        y, m, d = dt
    except (TypeError, ValueError):
        raise PlanError(f"تاریخ نامعتبر: {dt!r}")
    if not (1300 <= y <= 1500 and 1 <= m <= 12 and 1 <= d <= month_len(y, m)):
        raise PlanError(f"تاریخ نامعتبر: {y}/{m}/{d}")
    return (y, m, d)


def parse_date(value) -> JDate:
    if isinstance(value, (tuple, list)):
        return check_date(tuple(value))
    t = str(value).strip().translate(_DIGITS)
    m = re.fullmatch(r"(\d{4})[/\-.](\d{1,2})[/\-.](\d{1,2})", t)
    if not m:
        raise PlanError(f"تاریخ نامعتبر: {value!r}")
    return check_date(tuple(int(x) for x in m.groups()))


def fmt_date(dt: JDate) -> str:
    return f"{dt[0]:04d}/{dt[1]:02d}/{dt[2]:02d}"


def _add_months(y: int, m: int, k: int) -> tuple:
    z = y * 12 + (m - 1) + k
    return z // 12, z % 12 + 1


def _apply_calendar_rules(dt: JDate) -> tuple:
    """اسفند بعد از ۱۵ نباشد؛ فروردین قبل از ۱۵ نباشد. → (تاریخ نهایی، دلیل یا None)"""
    y, m, d = dt
    if m == ESFAND and d > ESFAND_MAX_DAY:
        return (y, m, ESFAND_MAX_DAY), "date_esfand"
    if m == FARVARDIN and d < FARVARDIN_MIN_DAY:
        return (y, m, FARVARDIN_MIN_DAY), "date_farvardin"
    return dt, None


# ---------------------------------------------------------------- مدل
@dataclass(frozen=True)
class Row:
    seq: int  # 0 = پیش‌پرداخت، 1..n = اقساط
    kind: str  # "prepay" | "installment"
    due: JDate
    amount: int  # ریال
    reasons: tuple = ()  # کدهای استثنا (EXC_LABELS)

    @property
    def exception(self) -> bool:
        return bool(self.reasons)


@dataclass
class Plan:
    total: int
    discount: int
    prepay: int
    normal_amount: int
    payment_ref: str | None = None
    rows: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    @property
    def payable(self) -> int:
        return self.total - self.discount

    @property
    def has_discount(self) -> bool:
        return self.discount > 0

    @property
    def installments(self) -> list:
        return [r for r in self.rows if r.kind == "installment"]

    @property
    def installments_total(self) -> int:
        return sum(r.amount for r in self.installments)


# ---------------------------------------------------------------- ساخت برنامه
def _need_int(name: str, v, *, minimum: int) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        raise PlanError(f"{name} باید عدد صحیح (ریال) باشد")
    if v < minimum:
        raise PlanError(f"{name} نباید کمتر از {minimum} باشد")
    return v


def build_plan(
    *,
    total: int,
    discount: int = 0,
    prepay: int = 0,
    prepay_date=None,
    payment_ref=None,
    contract_date=None,
    normal_amount: int = 0,
    installment_day=None,
) -> Plan:
    """
    prepay_date: تاریخ پیش‌پرداخت (اگر prepay>0 اجباری است).
    contract_date: وقتی prepay==0، مبنای محاسبه‌ی اولین قسط همین است (اگر داده نشود و
                   پیش‌پرداختی هم نباشد، خطا می‌دهد).
    اولین قسط همیشه «یک ماه بعد» از تاریخ مبنا (پیش‌پرداخت یا قرارداد) است.
    """
    total = _need_int("مبلغ کل", total, minimum=1)
    discount = _need_int("تخفیف", discount, minimum=0)
    prepay = _need_int("پیش‌پرداخت", prepay, minimum=0)
    if discount >= total:
        raise PlanError("تخفیف باید کمتر از مبلغ کل باشد")
    remaining = total - discount - prepay
    if remaining < 0:
        raise PlanError("پیش‌پرداخت بیشتر از مبلغ قابل پرداخت (کل − تخفیف) است")

    ref = parse_payment_ref(payment_ref) if payment_ref not in (None, "") else None

    rows: list = []
    warnings: list = []
    anchor = None
    if prepay > 0:
        if prepay_date is None:
            raise PlanError("برای پیش‌پرداخت تاریخ لازم است")
        anchor = parse_date(prepay_date)
        rows.append(Row(0, "prepay", anchor, prepay))
    elif contract_date is not None:
        anchor = parse_date(contract_date)

    plan = Plan(total, discount, prepay, normal_amount, ref, rows, warnings)
    if remaining == 0:  # همه در پیش‌پرداخت تسویه شده
        verify(plan)
        return plan

    if anchor is None:
        raise PlanError("برای محاسبه‌ی اولین قسط، تاریخ پیش‌پرداخت یا تاریخ قرارداد لازم است")
    day = parse_installment_day(installment_day)
    A = _need_int("مبلغ قسط", normal_amount, minimum=1)

    n = math.ceil(remaining / A)

    # --- مبلغ‌ها: یک قسط متفاوت
    odd = remaining - (n - 1) * A
    if odd <= 0:
        raise PlanError(
            f"قسط {fmt_rial(A)} برای {n} قسط زیاد است؛ مجموع {n - 1} قسط عادی از مانده ({fmt_rial(remaining)}) بیشتر می‌شود"
        )
    amounts = [A] * n
    amount_reason = None
    odd_idx = None
    if n > 1 and odd != A:
        if odd > A:
            amounts[0], amount_reason, odd_idx = odd, "amount_higher", 0
        else:
            amounts[-1], amount_reason, odd_idx = odd, "amount_lower", n - 1
        ratio = odd / A
        if ratio > ODD_MAX_RATIO:
            warnings.append(f"قسط متفاوت ({fmt_rial(odd)}) بیش از {ODD_MAX_RATIO:g} برابر قسط عادی است؛ مبلغ یا تعداد را بررسی کنید")
        elif ratio < ODD_MIN_RATIO:
            warnings.append(f"قسط متفاوت ({fmt_rial(odd)}) کمتر از {ODD_MIN_RATIO:g} قسط عادی است؛ مبلغ یا تعداد را بررسی کنید")
    elif n == 1:
        amounts[0] = remaining

    # --- تاریخ‌ها: اولین قسط یک ماه بعد از anchor، همان «روز پرداخت اقساط»، بعد ماه‌به‌ماه
    y0, m0 = _add_months(anchor[0], anchor[1], 1)
    for k in range(n):
        y, m = _add_months(y0, m0, k)
        raw = (y, m, day)  # چون 1<=day<=29، همیشه در هر ماهی معتبر است
        due, date_reason = _apply_calendar_rules(raw)
        reasons = []
        if amount_reason and k == odd_idx:
            reasons.append(amount_reason)
        if date_reason:
            reasons.append(date_reason)
        rows.append(Row(k + 1, "installment", due, amounts[k], tuple(reasons)))

    verify(plan)
    return plan


# ---------------------------------------------------------------- بازبینی مستقل
def verify(plan: Plan) -> None:
    """
    درستی برنامه را بدون تکیه بر منطق ساخت دوباره چک می‌کند.
    اگر کارشناس بعداً قسطی را دستی عوض کرد هم باید دوباره صدا زده شود.
    """
    errs: list = []
    inst = plan.installments
    pre = [r for r in plan.rows if r.kind == "prepay"]

    if not (plan.total > 0 and 0 <= plan.discount < plan.total and plan.prepay >= 0):
        errs.append("مبلغ کل/تخفیف/پیش‌پرداخت نامعتبر است")
    if any(not isinstance(r.amount, int) or isinstance(r.amount, bool) for r in plan.rows):
        errs.append("همه‌ی مبالغ باید عدد صحیح ریال باشند")
    if any(r.amount <= 0 for r in plan.rows):
        errs.append("مبلغ صفر یا منفی در برنامه هست")
    if sum(r.amount for r in pre) != plan.prepay or len(pre) > 1:
        errs.append("ردیف پیش‌پرداخت با مبلغ پیش‌پرداخت نمی‌خواند")
    expected = plan.total - plan.discount - plan.prepay
    if plan.installments_total != expected:
        errs.append(f"جمع اقساط ({plan.installments_total}) با مانده ({expected}) برابر نیست")
    if plan.prepay + plan.installments_total != plan.total - plan.discount:
        errs.append("پیش‌پرداخت + اقساط با (کل − تخفیف) برابر نیست")
    if plan.payment_ref is not None and (not plan.payment_ref.isdigit() or len(plan.payment_ref) not in (4, 6)):
        errs.append("شناسه‌ی پرداخت باید دقیقاً ۴ یا ۶ رقم باشد")

    for r in plan.rows:
        try:
            check_date(r.due)
        except PlanError as e:
            errs.append(str(e))
    dates = [r.due for r in inst]
    if any(b <= a for a, b in zip(dates, dates[1:])):
        errs.append("تاریخ اقساط باید صعودی و بدون تکرار باشد")
    if [r.seq for r in inst] != list(range(1, len(inst) + 1)):
        errs.append("شماره‌ی ردیف اقساط پیوسته نیست")
    for r in inst:
        y, m, d = r.due
        if d in (30, 31):
            errs.append(f"قسط {r.seq}: تاریخ در روز {d} است؛ روز ۳۰/۳۱ هرگز مجاز نیست")
        if m == ESFAND and d > ESFAND_MAX_DAY:
            errs.append(f"قسط {r.seq}: تاریخ اسفند بعد از {ESFAND_MAX_DAY}")
        if m == FARVARDIN and d < FARVARDIN_MIN_DAY:
            errs.append(f"قسط {r.seq}: تاریخ فروردین قبل از {FARVARDIN_MIN_DAY}")

    if len(inst) > 1 and plan.normal_amount:
        odd_rows = [r for r in inst if r.amount != plan.normal_amount]
        if len(odd_rows) > 1:
            errs.append("بیش از یک قسط با مبلغ متفاوت وجود دارد")
        for r in odd_rows:
            if r.amount > plan.normal_amount and r.seq != 1:
                errs.append("قسط بیشتر از عادی باید اول اقساط باشد")
            if r.amount < plan.normal_amount and r.seq != len(inst):
                errs.append("قسط کمتر از عادی باید آخر اقساط باشد")
            if not any(x.startswith("amount") for x in r.reasons):
                errs.append(f"قسط {r.seq} مبلغ متفاوت دارد ولی «استثنا» نشده")

    if errs:
        raise PlanError("؛ ".join(errs))


# ---------------------------------------------------------------- نمایش متنی (برای چشم)
def format_slip(plan: Plan) -> str:
    lines = [f"مبلغ کل: {fmt_rial(plan.total)} ریال"]
    if plan.has_discount:
        lines.append(f"تخفیف مدیریت: {fmt_rial(plan.discount)} ریال")
    lines.append(f"قابل پرداخت: {fmt_rial(plan.payable)} ریال")
    if plan.payment_ref:
        lines.append(f"شناسه‌ی پرداخت: {plan.payment_ref}")
    lines.append(f"{'#':>3}  {'نوع':<10} {'تاریخ':<11} {'مبلغ (ریال)':>16}  توضیح")
    for r in plan.rows:
        kind = "پیش‌پرداخت" if r.kind == "prepay" else "قسط"
        note = " / ".join(EXC_LABELS[x] for x in r.reasons)
        mark = "★ " if r.exception else "  "
        lines.append(f"{mark}{r.seq:>1}  {kind:<10} {fmt_date(r.due):<11} {fmt_rial(r.amount):>16}  {note}")
    lines += [f"⚠ {w}" for w in plan.warnings]
    return "\n".join(lines)


# ---------------------------------------------------------------- خودآزمایی
def _selftest() -> None:
    M = 1_000_000  # یک میلیون ریال

    def raises(fn, **kw):
        try:
            fn(**kw)
        except PlanError:
            return True
        return False

    # تقویم و ورودی‌ها
    assert month_len(1405, 12) == 29 and month_len(1403, 12) == 30 and month_len(1404, 12) == 29
    assert parse_date("۱۴۰۵/۰۲/۰۵") == (1405, 2, 5)
    assert parse_rial("30/000/000 ریال") == 30_000_000 and parse_rial("۳۰,۰۰۰,۰۰۰") == 30_000_000
    assert fmt_rial(30_000_000) == "30/000/000" and to_toman(30_000_000) == 3_000_000
    assert parse_payment_ref("412123") == "412123" and parse_payment_ref("1234") == "1234"
    assert raises(lambda **k: parse_payment_ref("12345"))  # نه ۴ نه ۶ رقم
    assert raises(lambda **k: parse_payment_ref("12a4"))
    assert parse_installment_day("15") == 15 and parse_installment_day(1) == 1 and parse_installment_day(29) == 29
    assert raises(lambda **k: parse_installment_day(30))
    assert raises(lambda **k: parse_installment_day(31))
    assert raises(lambda **k: parse_installment_day(0))

    # مثال اصلی خود کاربر: کل ۸۰۰، تخفیف ۱۰۰، پیش‌پرداخت ۱۰۰ در 1405/08/15، شناسه، قسط ۵۰، روز ۱۵
    p = build_plan(total=800 * M, discount=100 * M, prepay=100 * M, prepay_date="1405/08/15",
                    payment_ref="412123", normal_amount=50 * M, installment_day=15)
    assert p.payable == 700 * M and p.has_discount
    a = [r.amount for r in p.installments]
    assert len(a) == 12 and a == [50 * M] * 12 and sum(a) == 600 * M  # 600/50 دقیقاً ۱۲ قسط، بدون استثنا
    assert p.installments[0].due == (1405, 9, 15)  # یک ماه بعد از پیش‌پرداخت (آبان → آذر)
    assert [r.due for r in p.installments[:3]] == [(1405, 9, 15), (1405, 10, 15), (1405, 11, 15)]
    assert not any(r.exception for r in p.installments)
    assert p.payment_ref == "412123"

    # بدون تخفیف: has_discount باید False باشد (برای قانون چاپ)
    p2 = build_plan(total=100 * M, prepay=10 * M, prepay_date="1405/01/26", normal_amount=9 * M, installment_day=5)
    assert p2.discount == 0 and not p2.has_discount

    # قسط متفاوت بیشتر از عادی → اول اقساط
    p = build_plan(total=800 * M, discount=100 * M, prepay=50 * M, prepay_date="1405/01/26",
                    normal_amount=60 * M, installment_day=5)  # مانده=650 → ceil(650/60)=11 → آخر=650-10*60=50 (کمتر)
    a = [r.amount for r in p.installments]
    assert len(a) == 11 and a[:-1] == [60 * M] * 10 and a[-1] == 50 * M
    assert p.installments[-1].reasons == ("amount_lower",)

    p = build_plan(total=800 * M, discount=100 * M, prepay=50 * M, prepay_date="1405/01/26",
                    normal_amount=70 * M, installment_day=5)  # مانده=650 → ceil(650/70)=10 → آخر=650-9*70=20 (کمتر)
    a = [r.amount for r in p.installments]
    assert len(a) == 10 and a[-1] == 20 * M and a[:-1] == [70 * M] * 9
    assert p.installments[-1].reasons == ("amount_lower",)

    p = build_plan(total=800 * M, discount=100 * M, prepay=50 * M, prepay_date="1405/01/26",
                    normal_amount=55 * M, installment_day=5)  # مانده=650 → ceil(650/55)=12 → آخر=650-11*55=45 (کمتر)
    a = [r.amount for r in p.installments]
    assert len(a) == 12 and a[-1] == 45 * M and a[-1] < 55 * M
    assert "amount_lower" in p.installments[-1].reasons

    # نکته: چون تعداد اقساط همیشه ceil(مانده/قسط) است، ریاضیاتش تضمین می‌کند
    # ۰ < باقیمانده <= قسط عادی؛ یعنی در این جریان خودکار، قسط متفاوت هرگز از
    # عادی «بیشتر» نمی‌شود (فقط برابر یا کمتر). شاخه‌ی amount_higher برای حالتی
    # نگه داشته شده که بعداً تعداد اقساط دستی/متفاوت وارد شود.، ریاضیاتش تضمین می‌کند
    # ۰ < باقیمانده <= قسط عادی؛ یعنی در این جریان خودکار، قسط متفاوت هرگز از
    # عادی «بیشتر» نمی‌شود (فقط برابر یا کمتر). شاخه‌ی amount_higher برای حالتی
    # نگه داشته شده که بعداً تعداد اقساط دستی/متفاوت وارد شود.

    # تسویه‌ی کامل با پیش‌پرداخت (بدون قسط)
    p = build_plan(total=10 * M, prepay=10 * M, prepay_date="1405/01/26", normal_amount=0)
    assert p.installments == [] and p.prepay == 10 * M

    # یک قسط
    p = build_plan(total=10 * M, prepay=0, contract_date="1405/01/01", normal_amount=15 * M, installment_day=10)
    assert len(p.installments) == 1 and p.installments[0].amount == 10 * M and not p.installments[0].exception

    # قاعده‌ی اسفند/فروردین با روز ثابت
    p = build_plan(total=100 * M, prepay=0, contract_date="1405/09/01", normal_amount=20 * M, installment_day=25)
    d = {r.seq: (r.due, r.reasons) for r in p.installments}
    # اولین قسط یک ماه بعد از 1405/09 → 1405/10/25 ...
    assert d[1][0] == (1405, 10, 25) and d[1][1] == ()
    assert d[3][0] == (1405, 12, 15) and d[3][1] == ("date_esfand",)  # اسفند، 25>15 → اصلاح
    assert d[4][0] == (1406, 1, 25) and d[4][1] == ()  # فروردین، 25>=15، مشکلی ندارد

    p = build_plan(total=60 * M, prepay=0, contract_date="1405/10/01", normal_amount=20 * M, installment_day=5)
    d = {r.seq: (r.due, r.reasons) for r in p.installments}
    assert d[3][0] == (1406, 1, 15) and d[3][1] == ("date_farvardin",)  # فروردین، 5<15 → اصلاح به 15

    # خطاها
    assert raises(build_plan, total=800 * M, discount=900 * M, normal_amount=10 * M, installment_day=5)
    assert raises(build_plan, total=100 * M, prepay=200 * M, normal_amount=10 * M, installment_day=5)
    assert raises(build_plan, total=100 * M, prepay=10 * M, normal_amount=10 * M, installment_day=5)  # بدون تاریخ پیش‌پرداخت
    assert raises(build_plan, total=100 * M, prepay=0, normal_amount=10 * M, installment_day=5)  # نه پیش‌پرداخت نه تاریخ قرارداد
    assert raises(build_plan, total=100 * M, prepay=0, contract_date="1405/01/01", normal_amount=10 * M, installment_day=30)
    assert raises(build_plan, total=100 * M, prepay=0, contract_date="1405/01/01", normal_amount=10 * M, installment_day=31)
    assert raises(build_plan, total=100 * M, prepay=0, contract_date="1405/01/01", normal_amount=10 * M, installment_day=0)
    assert raises(build_plan, total=1.5 * M, prepay=0, contract_date="1405/01/01", normal_amount=M, installment_day=5)
    assert raises(build_plan, total=100 * M, prepay=0, contract_date="1405/01/01", normal_amount=10 * M,
                  installment_day=5, payment_ref="123")  # نه ۴ نه ۶ رقم

    # بازبین مستقل، دست‌کاری را می‌گیرد
    p = build_plan(total=100 * M, prepay=0, contract_date="1405/01/01", normal_amount=20 * M, installment_day=5)
    bad = Row(p.rows[1].seq, "installment", p.rows[1].due, p.rows[1].amount + 1)
    p.rows[1] = bad
    assert raises(verify, plan=p)
    bad2 = Row(p.rows[2].seq, "installment", (p.rows[2].due[0], p.rows[2].due[1], 30), p.rows[2].amount)
    p.rows[2] = bad2
    assert raises(verify, plan=p)

    print("همه‌ی خودآزمایی‌ها موفق بود ✔\n")
    print(format_slip(build_plan(total=800 * M, discount=100 * M, prepay=100 * M, prepay_date="1405/08/15",
                                  payment_ref="412123", normal_amount=50 * M, installment_day=15)))


if __name__ == "__main__":
    _selftest()

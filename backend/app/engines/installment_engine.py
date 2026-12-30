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
    "freeze_fill": "تکمیل مبلغ پیش از تنفس",  # D-175
    "after_freeze": "ادامه‌ی اقساط بعد از تنفس (جواب سنجش)",
}
INTERVAL_LABELS = {1: "هر ماه", 2: "یک ماه در میان (هر ۲ ماه)", 3: "دو ماه در میان (هر ۳ ماه)"}  # D-175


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
    title: str = ""  # D-118: عنوان پرداختِ پیش از اقساط (پیش‌پرداخت دوم، هزینه سنجش، …)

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
    interval: int = 1  # D-175: فاصله‌ی اقساط (ماه)
    freeze_amount: int | None = None  # D-175/D-187: جمع پرداختی پیش از تنفس
    resume: JDate | None = None  # D-175: ادامه‌ی اقساط بعد از تنفس از این تاریخ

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
    extra_prepays=(),
    first_offset: int = 1,
    interval: int = 1,
    freeze_amount: int | None = None,
    resume_date=None,
) -> Plan:
    """
    D-118: extra_prepays = [(مبلغ، تاریخ، عنوان), …] پرداخت‌های دیگر پیش از اقساط (پیش‌پرداخت دوم/سوم،
    هزینه سنجش، …)؛ همه از مانده کم می‌شوند و اولین قسط یک ماه بعد از «آخرین» پرداخت است.
    D-119: first_offset = اولین قسط چند ماه بعد از تاریخ مبنا (۰ = همان ماه، ۱ = ماه بعد [پیش‌فرض قبلی]، ۲، …).
    prepay_date: تاریخ پیش‌پرداخت (اگر prepay>0 اجباری است).
    contract_date: وقتی prepay==0، مبنای محاسبه‌ی اولین قسط همین است (اگر داده نشود و
                   پیش‌پرداختی هم نباشد، خطا می‌دهد).
    اولین قسط همیشه «یک ماه بعد» از تاریخ مبنا (پیش‌پرداخت یا قرارداد) است.
    D-175: interval = فاصله‌ی اقساط به ماه (۱ هر ماه، ۲ یک ماه در میان، ۳ دو ماه در میان).
    D-175: freeze_amount (تنفس ارشد) = جمع پیش‌پرداخت + اقساطی که پیش از تنفس پرداخت می‌شود؛ اگر پیش‌پرداخت کمتر است، اقساط
    عادی از ماه بعد تا رسیدن به همین جمع (آخری کسری) و بعد تنفس؛ بقیه‌ی اقساط از resume_date (روز پرداخت اقساط، از همان تاریخ
    به بعد) ادامه پیدا می‌کند.
    """
    if isinstance(interval, bool) or interval not in INTERVAL_LABELS:
        raise PlanError("فاصله‌ی اقساط باید هر ماه، یک ماه در میان یا دو ماه در میان باشد")
    total = _need_int("مبلغ کل", total, minimum=1)
    discount = _need_int("تخفیف", discount, minimum=0)
    prepay = _need_int("پیش‌پرداخت", prepay, minimum=0)
    extras = []
    for i, item in enumerate(extra_prepays or (), 1):
        amount, date, title = (tuple(item) + ("",))[:3]
        amount = _need_int(f"مبلغ پرداخت {title or i}", amount, minimum=1)
        if date in (None, ""):
            raise PlanError(f"برای «{title or 'پرداخت ' + str(i)}» تاریخ لازم است")
        extras.append((amount, parse_date(date), str(title or "پرداخت").strip()[:40]))
    first_prepay = prepay
    prepay += sum(a for a, _, _ in extras)
    if discount > total:  # D-203: تخفیف برابر کل (رایگان) مجاز است
        raise PlanError("تخفیف نمی‌تواند بیشتر از مبلغ کل باشد")
    remaining = total - discount - prepay
    if remaining < 0:
        raise PlanError("پیش‌پرداخت بیشتر از مبلغ قابل پرداخت (کل − تخفیف) است")

    ref = parse_payment_ref(payment_ref) if payment_ref not in (None, "") else None

    rows: list = []
    warnings: list = []
    anchor = None
    if first_prepay > 0:
        if prepay_date is None:
            raise PlanError("برای پیش‌پرداخت تاریخ لازم است")
        anchor = parse_date(prepay_date)
        rows.append(Row(0, "prepay", anchor, first_prepay, (), "پیش‌پرداخت" if extras else ""))
    for k, (amount, due, title) in enumerate(extras, 1):
        rows.append(Row(-k, "prepay", due, amount, (), title))  # seqهای منفی: یکتا و جدا از اقساط
        anchor = due if anchor is None or due > anchor else anchor
    if anchor is None and contract_date is not None:
        anchor = parse_date(contract_date)

    freeze = None
    resume = None
    if freeze_amount not in (None, 0):
        freeze = _need_int("مبلغ پیش از تنفس", freeze_amount, minimum=1)
        if freeze >= total - discount:
            raise PlanError("مبلغ پیش از تنفس باید کمتر از مبلغ قابل پرداخت قرارداد باشد")
        if resume_date in (None, ""):
            raise PlanError("برای تنفس، تاریخ ادامه‌ی اقساط (بعد از جواب سنجش) لازم است")
        resume = parse_date(resume_date)

    plan = Plan(total, discount, prepay, normal_amount, ref, rows, warnings, interval, freeze, resume)
    if remaining == 0:  # همه در پیش‌پرداخت تسویه شده
        verify(plan)
        return plan

    if anchor is None:
        raise PlanError("برای محاسبه‌ی اولین قسط، تاریخ پیش‌پرداخت یا تاریخ قرارداد لازم است")
    day = parse_installment_day(installment_day)
    A = _need_int("مبلغ قسط", normal_amount, minimum=1)

    if isinstance(first_offset, bool) or not isinstance(first_offset, int) or not 0 <= first_offset <= 12:
        raise PlanError("شروع اقساط باید بین همین ماه تا ۱۲ ماه بعد باشد")

    def split(amount_total: int):
        """مبلغ‌ها با یک قسط متفاوت (بیشتر ← اول، کمتر ← آخر) — همان قاعده‌ی قبلی."""
        n = math.ceil(amount_total / A)
        odd = amount_total - (n - 1) * A
        if odd <= 0:
            raise PlanError(
                f"قسط {fmt_rial(A)} برای {n} قسط زیاد است؛ مجموع {n - 1} قسط عادی از مانده ({fmt_rial(amount_total)}) بیشتر می‌شود"
            )
        amounts = [A] * n
        reason, idx = None, None
        if n > 1 and odd != A:
            if odd > A:
                amounts[0], reason, idx = odd, "amount_higher", 0
            else:
                amounts[-1], reason, idx = odd, "amount_lower", n - 1
            ratio = odd / A
            if ratio > ODD_MAX_RATIO:
                warnings.append(f"قسط متفاوت ({fmt_rial(odd)}) بیش از {ODD_MAX_RATIO:g} برابر قسط عادی است؛ مبلغ یا تعداد را بررسی کنید")
            elif ratio < ODD_MIN_RATIO:
                warnings.append(f"قسط متفاوت ({fmt_rial(odd)}) کمتر از {ODD_MIN_RATIO:g} قسط عادی است؛ مبلغ یا تعداد را بررسی کنید")
        elif n == 1:
            amounts[0] = amount_total
        return amounts, reason, idx

    def add_rows(amounts, y0, m0, extra=lambda k: ()):
        for k, amount in enumerate(amounts):
            y, m = _add_months(y0, m0, k * interval)
            due, date_reason = _apply_calendar_rules((y, m, day))  # چون 1<=day<=29، همیشه در هر ماهی معتبر است
            rows.append(Row(len([r for r in rows if r.kind == "installment"]) + 1, "installment", due, amount,
                            tuple(extra(k)) + ((date_reason,) if date_reason else ())))

    # اولین قسط first_offset ماه بعد از anchor (پیش‌فرض یک ماه)، همان «روز پرداخت اقساط»، بعد هر interval ماه
    y0, m0 = _add_months(anchor[0], anchor[1], first_offset)
    if freeze is None:
        amounts, reason, idx = split(remaining)
        add_rows(amounts, y0, m0, lambda k: (reason,) if reason and k == idx else ())
    else:
        before = max(0, freeze - prepay)  # از اقساط، پیش از تنفس
        if before:
            k1 = math.ceil(before / A)
            pre = [A] * (k1 - 1) + [before - (k1 - 1) * A]
            add_rows(pre, y0, m0, lambda k: ("freeze_fill",) if k == k1 - 1 and pre[-1] != A else ())
        last_before = rows[-1].due if rows else anchor
        ry, rm = resume[0], resume[1]
        if resume[2] > day:  # اولین «روز پرداخت اقساط» از تاریخ ادامه به بعد
            ry, rm = _add_months(ry, rm, 1)
        if (ry, rm, day) <= last_before:
            raise PlanError(f"تاریخ ادامه‌ی اقساط باید بعد از آخرین پرداخت پیش از تنفس ({fmt_date(last_before)}) باشد")
        amounts, reason, idx = split(remaining - before)
        add_rows(amounts, ry, rm, lambda k: (("after_freeze",) if k == 0 else ()) + ((reason,) if reason and k == idx else ()))
        warnings.append(f"تنفس: پس از پرداخت {fmt_rial(freeze)} ریال (تا {fmt_date(last_before)})، اقساط از "
                        f"{fmt_date(next(r.due for r in rows if 'after_freeze' in r.reasons))} ادامه پیدا می‌کند")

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

    if not (plan.total > 0 and 0 <= plan.discount <= plan.total and plan.prepay >= 0):
        errs.append("مبلغ کل/تخفیف/پیش‌پرداخت نامعتبر است")
    if any(not isinstance(r.amount, int) or isinstance(r.amount, bool) for r in plan.rows):
        errs.append("همه‌ی مبالغ باید عدد صحیح ریال باشند")
    if any(r.amount <= 0 for r in plan.rows):
        errs.append("مبلغ صفر یا منفی در برنامه هست")
    if sum(r.amount for r in pre) != plan.prepay or len({r.seq for r in pre}) != len(pre):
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

    interval = getattr(plan, "interval", 1) or 1
    freeze = getattr(plan, "freeze_amount", None)
    post = [r for r in inst if "after_freeze" in r.reasons]
    first_main = post[0].seq if post else 1  # اولین قسطِ گروهی که قسط «بیشتر» می‌تواند در آن باشد
    if freeze:
        if len(post) != 1:
            errs.append("در تنفس باید دقیقاً یک قسط «ادامه بعد از تنفس» باشد")
        else:
            before_rows = [r for r in inst if r.seq < post[0].seq]
            paid_before = plan.prepay + sum(r.amount for r in before_rows)
            if paid_before != max(freeze, plan.prepay):
                errs.append(f"جمع پرداختی پیش از تنفس ({paid_before}) با مبلغ تنفس ({freeze}) برابر نیست")
            fills = [r for r in inst if "freeze_fill" in r.reasons]
            if fills and (len(fills) > 1 or fills[0].seq != post[0].seq - 1):
                errs.append("قسط تکمیلیِ پیش از تنفس باید آخرین قسط پیش از تنفس باشد")
            if getattr(plan, "resume", None) and post[0].due < plan.resume and post[0].due[:2] != plan.resume[:2]:
                errs.append("قسط ادامه پیش از تاریخ ادامه‌ی اقساط است")
    elif post or any("freeze_fill" in r.reasons for r in inst):
        errs.append("قسط تنفس بدون تنفس")
    for a, b in zip(inst, inst[1:]):  # فاصله‌ی ماه‌ها (جز پرش تنفس)
        if "after_freeze" in b.reasons:
            continue
        if (b.due[0] * 12 + b.due[1]) - (a.due[0] * 12 + a.due[1]) != interval:
            errs.append(f"فاصله‌ی قسط {a.seq} و {b.seq} با «{INTERVAL_LABELS.get(interval, interval)}» نمی‌خواند")
            break

    if len(inst) > 1 and plan.normal_amount:
        odd_rows = [r for r in inst if r.amount != plan.normal_amount and "freeze_fill" not in r.reasons]
        if len(odd_rows) > 1:
            errs.append("بیش از یک قسط با مبلغ متفاوت وجود دارد")
        for r in odd_rows:
            if r.amount > plan.normal_amount and r.seq != first_main:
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

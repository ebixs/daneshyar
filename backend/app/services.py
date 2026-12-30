"""
لایه‌ی سرویس: اینجا موتورهای تست‌شده‌ی (code_engine.py، installment_engine.py) به
مدل‌های دیتابیس وصل می‌شوند. منطق محاسباتی اینجا تکرار نمی‌شود — فقط فراخوانی و
ذخیره.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import models
from .engines import code_engine, installment_engine

# ایران از ۱۴۰۱ ساعت تابستانی ندارد، پس منطقه‌ی زمانی تهران یک آفست ثابت +۰۳:۳۰ است
# (بدون نیاز به tzdata روی ویندوز). SQLite تاریخ‌ها را بدون منطقه‌ی زمانی برمی‌گرداند؛
# هر datetime بدون tzinfo اینجا «به وقت تهران» فرض می‌شود.
TEHRAN_TZ = timezone(timedelta(hours=3, minutes=30))


def now_tehran() -> datetime:
    return datetime.now(TEHRAN_TZ)


def gregorian_to_jalali(gy: int, gm: int, gd: int) -> tuple[int, int, int]:
    """تبدیل استاندارد میلادی → شمسی (بدون کتابخانه‌ی جانبی)."""
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    if gy > 1600:
        jy, gy = 979, gy - 1600
    else:
        jy, gy = 0, gy - 621
    gy2 = gy + 1 if gm > 2 else gy
    days = 365 * gy + (gy2 + 3) // 4 - (gy2 + 99) // 100 + (gy2 + 399) // 400 - 80 + gd + g_d_m[gm - 1]
    jy += 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        return jy, 1 + days // 31, 1 + days % 31
    return jy, 7 + (days - 186) // 30, 1 + (days - 186) % 30


def jalali_to_gregorian(jy: int, jm: int, jd: int) -> tuple[int, int, int]:
    """تبدیل شمسی → میلادی (الگوریتم استاندارد)."""
    jy += 1595
    days = -355668 + 365 * jy + (jy // 33) * 8 + ((jy % 33) + 3) // 4 + jd + ((jm - 1) * 31 if jm < 7 else (jm - 7) * 30 + 186)
    gy = 400 * (days // 146097)
    days %= 146097
    if days > 36524:
        days -= 1
        gy += 100 * (days // 36524)
        days %= 36524
        if days >= 365:
            days += 1
    gy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        gy += (days - 1) // 365
        days = (days - 1) % 365
    gd = days + 1
    leap = (gy % 4 == 0 and gy % 100 != 0) or gy % 400 == 0
    for gm, ml in enumerate([31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31], 1):
        if gd <= ml:
            return gy, gm, gd
        gd -= ml
    return gy, 12, 31


def to_jalali_str(dt: datetime) -> str:
    y, m, d = gregorian_to_jalali(dt.year, dt.month, dt.day)
    return f"{y:04d}/{m:02d}/{d:02d}"


def today_jalali() -> tuple[int, int, int]:
    """امروز به تقویم شمسی و ساعت تهران (D-45، D-76)."""
    now = now_tehran()
    return gregorian_to_jalali(now.year, now.month, now.day)


def today_jalali_str() -> str:
    y, m, d = today_jalali()
    return f"{y:04d}/{m:02d}/{d:02d}"


def from_utc(dt):
    """D-113: زمان‌هایی که دیتابیس خودش ثبت می‌کند (server_default now / datetime.now(utc)) UTC هستند؛
    برای نمایش به ساعت تهران. (as_tehran برای زمان‌هایی است که از اول به ساعت تهران ذخیره شده‌اند.)"""
    if dt is None:
        return None
    return (dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt).astimezone(TEHRAN_TZ)


def as_tehran(dt: datetime) -> datetime:
    """datetime ذخیره‌شده (معمولاً بدون tzinfo) را aware و به وقت تهران می‌کند."""
    return dt.replace(tzinfo=TEHRAN_TZ) if dt.tzinfo is None else dt.astimezone(TEHRAN_TZ)



# ---------------------------------------------------------------- اختصاص کد (مرحله‌ی ۴ WORKFLOW.md)

def previous_codes_all(db: Session, exclude_case_id: int | None = None) -> dict:
    """D-211: همه‌ی «کدهای قبلی» پرونده‌ها ← {کد: پرونده}. این کدها رزروند و به کس دیگری داده نمی‌شوند؛
    فقط اگر دستی از «کدهای قبلی» پاک شوند آزاد می‌شوند."""
    out = {}
    for c in db.query(models.Case).filter(models.Case.previous_codes.is_not(None)):
        if c.id == exclude_case_id:
            continue
        for code in (c.previous_codes or []):
            if code:
                out.setdefault(str(code), c)
    return out


def allocate_code_for_case(db: Session, case: models.Case, year: int, entry: str | None) -> str:
    """
    کد را رزرو و در case.institute_code یا case.agency_code می‌نویسد.
    فراخواننده مسئول است این تابع را داخل یک تراکنش با قفل مناسب صدا بزند
    (مثلاً SELECT ... FOR UPDATE روی جدولی که شمارنده را نگه می‌دارد) تا دو
    کارشناس هم‌زمان یک شماره نگیرند؛ این‌جا فقط منطق محاسبه‌ی عدد بعدی است.
    """
    reserved = previous_codes_all(db)  # D-211: کدهای قبلی پرونده‌ها دوباره صادر نمی‌شوند
    if case.agency_id is not None:
        existing = db.scalars(
            select(models.Case.agency_code).where(
                models.Case.agency_id == case.agency_id,
                models.Case.agency_code.is_not(None),
            )
        ).all()
        agency = db.get(models.Agency, case.agency_id)
        code = code_engine.allocate_agency(existing, year, agency.code, case.level, reserved)
        case.agency_code = str(code)
    else:
        if entry is None:
            raise ValueError("برای کد موسسه، کد ورودی (مهر/بهمن) لازم است")
        existing = db.scalars(
            select(models.Case.institute_code).where(models.Case.institute_code.is_not(None))
        ).all()
        code = code_engine.allocate_institute(existing, year, entry, case.level, reserved)
        case.institute_code = str(code)

    db.flush()
    return str(code)


# ---------------------------------------------------------------- قرارداد + اقساط (مرحله‌ی ۶ WORKFLOW.md)

def build_contract_with_plan(db: Session, case: models.Case, req, contract_no: str) -> models.Contract:
    """
    req: schemas.BuildPaymentPlanRequest
    از installment_engine.build_plan استفاده می‌کند و verify() را صدا می‌زند؛
    اگر نامعتبر بود، installment_engine.PlanError بالا می‌رود (کالر باید به 422 تبدیلش کند).
    """
    plan = installment_engine.build_plan(
        total=req.total_amount,
        discount=req.discount,
        prepay=req.prepay_amount,
        prepay_date=req.prepay_date,
        payment_ref=req.payment_ref,
        contract_date=req.contract_date,
        normal_amount=req.normal_installment or 0,
        installment_day=req.installment_day,
        extra_prepays=[(x.amount, x.date, x.title) for x in req.extra_payments if not x.separate],
        first_offset=req.first_offset,
        interval=req.interval_months,
        freeze_amount=req.freeze_amount,
        resume_date=req.resume_date,
    )
    installment_engine.verify(plan)  # بازبینی دوم و مستقل، طبق D-29

    contract = models.Contract(
        case_id=case.id,
        contract_type=req.contract_type,
        contract_no=contract_no,
        contract_date=req.contract_date,
        total_amount=plan.total,
        discount=plan.discount,
        prepay_amount=plan.prepay,
        prepay_date=req.prepay_date if req.prepay_amount > 0 else next((x.date for x in req.extra_payments if not x.separate), None),
        payment_ref=plan.payment_ref,
        normal_installment=req.normal_installment,
        installment_day=req.installment_day,
        extra_payments=[x.model_dump() for x in req.extra_payments] or None,
        first_offset=req.first_offset,
        interval_months=req.interval_months if req.interval_months != 1 else None,
        freeze_amount=req.freeze_amount,
        resume_date=req.resume_date if req.freeze_amount else None,
    )
    db.add(contract)
    db.flush()  # تا contract.id ساخته شود

    for row in plan.rows:
        db.add(
            models.PaymentPlanRow(
                contract_id=contract.id,
                seq=row.seq,
                kind=row.kind,
                title=row.title or None,
                due_date=installment_engine.fmt_date(row.due),
                amount=row.amount,
                is_exception=row.exception,
                exception_reasons=list(row.reasons) or None,
            )
        )
    db.flush()
    return contract


def derive_contract_no(case: models.Case) -> str:
    """
    شماره‌ی بالای قرارداد، همیشه مشتق از کد و هرگز دستی (D-11):
      مؤسسه   (D-11): شمارنده/مقطع/ورودی/سال      مثل 001/03/01/1405
      نمایندگی (D-74): شمارنده/مقطع/نمایندگی/سال۳رقمی  مثل 001/02/02/405
    """
    if case.institute_code:
        c = code_engine.parse(case.institute_code)
        return f"{c.counter:03d}/{c.level}/{c.entry}/{c.year}"
    if case.agency_code:
        c = code_engine.parse(case.agency_code)
        return f"{c.counter:03d}/{c.level}/{c.agency}/{c.year % 1000:03d}"
    raise ValueError("پرونده هنوز کد ندارد؛ اول کد موسسه صادر کنید")


# ---------------------------------------------------------------- سنجش: نقص‌بودن و آلارم ۴۲ ساعته

REQUIRED_SANJESH_FIELDS = (
    "full_name",
    "national_id",
    "phone",
    "level",  # برای ارشد لازم نیست (D-56)
    "majors",
    "education_system",
    "advisor_id",
    "registration_status",
)


def sanjesh_entry_is_complete(entry: models.SanjeshEntry, period: models.SanjeshPeriod) -> bool:
    """SANJESH.md بخش ۳: نبودِ هرکدام یعنی ناقص."""
    if not (entry.full_name and entry.national_id and entry.phone and entry.advisor_id):
        return False
    if period.season != "سالانه_ارشد" and not entry.level:
        return False
    # «ندارد» یعنی ستون دانشگاه (نظام) هنوز پر نشده؛ پس ردیف ناقص است (D-47)
    if not entry.majors or not entry.education_system or entry.education_system == "ندارد":
        return False
    if entry.education_system == "هردو" and not entry.majors_ak:  # D-143
        return False
    # کد موسسه: طبق توضیح کاربر، نبودش ایرادی نیست چون خودکار «کد موسسه ندارد» درج می‌شود؛
    # پس شرط کامل‌بودن نیست.
    hours_to_results = None
    if period.results_announce_at:
        hours_to_results = (as_tehran(period.results_announce_at) - now_tehran()).total_seconds() / 3600
    if hours_to_results is not None and hours_to_results <= 42:
        if missing_sanjesh_numbers(entry):
            return False
    return True


# ---------------------------------------------------------------- فهرست مدارک (D-75)

DEFAULT_DOCUMENT_TYPES = (
    # (نام، مقاطع یا None برای همه، جنسیت یا None)؛ فقط اولین بار که جدول خالی است
    # ساخته می‌شوند و بعد از داخل سامانه قابل ویرایش/غیرفعال‌کردن‌اند.
    ("عکس پرسنلی", None, None),
    ("کارت ملی", None, None),
    ("شناسنامه", None, None),
    ("مدرک تحصیلی", None, None),
    ("ریز نمرات", None, None),
    ("پایان خدمت / معافیت", None, "مرد"),
)

# D-139: دانش‌آموز دیپلم و مهارت مدارک پدر و مادر را هم لازم دارد
SCHOOL_DOCUMENT_TYPES = ("شناسنامه پدر", "کارت ملی پدر", "شناسنامه مادر", "کارت ملی مادر")
SCHOOL_LEVELS = ("01", "07")
SCHOOLS_NAME = "مدارس"


def contract_final_level(case) -> str:
    """D-148: مقطع آخر قرارداد: «کاردانی، کارشناسی» (۰۵) ← کارشناسی (۰۳)؛ بقیه همان مقطع پرونده.
    D-149: ۰۵ که در پیوسته پذیرفته شد ← پیوسته (۰۶) مقطع آخر است."""
    if case.level == "05":
        return "06" if any(sp.level == "06" for sp in case.service_periods) else "03"
    return case.level


DEGREE_NAME = {"01": "دیپلم", "07": "مهارت", "02": "کاردانی", "03": "کارشناسی", "06": "کارشناسی", "04": "کارشناسی ارشد"}


def record_degree(db: Session, case, sp, date: str | None = None) -> None:
    """D-149: هر فارغ‌التحصیلی پیش ما «آخرین مدرک تحصیلی» شخص را به‌روز می‌کند (مقطع، رشته، دانشگاه/مدرسه، تاریخ)
    تا فرم ثبت‌نامِ قرارداد بعدی (کاردانی بعد از دیپلم، ارشد بعد از کارشناسی…) درست پر شود."""
    from sqlalchemy.orm.attributes import flag_modified
    person = case.person
    if person is None or sp is None:
        return
    info = dict(person.education_info or {})
    info.update({"last_degree": DEGREE_NAME.get(sp.level, sp.level), "last_major": sp.major or info.get("last_major"),
                 "last_place": sp.accepted_university or None, "last_date": date or today_jalali_str(),
                 "last_code": case.institute_code or case.agency_code or None})
    if sp.level == "01" and sp.major and not info.get("diploma_field"):
        info["diploma_field"] = sp.major
    from .engines import edu_engine as _ee  # D-204: همان مدرک (کاردانی/کارشناسی/دیپلم) هم پر شود
    info = _ee.fill_from_graduation(info, sp.level, sp.major, sp.accepted_university, date or today_jalali_str())
    person.education_info = {k: v for k, v in info.items() if v not in (None, "")}
    flag_modified(person, "education_info")
    log_action(db, user_id=None, entity_type="people", entity_id=person.id, action="PERSON_UPDATED",
               detail={"last_degree": info["last_degree"], "from_case": case.id})


def is_final_period(case, sp) -> bool:
    """D-148: این دوره‌ی خدمت آخرین مرحله‌ی قرارداد است؟ (فارغ‌التحصیلی‌اش = پایان کل پرونده)"""
    return sp.level == contract_final_level(case)


def migrate_finished_cases(db: Session) -> int:
    """D-148 (هر بار در شروع، بی‌خطر): پرونده‌ی «فعال» که دوره‌ی آخر قرارداد فارغ‌التحصیل شده و دوره‌ی خدمتِ بازی
    ندارد، به فارغ‌التحصیل‌ها می‌رود (مثل وقتی که وضعیت دوره دستی «فارغ‌التحصیل» شده بود و پرونده فعال مانده بود)."""
    from .routers.lifecycle import graduate_whole_case
    n = 0
    for case in db.query(models.Case).filter_by(status="ACTIVE"):
        sps = list(case.service_periods)
        if not sps or any(sp.status == "خدمات" for sp in sps):
            continue
        if any(sp.status == "فارغ‌التحصیل" and is_final_period(case, sp) for sp in sps):
            graduate_whole_case(db, case, note="D-148: دوره‌ی آخر قرارداد فارغ‌التحصیل بود و پرونده فعال مانده بود")
            n += 1
    if n:
        db.commit()
    return n


def copy_documents_from_previous(db: Session, case) -> int:
    """D-148 → D-168: پرونده‌ی ادامه‌ی تحصیل مدارک «شخصی» (کارت ملی، شناسنامه، عکس، …) را از پرونده‌های قبلیِ همین
    شخص می‌گیرد؛ فایل کپی نمی‌شود و به همان فایل وصل می‌شود. مدرک تحصیلی و ریز نمرات مال هر پرونده‌اند و ناقص می‌مانند
    (برای ارشد مدرک کارشناسی لازم است، نه مدرک قبلی). پرونده‌ی قبلی دست نمی‌خورد. commit با صدازننده است."""
    personal = {n for (n,) in db.query(models.DocumentType.name).filter(models.DocumentType.personal.is_(True))}
    got = []
    for d in db.query(models.Document).filter_by(case_id=case.id, status="MISSING"):
        if d.doc_type not in personal:
            continue
        rows, _ = _sibling_docs(db, d)
        best = max((r for r in rows if _has_content(r)), key=_doc_rank, default=None)
        if best is not None and _copy_doc(best, d):
            got.append(d.doc_type)
    if got:
        log_action(db, user_id=None, entity_type="cases", entity_id=case.id, action="DOCS_SHARED",
                   detail={"count": len(got), "types": got})
    return len(got)


def migrate_school_documents(db: Session) -> int:
    """D-139 (هر بار در شروع، بی‌خطر): نوع‌های مدرک پدر و مادر برای دیپلم و مهارت اگر هنوز تعریف نشده‌اند ساخته
    می‌شوند (اگر مدیر بعداً غیرفعالشان کند، دوباره فعال نمی‌شوند)، و چک‌لیست پرونده‌های دیپلم و مهارت کامل می‌شود."""
    have = {t.name for t in db.query(models.DocumentType)}
    last = db.query(func.max(models.DocumentType.sort_order)).scalar() or 0
    added = 0
    for name in SCHOOL_DOCUMENT_TYPES:
        if name not in have:
            last += 1
            db.add(models.DocumentType(name=name, levels=list(SCHOOL_LEVELS), gender=None, sort_order=last))
            added += 1
    db.flush()
    if added:
        for case in db.query(models.Case).filter(models.Case.level.in_(SCHOOL_LEVELS)):
            ensure_document_checklist(db, case)
    db.commit()
    return added


def ensure_schools_row(db: Session) -> models.University:
    """D-139: ردیف ثابت «مدارس» در تنظیمات ← دانشگاه‌ها (کارشناس ستادیِ دیپلم و مهارت). در انتخاب دانشگاه نمی‌آید."""
    row = db.query(models.University).filter(models.University.is_schools.is_(True)).first()
    if row is None:
        row = next((u for u in db.query(models.University) if uni_key(u.name) == uni_key(SCHOOLS_NAME)), None)
        if row is None:
            row = models.University(name=SCHOOLS_NAME, active=True)
            db.add(row)
        row.is_schools = True
        db.commit()
    return row


def clean_responsibles(level: str, data: dict) -> None:
    """D-139: مسئول دروس عمومی فقط برای دیپلم (۰۱)؛ مسئول مهارت برای دیپلم و مهارت (۰۷)؛ مقطع‌های دیگر هیچ‌کدام."""
    for k in ("general_courses_responsible", "skill_responsible"):
        if k in data:
            data[k] = " ".join((data[k] or "").split()) or None
    if level != "01" and "general_courses_responsible" in data:
        data["general_courses_responsible"] = None
    if level not in SCHOOL_LEVELS and "skill_responsible" in data:
        data["skill_responsible"] = None


def seed_document_types(db: Session) -> None:
    if db.query(models.DocumentType).first() is not None:
        return
    for i, (name, levels, gender) in enumerate(DEFAULT_DOCUMENT_TYPES, 1):
        db.add(models.DocumentType(name=name, levels=levels, gender=gender, sort_order=i))
    db.commit()


def drop_gender_mismatch_docs(db: Session, case: models.Case) -> int:
    """D-130: مدرکی که مخصوص جنسیت دیگری است (مثل «پایان خدمت / معافیت» برای خانم‌ها) و فایلی ندارد
    از چک‌لیست برداشته می‌شود تا «ناقص» حساب نشود. ردیفی که فایل دارد دست نمی‌خورد."""
    gender = case.person.gender if case.person else None
    if not gender:
        return 0
    other = {t.name for t in db.query(models.DocumentType).filter(models.DocumentType.gender.isnot(None),
                                                                     models.DocumentType.gender != gender)}
    n = 0
    for d in db.query(models.Document).filter_by(case_id=case.id):
        if d.doc_type in other and not d.file_path and not d.pages:
            db.delete(d)
            n += 1
    if n:
        db.flush()
    return n


def migrate_gender_docs(db: Session) -> int:
    """D-130 (یک‌بار در شروع): پاک کردن «پایان خدمت / معافیت»ِ بدون فایل از پرونده‌های خانم‌ها."""
    n = 0
    for case in db.query(models.Case).join(models.Person).filter(models.Person.gender.isnot(None)):
        n += drop_gender_mismatch_docs(db, case)
    db.commit()
    return n


def ensure_document_checklist(db: Session, case: models.Case) -> int:
    """
    برای هر نوع مدرکِ فعال که به مقطع (و جنسیت) این پرونده می‌خورد و هنوز ردیفی
    ندارد، یک ردیف MISSING می‌سازد. تعداد ردیف‌های تازه را برمی‌گرداند.
    """
    gender = case.person.gender if case.person else None
    drop_gender_mismatch_docs(db, case)
    existing = {d.doc_type for d in db.query(models.Document).filter_by(case_id=case.id)}
    added = 0
    for t in db.query(models.DocumentType).filter_by(active=True).order_by(models.DocumentType.sort_order):
        if t.levels and case.level not in t.levels:
            continue
        if t.gender and gender and t.gender != gender:
            continue
        if t.name in existing:
            continue
        db.add(models.Document(case_id=case.id, doc_type=t.name, status="MISSING"))
        added += 1
    db.flush()
    return added


# ---------------------------------------------------------------- D-168: مدارک شخصی مال «نفر» است، نه پرونده
# هر پرونده ردیف مدارک خودش را دارد (گزارش‌ها، کسری مدارک و اکسل همان‌طور کار می‌کنند)، ولی ردیف‌های مدرک شخصیِ
# پرونده‌های یک نفر (یک کد ملی) به یک فایل اشاره می‌کنند: فایل کپی نمی‌شود و در پوشه‌ی پرونده‌ای که در آن بارگذاری شده می‌ماند.
# - هر تغییر (بارگذاری، تأیید، رد، حذف فایل) روی یک ردیف ← همان‌جا روی همین مدرک در بقیه‌ی پرونده‌های نفر.
# - ردیف «ناقص» تازه (پرونده‌ی تازه، ارشد بعد از کارشناسی، …) ← از بهترین نسخه‌ی پرونده‌های قبلی پر می‌شود.
# مدرک تحصیلی، ریز نمرات، قرارداد و مدارک سنجش مال همان پرونده‌اند و مشترک نمی‌شوند.
PERSONAL_DOC_TYPES = ("عکس پرسنلی", "کارت ملی", "شناسنامه", "پایان خدمت / معافیت", *SCHOOL_DOCUMENT_TYPES)
_SHARED_FIELDS = ("status", "file_path", "pages", "uploaded_at", "uploaded_by")


def migrate_personal_doc_types(db: Session) -> int:
    """نوع‌هایی که هنوز «شخصی/پرونده» تعیین نشده‌اند: مدارک هویتی شخصی، بقیه مال پرونده. انتخاب مدیر بعداً دست نمی‌خورد."""
    n = 0
    for t in db.query(models.DocumentType).filter(models.DocumentType.personal.is_(None)):
        t.personal = t.name in PERSONAL_DOC_TYPES
        n += 1
    if n:
        db.commit()
    return n


def _has_content(d) -> bool:
    return bool(d.file_path or d.pages) or d.status == "VERIFIED"  # «دارد» اکسل بایگانی بی‌فایل هم VERIFIED است


def _doc_rank(d) -> tuple:
    ts = d.uploaded_at.timestamp() if d.uploaded_at else 0
    return (d.status == "VERIFIED", bool(d.file_path or d.pages), ts, d.id or 0)


def _copy_doc(src, dst) -> bool:
    changed = False
    for f in _SHARED_FIELDS:
        v = getattr(src, f)
        if f == "pages" and v is not None:
            v = dict(v)
        if getattr(dst, f) != v:
            setattr(dst, f, v)
            changed = True
    return changed


def _doc_applies(t, case) -> bool:
    if t.levels and case.level not in t.levels:
        return False
    gender = case.person.gender if case.person else None
    return not (t.gender and gender and t.gender != gender)


def _sibling_docs(db: Session, doc) -> tuple[list, list]:
    """ردیف‌های همین نوع مدرک در بقیه‌ی پرونده‌های همین نفر، و پرونده‌هایی از او که این ردیف را ندارند."""
    case = db.get(models.Case, doc.case_id)
    if case is None or case.person_id is None:
        return [], []
    others = [k for k in db.query(models.Case).filter(models.Case.person_id == case.person_id, models.Case.id != case.id)]
    if not others:
        return [], []
    rows = (db.query(models.Document)
            .filter(models.Document.case_id.in_([k.id for k in others]), models.Document.doc_type == doc.doc_type).all())
    have = {d.case_id for d in rows}
    return [d for d in rows if d is not doc], [k for k in others if k.id not in have]


def _changed(doc) -> bool:
    from sqlalchemy import inspect as _insp
    st = _insp(doc)
    return any(st.attrs[f].history.has_changes() for f in _SHARED_FIELDS)


def _share_personal_docs(session, flush_context=None, instances=None) -> None:
    """رویداد before_flush: تغییر مدرک شخصی به بقیه‌ی پرونده‌های همان نفر می‌رسد؛ ردیف ناقصِ تازه از آن‌ها پر می‌شود."""
    if session.info.get("doc_sharing"):
        return
    docs = [o for o in list(session.new) + list(session.dirty) if isinstance(o, models.Document) and o.case_id]
    if not docs:
        return
    session.info["doc_sharing"] = True
    try:
        with session.no_autoflush:
            types = {t.name: t for t in session.query(models.DocumentType).filter(models.DocumentType.personal.is_(True))}
            for d in docs:
                t = types.get(d.doc_type)
                if t is None:
                    continue
                fresh = d in session.new
                if fresh and not _has_content(d):
                    rows, _ = _sibling_docs(session, d)
                    best = max((r for r in rows if _has_content(r)), key=_doc_rank, default=None)
                    if best is not None:
                        _copy_doc(best, d)
                    continue
                if not fresh and not _changed(d):
                    continue
                rows, missing = _sibling_docs(session, d)
                for r in rows:
                    _copy_doc(d, r)
                if _has_content(d):
                    for k in missing:
                        if _doc_applies(t, k):
                            r = models.Document(case_id=k.id, doc_type=d.doc_type)
                            _copy_doc(d, r)
                            session.add(r)
    finally:
        session.info.pop("doc_sharing", None)


def person_documents(db: Session, case) -> list:
    """مدارک همه‌ی پرونده‌های نفرِ این پرونده (برای جابه‌جایی پوشه: فایل مشترک در پوشه‌ی یکی از آن‌هاست)."""
    if case.person_id is None:
        return db.query(models.Document).filter_by(case_id=case.id).all()
    ids = [k for (k,) in db.query(models.Case.id).filter(models.Case.person_id == case.person_id)]
    return db.query(models.Document).filter(models.Document.case_id.in_(ids)).all()


def install_doc_sharing(session_factory) -> None:
    from sqlalchemy import event
    event.listen(session_factory, "before_flush", _share_personal_docs)


def share_existing_personal_docs(db: Session, apply: bool = False) -> dict:
    """یک بار برای داده‌ی فعلی: مدرک شخصیِ «ناقص» هر پرونده از پرونده‌ی دیگرِ همان نفر پر می‌شود.
    هیچ فایل یا مدرکِ موجودی عوض نمی‌شود؛ اگر یک نفر برای یک مدرک دو فایل متفاوت دارد فقط گزارش می‌شود."""
    personal = {t.name: t for t in db.query(models.DocumentType).filter(models.DocumentType.personal.is_(True))}
    rep = {"filled": [], "conflicts": []}
    db.info["doc_sharing"] = True  # پرکردن یک ردیف نباید فایل ردیف‌های دیگر را عوض کند
    try:
        pids = [pid for (pid,) in db.query(models.Case.person_id).group_by(models.Case.person_id)
                .having(func.count(models.Case.id) > 1)]
        for pid in pids:
            cases = db.query(models.Case).filter_by(person_id=pid).all()
            person = cases[0].person
            rows = db.query(models.Document).filter(models.Document.case_id.in_([k.id for k in cases]),
                                                    models.Document.doc_type.in_(list(personal))).all()
            for name, t in personal.items():
                mine = [d for d in rows if d.doc_type == name]
                full = [d for d in mine if _has_content(d)]
                if not full:
                    continue
                files = {(d.file_path, tuple(sorted((d.pages or {}).items()))) for d in full if d.file_path or d.pages}
                who = f"{person.first_name} {person.last_name}".strip()
                if len(files) > 1:
                    rep["conflicts"].append({"person_id": pid, "name": who, "national_id": person.national_id, "doc_type": name,
                                             "cases": sorted({d.case_id for d in full})})
                    continue
                best = max(full, key=_doc_rank)
                have = {d.case_id for d in mine}
                targets = [d for d in mine if not _has_content(d)]
                for k in cases:
                    if k.id not in have and _doc_applies(t, k):
                        r = models.Document(case_id=k.id, doc_type=name)
                        if apply:
                            db.add(r)
                        targets.append(r)
                for d in targets:
                    if apply:
                        _copy_doc(best, d)
                    rep["filled"].append({"person_id": pid, "name": who, "national_id": person.national_id, "doc_type": name,
                                          "to_case": d.case_id, "from_case": best.case_id, "status": best.status})
        if apply:
            db.flush()
            db.commit()
        else:
            db.rollback()
    finally:
        db.info.pop("doc_sharing", None)
    return rep


def log_action(db: Session, *, user_id: int | None, entity_type: str, entity_id: int, action: str, detail: dict | None = None):
    """فاز ۲۹ نقشه راه: هر تغییر مهم یک ردیف در audit_log. کاربرِ واردشده (D-84) بر هر حدسی مقدم است."""
    from .auth import current_user_id

    user_id = current_user_id.get() or user_id
    db.add(
        models.AuditLog(
            user_id=user_id,
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            detail=detail,
        )
    )
    db.flush()


def sanjesh_needs_alarm(entry: models.SanjeshEntry, period: models.SanjeshPeriod) -> bool:
    """D-48: آلارم ۴۲ ساعت مانده به نتایج اگر شماره‌ی پیگیری/پرونده هنوز خالی است."""
    if not period.results_announce_at or entry.moved_on:  # D-208
        return False
    hours_left = (as_tehran(period.results_announce_at) - now_tehran()).total_seconds() / 3600
    if hours_left > 42:
        return False
    return missing_sanjesh_numbers(entry)


def missing_sanjesh_numbers(entry) -> bool:
    """D-143: شماره‌ی پیگیری/پرونده خالی است؟ برای «هردو» هر دو ثبت‌نام (غیرانتفاعی و علمی‌کاربردی) لازم است."""
    if not entry.tracking_no or not entry.file_no:
        return True
    return entry.education_system == "هردو" and (not entry.tracking_no_ak or not entry.file_no_ak)


# ---------------------------------------------------------------- شناسایی مدارکی که دستی در پوشه گذاشته شده (D-92)

# نام فایل با نام مدرک (یا یکی از این نام‌های کوتاه) شروع شود؛ مثلاً «کارت ملی.jpg»، «کارت ملی پشت.jpg»، «شناسنامه صفحه ۲.pdf»
DOC_ALIASES = {
    "عکس پرسنلی": ("عکس پرسنلی", "عکس"),
    "کارت ملی": ("کارت ملی",),
    "شناسنامه": ("شناسنامه",),
    "مدرک تحصیلی": ("مدرک تحصیلی", "دیپلم", "مدرک", "دانشنامه", "گواهی موقت"),
    "ریز نمرات": ("ریز نمرات", "ریزنمرات", "کارنامه"),
    "پایان خدمت / معافیت": ("پایان خدمت", "معافیت", "کارت پایان خدمت", "کارت معافیت"),
}
# D-118: مدارک چندصفحه‌ای؛ هر صفحه جدا بارگذاری می‌شود («شناسنامه صفحه ۲.jpg»)
DOC_PAGES = {"شناسنامه": 5}  # D-124: پنج صفحه (برگشت از D-122)


def doc_page_count(doc_type: str) -> int:
    return DOC_PAGES.get(doc_type, 1)


_ORDINALS = (("پنجم", 5), ("چهارم", 4), ("سوم", 3), ("دوم", 2), ("اول", 1), ("یکم", 1), ("توضیحات", 5), ("توضیح", 5))


def page_of(file_stem: str) -> int:
    """«شناسنامه صفحه ۳» / «ص3» / «شناسنامه 3» / «صفحه دوم» / «صفحه اول» → شماره؛ «صفحه توضیحات» = آخرین (۵)؛ بی‌شماره → ۱."""
    import re as _re
    t = str(file_stem).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    t = _re.sub(r"\s*\(\d+\)\s*$", "", t)  # «… (2)» یعنی نسخه‌ی تکراری، نه شماره‌ی صفحه
    m = _re.search(r"(\d+)\s*$", t) or _re.search(r"(?:صفحه|ص)\s*(\d+)", t)
    if m:
        return max(1, int(m.group(1)))
    k = t.replace("ي", "ی").replace("\u200c", "")
    for word, n in _ORDINALS:
        if word in k:
            return n
    return 1


DOC_FILE_EXT = {".pdf", ".jpg", ".jpeg", ".jfif", ".png", ".tif", ".tiff", ".heic", ".webp", ".bmp", ".gif", ".doc", ".docx", ".zip"}
IMAGE_PDF_EXT = {".pdf", ".jpg", ".jpeg", ".jfif", ".png", ".tif", ".tiff", ".heic", ".webp", ".bmp", ".gif"}


def _doc_key(text: str) -> str:
    import re as _re
    t = str(text).replace("ي", "ی").replace("ك", "ک").replace("\u200c", "").replace("_", " ").replace("-", " ")
    return _re.sub(r"\s+", "", t)


def match_doc_type(file_stem: str, doc_types) -> str | None:
    """نام فایل → نوع مدرک (طولانی‌ترین تطبیق اول، تا «مدرک تحصیلی» با «مدرک» قاطی نشود)."""
    k = _doc_key(file_stem)
    pairs = []
    for t in doc_types:
        for alias in DOC_ALIASES.get(t, (t,)) + ((t,) if t not in DOC_ALIASES.get(t, ()) else ()):
            pairs.append((_doc_key(alias), t))
    # D-119: نام مدرک هر جای نام فایل (مثلاً «اسکن کارت ملی علی.jpg»)؛ طولانی‌ترین نام اول تا «عکس کارت ملی» کارت ملی شود
    for alias, t in sorted(pairs, key=lambda x: -len(x[0])):
        if alias and alias in k:
            return t
    return None


def classify_case_file(rel_path: str) -> str | None:
    """
    D-119 قانون نام‌گذاری: «قرارداد امضا شده» (عکس یا PDF) = قرارداد امضاشده؛ «قرارداد» (Word یا PDF) = امضانشده؛
    «فرم ثبت نام» (و «… امضا شده»)؛ D-201: «تعهدنامه» (و «تعهدنامه امضا شده»). مسیر نسبی داخل پوشه‌ی پرونده؛ برای مدارک None.
    """
    from pathlib import PurePosixPath as _PP
    p = _PP(rel_path.replace("\\", "/"))
    k = _doc_key(p.stem)
    parent = _doc_key(p.parent.name) if str(p.parent) != "." else ""
    ext = p.suffix.lower()
    signed = "امضا" in k and "امضانشده" not in k and "بدونامضا" not in k
    if "قرارداد" in k or parent.startswith("قرارداد"):
        if signed and ext in IMAGE_PDF_EXT:
            return "قرارداد امضاشده"
        if ext in (".doc", ".docx", ".docm", ".pdf"):
            return "قرارداد امضانشده"
        return "قرارداد"
    if "کارنامه" in k and ("سنجش" in k or "قبولی" in k):  # کارنامه‌ی نتیجه‌ی نهایی سنجش؛ «ریز نمرات» نیست
        return "کارنامه قبولی سنجش"
    if "تعهدنامه" in k:  # D-201 (پیش از «فرم ثبت نام»، چون در همان زیرپوشه است)
        return "تعهدنامه امضاشده" if signed and ext in IMAGE_PDF_EXT else "تعهدنامه"
    if "فرمثبتنام" in k or parent.startswith("فرمثبتنام"):
        return "فرم ثبت‌نام امضاشده" if signed and ext in IMAGE_PDF_EXT else "فرم ثبت‌نام"
    if parent.startswith("فصخنامه") or "فسخ" in k or "فصخ" in k:
        return "فسخ‌نامه"
    return None


def scan_case_documents(db: Session, case, apply: bool, report: dict | None = None) -> list[dict]:
    """
    D-119: همه‌ی فایل‌های پوشه‌ی پرونده (همه‌ی زیرپوشه‌ها، هر عمقی) با فهرست مدارک تطبیق داده می‌شوند:
    نام فایل (یا نام زیرپوشه‌اش، مثلاً «شناسنامه/1.jpg») که نام مدرک را داشته باشد، روی همان مدرک می‌نشیند
    و مدرکِ «ناقص» یا «ردشده» «بارگذاری‌شده» می‌شود. اگر چک‌لیست مدارک پرونده ساخته نشده بود، ساخته می‌شود.
    هیچ فایلی جابه‌جا یا عوض نمی‌شود. report (اختیاری): قرارداد/فرم‌ها و فایل‌های شناسایی‌نشده.
    """
    from pathlib import Path as _P

    if not case.folder_path or not _P(case.folder_path).is_dir():
        return []
    folder = _P(case.folder_path)
    ensure_document_checklist(db, case)  # پرونده‌های واردشده از اکسل شاید هنوز چک‌لیست نداشته باشند
    docs = {d.doc_type: d for d in db.query(models.Document).filter_by(case_id=case.id)}
    found = []
    taken = {str(_P(p)) for d in docs.values() for p in [d.file_path, *((d.pages or {}).values())] if p}
    files = sorted((f for f in folder.rglob("*") if f.is_file() and not f.name.startswith(("~$", "."))),
                   key=lambda f: (len(f.relative_to(folder).parts), str(f)))
    for f in files:
        rel = str(f.relative_to(folder)).replace("\\", "/")
        kind = classify_case_file(rel)
        if kind:
            if report is not None:
                report.setdefault("other", []).append({"case_id": case.id, "kind": kind, "file": rel})
            continue
        if f.suffix.lower() not in DOC_FILE_EXT:
            if report is not None:
                report.setdefault("unknown", []).append({"case_id": case.id, "file": rel, "why": f"پسوند {f.suffix or '—'} مدرک نیست"})
            continue
        if str(f) in taken:
            continue
        t = match_doc_type(f.stem, docs.keys()) or (match_doc_type(f.parent.name, docs.keys()) if f.parent != folder else None)
        if not t:
            if report is not None:
                report.setdefault("unknown", []).append({"case_id": case.id, "file": rel, "why": "نام فایل نام هیچ مدرکی را ندارد"})
            continue
        d = docs[t]
        page = 1
        if d.page_count > 1:
            page = page_of(f.stem)  # «شناسنامه صفحه دوم.jpg» یا «شناسنامه/2.jpg»
        if page > d.page_count:
            if report is not None:
                report.setdefault("unknown", []).append({"case_id": case.id, "file": rel, "why": f"{t} فقط {d.page_count} صفحه دارد"})
            continue
        cur = d.page_path(page)
        if cur and _P(cur).is_file():
            if report is not None:
                report.setdefault("unknown", []).append({"case_id": case.id, "file": rel,
                                                         "why": f"{t}{f' صفحه {page}' if d.page_count > 1 else ''} از قبل فایل دارد"})
            continue
        found.append({"case_id": case.id, "doc_type": t, "file": rel, "page": page})
        taken.add(str(f))
        if page == 1:
            d.file_path = str(f)
        else:
            d.pages = {**(d.pages or {}), str(page): str(f)}
        if d.status in ("MISSING", "REJECTED"):
            d.status = "UPLOADED"
        d.note = d.note or "فایل در پوشه پیدا شد"
    return found  # پیش‌نمایش (apply=False): صدازننده rollback می‌کند


# ---------------------------------------------------------------- پوشه‌ی پرونده، خودکار هنگام بارگذاری (D-97)

def ensure_case_folder(db: Session, case) -> "Path":
    """
    اگر پرونده پوشه ندارد (یا پوشه‌اش روی دیسک نیست)، همان‌جا که «ساخت پوشه‌ها» می‌سازد ساخته می‌شود:
    با کد → سال/مقطع/نام کد؛ بدون کد → سال ورود/مقطع/نام (کد ملی …)؛ کنسلی → «کنسلی ها».
    پوشه‌ی موجود هیچ‌وقت عوض نمی‌شود. commit با صدازننده است.
    """
    from pathlib import Path as _P

    from .config import FILES_ROOT
    from .engines import folder_engine as _fe

    if case.folder_path:
        p = _P(case.folder_path)
        _fe._safe(FILES_ROOT, p)
        if not p.is_dir():
            _fe.ensure_case_folder(p, case.level)
        return p
    found = find_existing_case_folder(case)  # D-181: پوشه روی دیسک هست ولی به پرونده وصل نبود
    if found is not None:
        case.folder_path = str(found)
        log_action(db, user_id=None, entity_type="cases", entity_id=case.id, action="FOLDER_SET",
                   detail={"to": str(found), "reason": "پوشه‌ی موجود با کد پرونده پیدا و وصل شد (D-181)"})
        return found
    person = case.person
    years = [sp.entry_year for sp in case.service_periods if sp.entry_year]
    kw = dict(first_name=person.first_name, last_name=person.last_name, level=case.level,
              code=case.institute_code or case.agency_code, year=min(years) if years else None,
              national_id=person.national_id, cancelled=case.status == "CANCELLED")
    if case.agency_id is not None and case.agency:
        kw.update(agency_name=case.agency.name, agency_code=case.agency.code)
    path = _fe.legacy_folder_path(FILES_ROOT, **kw)
    _fe.ensure_case_folder(path, case.level)
    case.folder_path = str(path)
    log_action(db, user_id=None, entity_type="cases", entity_id=case.id, action="FOLDER_CREATED",
               detail={"folder_path": str(path), "auto": True})
    return path


def find_existing_case_folder(case) -> "Path | None":
    """D-181: پوشه‌ای روی دیسک که نامش کد موسسه/نمایندگیِ همین پرونده را دارد (بیرون از «فارغ التحصیل ها» و «کنسلی ها»).
    فقط اگر دقیقاً یکی باشد برمی‌گردد؛ چندتایی یا هیچ ← None."""
    import os
    from pathlib import Path as _P
    from .config import FILES_ROOT
    code = case.institute_code or case.agency_code
    if not code:
        return None
    base = _P(FILES_ROOT) / code[:4] if case.institute_code else _P(FILES_ROOT)
    if not base.is_dir():
        return None
    hits = []
    for dp, dn, _ in os.walk(base):
        if "فارغ" in dp or "کنسلی" in dp:
            continue
        for d in dn:
            if code in d and "فارغ" not in d and "کنسلی" not in d:
                hits.append(_P(dp) / d)
        dn[:] = [d for d in dn if code not in d]  # داخل پوشه‌ی پیدا‌شده نرو
    return hits[0] if len(hits) == 1 else None


def promote_folder_to_code(db: Session, case) -> "Path | None":
    """
    D-97: پرونده‌ای که قبل از گرفتن کد پوشه‌ی «نام (کد ملی …)» گرفته بود، بعد از صدور کد
    پوشه‌اش به مسیر استاندارد «سال/مقطع/نام کد» منتقل می‌شود (فایل‌ها و مسیر مدارک همراهش).
    اگر مقصد از قبل باشد یا پوشه بی‌کد نباشد، دست نمی‌خورد.
    """
    import shutil
    from pathlib import Path as _P

    from .config import FILES_ROOT
    from .engines import folder_engine as _fe

    code = case.institute_code or case.agency_code
    if not code or not case.folder_path or "(کد ملی" not in _P(case.folder_path).name:
        return None
    src = _P(case.folder_path)
    kw = {}
    if case.agency_id is not None and case.agency:
        kw = dict(agency_name=case.agency.name, agency_code=case.agency.code)
    dest = _fe.case_folder_path(FILES_ROOT, first_name=case.person.first_name, last_name=case.person.last_name,
                                code=code, level=case.level, **kw)
    if dest.exists():
        return None
    return _move_case_folder(db, case, src, dest, "صدور کد")


def _move_case_folder(db: Session, case, src, dest, reason: str):
    """پوشه‌ی پرونده (با فایل‌ها) به مقصد تازه می‌رود و مسیر مدارک و پرونده به‌روز می‌شود."""
    import shutil
    from .engines import folder_engine as _fe
    if src.is_dir():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dest))
    else:
        _fe.ensure_case_folder(dest, case.level)
    old = str(src)
    for d in person_documents(db, case):  # D-168: مدرک شخصیِ پرونده‌های دیگر همین نفر هم به این پوشه اشاره می‌کند
        if d.file_path and d.file_path.startswith(old):
            d.file_path = str(dest) + d.file_path[len(old):]
        if d.pages:
            d.pages = {k: (str(dest) + v[len(old):] if v and v.startswith(old) else v) for k, v in d.pages.items()}
    case.folder_path = str(dest)
    log_action(db, user_id=None, entity_type="cases", entity_id=case.id, action="FOLDER_SET",
               detail={"from": old, "to": str(dest), "reason": reason})
    return dest


def move_folder_after_code_fix(db: Session, case, old_code: str) -> "Path | None":
    """D-147: بعد از اصلاح کد اشتباه، پوشه‌ای که نام/مسیرش کد قبلی را دارد به مسیر استاندارد کد درست می‌رود.
    اگر پوشه کد قبلی را ندارد یا مقصد از قبل هست، دست نمی‌خورد."""
    from pathlib import Path as _P
    from .config import FILES_ROOT
    from .engines import folder_engine as _fe
    code = case.institute_code or case.agency_code
    if not code or not case.folder_path or old_code not in _P(case.folder_path).name:
        return None
    kw = {}
    if case.agency_id is not None and case.agency:
        kw = dict(agency_name=case.agency.name, agency_code=case.agency.code)
    dest = _fe.case_folder_path(FILES_ROOT, first_name=case.person.first_name, last_name=case.person.last_name,
                                code=code, level=case.level, **kw)
    src = _P(case.folder_path)
    if dest.exists() or dest == src:
        return None
    return _move_case_folder(db, case, src, dest, f"اصلاح کد {old_code} ← {code}")


# ---------------------------------------------------------------- D-101: عکس پروفایل = عکس پرسنلی
PHOTO_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".heic"}


def find_person_photo(db: Session, person) -> "Path | None":
    """
    تازه‌ترین «عکس پرسنلی» این شخص در همه‌ی پرونده‌هایش؛ اگر در چک‌لیست ثبت نشده باشد،
    فایل تصویری که نامش با «عکس» شروع می‌شود در پوشه‌ی مدارک/ریشه‌ی پوشه‌ی پرونده.
    """
    from pathlib import Path as _P
    from .engines import folder_engine as _fe

    cases = db.query(models.Case).filter_by(person_id=person.id).order_by(models.Case.id.desc()).all()
    docs = (db.query(models.Document)
            .filter(models.Document.case_id.in_([c.id for c in cases] or [-1]), models.Document.doc_type == "عکس پرسنلی",
                    models.Document.file_path.isnot(None)).all())
    docs.sort(key=lambda d: (d.uploaded_at is not None, d.uploaded_at or 0, d.id), reverse=True)
    for d in docs:
        f = _P(d.file_path)
        if f.is_file() and f.suffix.lower() in PHOTO_EXT:
            return f
    for c in cases:
        if not c.folder_path or not _P(c.folder_path).is_dir():
            continue
        folder = _P(c.folder_path)
        for sub in (folder / _fe.docs_subdir_name(c.level), folder / "مدارک دانشجو", folder / "مدارک دانش آموز", folder):
            if not sub.is_dir():
                continue
            for f in sorted(sub.iterdir()):
                if f.is_file() and f.suffix.lower() in PHOTO_EXT and match_doc_type(f.stem, ["عکس پرسنلی", "کارت ملی", "شناسنامه"]) == "عکس پرسنلی":
                    return f
    return None



# ---------------------------------------------------------------- D-110: دانشگاه‌های طرف قرارداد
def uni_key(name: str) -> str:
    import re as _re
    t = str(name or "").replace("ي", "ی").replace("ك", "ک").replace("\u200c", " ")
    return _re.sub(r"\s+", "", t).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))


def check_university(db: Session, value, current=None):
    """اگر فهرست دانشگاه‌های طرف قرارداد تعریف شده، فقط همان‌ها پذیرفته می‌شوند (مقدار قبلیِ بی‌تغییر آزاد است)."""
    from fastapi import HTTPException
    if not value or (current and uni_key(value) == uni_key(current)):
        return value
    names = {uni_key(u.name): u.name for u in db.query(models.University).filter_by(active=True) if not u.is_schools}  # D-139
    if not names:
        return value
    hit = names.get(uni_key(value))
    if not hit:
        raise HTTPException(422, f"دانشگاه «{value}» در فهرست دانشگاه‌های طرف قرارداد نیست؛ مدیر از «تنظیمات ← دانشگاه‌ها» اضافه کند")
    return hit


def check_school_or_university(db: Session, level: str, value, current=None):
    """D-141: دیپلم و مهارت در «مدرسه» است نه دانشگاه؛ نام مدرسه آزاد تایپ می‌شود (فهرست قرارداد بررسی نمی‌شود)."""
    if level in SCHOOL_LEVELS:
        return " ".join((value or "").split()) or None
    return check_university(db, value, current)


# D-205: مقطع‌هایی که هر نوع قرارداد پوشش می‌دهد (بقیه فقط مقطع خودشان)
CONTRACT_COVERS = {"05": {"02", "03", "06"}, "06": {"06", "02", "03"}}


def contract_covers(case_level: str) -> set:
    return set(CONTRACT_COVERS.get(case_level, {case_level}))


def check_contract_covers(db: Session, case, level: str):
    """D-112: خدمات فقط طبق قرارداد همان پرونده؛ بقیه فقط مقطع خودشان.
    D-205: قرارداد «کاردانی، کارشناسی (۰۵)» دوره‌ی کارشناسی پیوسته را هم پوشش می‌دهد و قرارداد «کارشناسی پیوسته (۰۶)»
    هم (فقط) کاردانی و کارشناسی را؛ یعنی هر دو: کاردانی، کارشناسی و کارشناسی پیوسته.
    مقطعی که قرارداد پوشش نمی‌دهد (یا یک بار تمام شده) قرارداد و کد موسسه‌ی جدید می‌خواهد."""
    from fastapi import HTTPException
    from .engines import code_engine
    allowed = CONTRACT_COVERS.get(case.level, {case.level})
    name = code_engine.LEVELS.get(level, level)
    if level not in allowed:
        raise HTTPException(409, f"قرارداد این پرونده ({code_engine.LEVELS.get(case.level, case.level)}) «{name}» را پوشش نمی‌دهد؛ "
                                 "برای مقطع جدید قرارداد و کد موسسه‌ی جدید لازم است: «ثبت‌نام جدید» برای همین شخص (پرونده‌ی فعلی فارغ‌التحصیل اعلام می‌شود)")
    done = db.query(models.ServicePeriod).filter_by(case_id=case.id, level=level, status="فارغ‌التحصیل").count()
    if done:
        raise HTTPException(409, f"خدمات «{name}» این پرونده طبق قرارداد تمام شده؛ برای ادامه قرارداد و کد موسسه‌ی جدید لازم است (ثبت‌نام جدید)")


# D-136: کد ملی موقت برای دیپلم/مهارتی که از اکسل بایگانی (فقط نام و کد موسسه) ساخته می‌شود؛
# تا کد ملی واقعی را کاربر از پروفایل بگذارد. پیشوند ثابت، یکتا (کد موسسه یکتاست).
TEMP_NID_PREFIX = "TMP"


def temp_national_id(code: str) -> str:
    return f"{TEMP_NID_PREFIX}{code}"


def is_temp_national_id(nid: str | None) -> bool:
    return bool(nid) and nid.startswith(TEMP_NID_PREFIX)


_PLACEHOLDER_NAMES = ("", "؟", "?", "-", "—")


def _blank(v) -> bool:
    return v is None or str(v).strip() in _PLACEHOLDER_NAMES


def sync_person_from_sanjesh(db, person, entry) -> dict:
    """D-170: تشکیل پرونده / انتقال از لیست سنجش ← اطلاعات ردیف سنجش به شخص می‌رسد تا کارشناس دوباره وارد نکند.
    فقط جای خالی پر می‌شود (نام، شماره شناسنامه، نظام)؛ کد ملی موقت با کد ملی واقعی ردیف عوض می‌شود (اگر مال کس دیگری نباشد)؛
    شماره‌ی سنجش اگر موبایل خالی/نامعتبر است موبایل می‌شود، وگرنه (اگر فرق دارد) شماره‌ی دوم. چیز پرشده‌ای پاک نمی‌شود."""
    import re
    changed = {}
    nid = (entry.national_id or "").strip()
    if is_temp_national_id(person.national_id) and re.fullmatch(r"\d{10}", nid) and not (
            db.query(models.Person).filter(models.Person.national_id == nid, models.Person.id != person.id).first()):
        changed["national_id"] = [person.national_id, nid]
        person.national_id = nid
    full = " ".join((entry.full_name or "").split())
    first, _, last = full.partition(" ")
    if _blank(person.last_name) and last and " ".join((person.first_name or "").split()) == full:
        changed["first_name"] = [person.first_name, first]  # نام کامل در «نام» و «؟» در نام خانوادگی
        person.first_name = first
    if _blank(person.first_name) and first:
        changed["first_name"] = [person.first_name, first]
        person.first_name = first
    if _blank(person.last_name) and last:
        changed["last_name"] = [person.last_name, last]
        person.last_name = last
    norm = lambda v: (lambda d: "0" + d if len(d) == 10 and d.startswith("9") else d)(re.sub(r"\D", "", v or ""))
    valid = lambda v: len(v) == 11 and v.startswith("09")
    phone, mobile = norm(entry.phone), norm(person.phone_mobile)
    if valid(phone) and phone != mobile:
        if not valid(mobile):  # خالی یا نامعتبر ← شماره‌ی سنجش
            other = [m for m in (mobile[:11], mobile[11:]) if valid(m) and m != phone] if len(mobile) == 22 else []
            if other and _blank(person.phone_landline):  # دو شماره‌ی چسبیده: شماره‌ی دیگر پاک نشود
                changed["phone_landline"] = [person.phone_landline, other[0]]
                person.phone_landline = other[0]
            changed["phone_mobile"] = [person.phone_mobile, phone]
            person.phone_mobile = phone
        elif _blank(person.phone_landline):  # هر دو معتبر و متفاوت: هیچ‌کدام پاک نمی‌شود؛ شماره‌ی سنجش شماره‌ی دوم
            changed["phone_landline"] = [person.phone_landline, phone]
            person.phone_landline = phone
    if _blank(person.id_number) and not _blank(entry.id_number):
        changed["id_number"] = [person.id_number, entry.id_number]
        person.id_number = entry.id_number
    if changed:
        log_action(db, user_id=None, entity_type="people", entity_id=person.id, action="PERSON_FROM_SANJESH",
                   detail={"sanjesh_entry": entry.id, "changed": changed})
    return changed


def case_sanjesh_filter(case):
    """D-191: ردیف‌های سنجشِ یک پرونده — یا مستقیم به پرونده وصل‌اند (case_id)، یا (ردیف‌های واردشده از اکسل)
    case_id ندارند و فقط با person_id / کد ملی به همان شخص وصل‌اند."""
    person = case.person
    loose = [models.SanjeshEntry.person_id == case.person_id]
    if person is not None and person.national_id:
        loose.append(models.SanjeshEntry.national_id == person.national_id)
    from sqlalchemy import and_, or_
    return or_(models.SanjeshEntry.case_id == case.id, and_(models.SanjeshEntry.case_id.is_(None), or_(*loose)))


def sanjesh_info_for_case(db, case) -> dict | None:
    """D-170: پرونده‌ای که هنوز به خدمات نرفته (در سنجش): دانشگاه و رشته‌ی قبولی (یا انتخابی) از آخرین ردیف سنجشِ وصل."""
    e = (db.query(models.SanjeshEntry).filter(case_sanjesh_filter(case), models.SanjeshEntry.withdrawn_id.is_(None),
                                              models.SanjeshEntry.transferred_period_id.is_(None))
         .order_by((models.SanjeshEntry.case_id == case.id).desc(), models.SanjeshEntry.id.desc()).first())
    if e is None:
        return None
    sides = sanjesh_sides(e)
    passed = sanjesh_passed_sides(e)
    s = next((x for x in sides if x["side"] in passed), sides[0])
    period = db.get(models.SanjeshPeriod, e.period_id)
    return {"entry_id": e.id, "period": period.title if period else None, "accepted": bool(passed),
            "university": s["accepted_university"] or e.university, "majors": s["majors"] or [],
            "system": s["system"] if s["system"] not in (None, "ندارد", "هردو") else None,
            "tracking_no": e.tracking_no, "result": s["result"]}


def require_university_major(level: str, university, major):
    """D-112: بدون دانشگاه و رشته، به لیست خدمات نمی‌رود (دیپلم و مهارت دانشگاه ندارند)."""
    from fastapi import HTTPException
    need = []
    if not (major or "").strip():
        need.append("رشته")
    if level not in ("01", "07") and not (university or "").strip():
        need.append("دانشگاه")
    if need:
        raise HTTPException(422, "برای ورود به لیست خدمات " + " و ".join(need) + " را مشخص کنید")


def log_file_access(db: Session, *, entity_type: str, entity_id: int, action: str, file: str):
    """D-113: دیدن/دانلود/باز کردن فایل‌های دانشجو در گزارش فعالیت؛ تکرار همان فایل توسط همان کاربر
    در ۱۰ دقیقه یک بار ثبت می‌شود تا گزارش شلوغ نشود."""
    from datetime import timedelta
    from .auth import current_user_id
    uid = current_user_id.get()
    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=10)
    recent = (db.query(models.AuditLog).filter(models.AuditLog.user_id == uid, models.AuditLog.action == action,
                                               models.AuditLog.entity_type == entity_type, models.AuditLog.entity_id == entity_id,
                                               models.AuditLog.created_at >= since)
              .order_by(models.AuditLog.id.desc()).limit(20).all())
    if any((r.detail or {}).get("file") == file for r in recent):
        return
    log_action(db, user_id=uid, entity_type=entity_type, entity_id=entity_id, action=action, detail={"file": file})
    db.commit()


# ---------------------------------------------------------------- D-117: نتیجه‌ی دو دوره‌ی سنجش

def _side_passed(r1, r2) -> bool:
    if r2:
        return r2 == "قبول"
    return r1 in models.SANJESH_STAGE1_PASS or r1 == "قبول"


def _side_failed(r1, r2) -> bool:
    return r1 in ("غیرمجاز", "مردود") or r2 == "مردود"


SIDE_SYSTEM = {"ga": "غیرانتفاعی", "ak": "علمی‌کاربردی", "pv": "کارشناسی پیوسته", "main": "همین ثبت‌نام"}


def has_peyvaste_track(e) -> bool:
    """D-149: ردیف ۰۵ که هم‌زمان در پیوسته هم ثبت‌نام شده (D-62) ← ثبت‌نام و نتیجه‌ی جدای پیوسته."""
    return getattr(e, "level", None) == "05" and bool(getattr(e, "same_time_peyvaste", None))


def sanjesh_sides(e) -> list[dict]:
    """D-144: ثبت‌نام‌های یک ردیف سنجش. «هردو» = دو ثبت‌نام جدا (ga = غیرانتفاعی در ستون‌های اصلی، ak = علمی‌کاربردی)."""
    main = {"side": "ga", "system": "غیرانتفاعی", "result": e.result, "result2": getattr(e, "result2", None),
            "accepted_university": e.accepted_university, "majors": e.majors or [], "level": None}
    if getattr(e, "education_system", None) != "هردو":
        sides = [{**main, "side": "main", "system": e.education_system}]
    else:
        sides = [main, {"side": "ak", "system": "علمی‌کاربردی", "result": e.result_ak, "result2": e.result2_ak,
                        "accepted_university": e.accepted_university_ak, "majors": e.majors_ak or [], "level": None}]
    if has_peyvaste_track(e):  # D-149: ثبت‌نام پیوسته‌ی هم‌زمان ← دوره‌ی خدمت «کارشناسی پیوسته» (۰۶) در همان پرونده‌ی ۰۵
        sides.append({"side": "pv", "system": e.education_system if e.education_system not in ("هردو", "ندارد") else None,
                      "result": e.result_pv, "result2": e.result2_pv, "accepted_university": e.accepted_university_pv,
                      "majors": e.majors_pv or e.majors or [], "level": "06"})
    return sides


def sanjesh_passed_sides(e) -> list[str]:
    return [s["side"] for s in sanjesh_sides(e) if _side_passed(s["result"], s["result2"])]


def sanjesh_passed(e) -> bool:
    """قبول‌شده (برای انتقال به خدمات): دوره‌ی دوم «قبول»، یا اگر دوره‌ی دوم هنوز اعلام نشده، دوره‌ی اول مجاز/مجوز/مجازشم.
    D-144: «هردو» اگر در یکی از دو ثبت‌نام قبول شده باشد."""
    return bool(sanjesh_passed_sides(e))


def sanjesh_failed(e) -> bool:
    """D-144: «هردو» فقط وقتی رد است که هر دو ثبت‌نام رد شده باشند."""
    return all(_side_failed(s["result"], s["result2"]) for s in sanjesh_sides(e))


def staff_of_university(db: Session, name, level=None) -> list:
    """D-144: کارشناس‌های ستادیِ یک دانشگاه (دیپلم و مهارت ← «مدارس»)."""
    key = uni_key(SCHOOLS_NAME) if level in SCHOOL_LEVELS else uni_key(name or "")
    if not key:
        return []
    for u in db.query(models.University):
        if uni_key(u.name) == key:
            return u.staff_ids
    return []


def migrate_sanjesh_results(db: Session) -> int:
    """داده‌ی قدیمی: «قبول / مردود» که در ستون نتیجه‌ی دوره‌ی اول ثبت شده بود به دوره‌ی دوم منتقل می‌شود
    (قبول ← دوره‌ی اول «مجاز» + دوره‌ی دوم «قبول»؛ مردود ← دوره‌ی دوم «مردود»). یک بار و بی‌خطر."""
    n = 0
    for e in db.query(models.SanjeshEntry).filter(models.SanjeshEntry.result.in_(models.SANJESH_STAGE2)).all():
        r = e.result
        e.result2 = e.result2 or r
        e.result = "مجاز" if r == "قبول" else None
        if r == "مردود":
            e.accepted_university = None
        n += 1
    if n:
        db.commit()
    return n


# ---------------------------------------------------------------- D-118: ترم‌های ارشد
def migrate_arshad_terms(db: Session) -> int:
    """ارشدهایی که قبلاً «ترم ۴ / تابستان ۱» گرفته بودند → «پایان‌نامه / تابستان» (اگر آن خانه خالی است)."""
    moved = 0
    rename = {"ترم۴": "پایان‌نامه", "تابستان۱": "تابستان"}
    q = (db.query(models.TermRecord).join(models.ServicePeriod, models.TermRecord.service_period_id == models.ServicePeriod.id)
         .filter(models.ServicePeriod.level == "04", models.TermRecord.term_label.in_(list(rename))))
    for rec in q.all():
        target = rename[rec.term_label]
        if db.query(models.TermRecord).filter_by(service_period_id=rec.service_period_id, term_label=target).first():
            continue
        rec.term_label = target
        moved += 1
    if moved:
        db.commit()
    return moved


# ---------------------------------------------------------------- D-118: سال تولد
def birth_year_of(v) -> str | None:
    """«1380/05/12» / «۱۳۸۰» / 13800512 / تاریخ اکسل → «1380»؛ نامعلوم → None."""
    import re as _re
    if v is None:
        return None
    if hasattr(v, "year"):  # datetime میلادی از اکسل
        try:
            return str(gregorian_to_jalali(v.year, v.month, v.day)[0])
        except Exception:
            return None
    t = str(v).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    if isinstance(v, float) and v.is_integer():
        t = str(int(v))
    m = _re.search(r"(?<!\d)(1[34]\d\d)(?!\d)", t) or _re.match(r"^(1[34]\d\d)\d{4}$", t.strip())
    return m.group(1) if m else None


# ---------------------------------------------------------------- D-120: کل پوشه به «کنسلی ها» / «راکد ها»
def rebase_case_paths(db: Session, case, old: str, new: str) -> None:
    """بعد از جابه‌جایی پوشه، مسیر فایل‌های مدارک (و صفحه‌ها) و قرارداد هم عوض می‌شود تا «مشاهده» کار کند."""
    def fix(p):
        return new + p[len(old):] if p and p.startswith(old) else p
    for d in person_documents(db, case):  # D-168
        d.file_path = fix(d.file_path)
        if d.pages:
            d.pages = {k: fix(v) for k, v in d.pages.items()}
    for k in db.query(models.Contract).filter_by(case_id=case.id):
        k.pdf_path = fix(k.pdf_path)


def space_dir(space: str) -> str:
    from .engines import folder_engine as _fe
    return _fe.DORMANT_DIR if space == "dormant" else _fe.CANCELLED_DIR


def in_space_folder(case, space: str) -> bool:
    from pathlib import Path as _P
    return bool(case.folder_path) and _P(case.folder_path).parent.name == space_dir(space)


def move_case_folder_to_space(db: Session, case, space: str, letter_path: str | None = None) -> "tuple | None":
    """
    D-120 (طبق دستور کار): کل پوشه‌ی فرد از جای اصلی کنده و به «<سال>/کنسلی ها» یا «<سال>/راکد ها» منتقل می‌شود.
    (مبدأ، مقصد) را برمی‌گرداند؛ اگر پوشه‌ای روی دیسک نیست یا همین حالا آن‌جاست None.
    """
    import shutil
    from pathlib import Path as _P

    from .config import FILES_ROOT
    from .engines import folder_engine as _fe

    if not case.folder_path or not _P(case.folder_path).is_dir() or in_space_folder(case, space):
        return None
    src = _P(case.folder_path)
    _fe._safe(FILES_ROOT, src)
    dest = _fe._safe(FILES_ROOT, FILES_ROOT / str(today_jalali()[0]) / space_dir(space) / src.name)
    n = 2
    while dest.exists():
        dest = dest.with_name(f"{src.name} ({n})")
        n += 1
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dest))
    rebase_case_paths(db, case, str(src), str(dest))
    case.folder_path = str(dest)
    if letter_path and _P(letter_path).is_file():
        (dest / _fe.RESCISSION_DIR).mkdir(exist_ok=True)
        shutil.copy2(letter_path, dest / _fe.RESCISSION_DIR / _P(letter_path).name)
    log_action(db, user_id=None, entity_type="cases", entity_id=case.id, action="FOLDER_SET",
               detail={"from": str(src), "to": str(dest), "reason": "راکد" if space == "dormant" else "کنسلی"})
    return src, dest


# ---------------------------------------------------------------- D-122: شناسنامه ۴ صفحه
def migrate_id_pages(db: Session) -> int:
    """فایلی که در «صفحه ۵» شناسنامه بود: اگر صفحه‌ی ۴ خالی است به آن‌جا می‌رود؛ وگرنه فقط از فهرست برداشته می‌شود
    (فایل در پوشه می‌ماند و از تب «پوشه و اسناد» دیده می‌شود)."""
    moved = 0
    for d in db.query(models.Document).filter(models.Document.pages.isnot(None)).all():
        pages = dict(d.pages or {})
        extra = [k for k in pages if k.isdigit() and int(k) > d.page_count]
        if not extra:
            continue
        for k in sorted(extra, key=int):
            v = pages.pop(k)
            last = str(d.page_count)
            if v and d.page_count > 1 and not pages.get(last):
                pages[last] = v
        d.pages = pages
        moved += 1
    if moved:
        db.commit()
    return moved


def system_of_university(db: Session, name: str | None) -> str | None:
    """D-125: نظام آموزشیِ دانشگاه طرف قرارداد (از تنظیمات ← دانشگاه‌ها)."""
    if not name:
        return None
    key = uni_key(name)
    for u in db.query(models.University).filter(models.University.education_system.isnot(None)):
        if uni_key(u.name) == key:
            return u.education_system
    return None


# ---------------------------------------------------------------- D-128: کارشناس ستادی از روی دانشگاه
def case_primary_university(db: Session, case) -> str | None:
    """دانشگاه پرونده: دوره‌ی خدمت جاری، وگرنه دانشگاه قبولی/انتخابی سنجش."""
    sp = max(case.service_periods, key=lambda x: x.id) if case.service_periods else None
    if sp is not None and sp.accepted_university:
        return sp.accepted_university
    for acc, uni in (db.query(models.SanjeshEntry.accepted_university, models.SanjeshEntry.university)
                     .filter(models.SanjeshEntry.case_id == case.id).order_by(models.SanjeshEntry.id.desc())):
        if acc or uni:
            return acc or uni
    return None


def case_major(db: Session, case) -> str | None:
    """D-209: رشته‌ی پرونده: دوره‌ی خدمت جاری، وگرنه رشته(های) آخرین سنجش."""
    sp = max(case.service_periods, key=lambda x: x.id) if case.service_periods else None
    if sp is not None and sp.major:
        return sp.major
    for e in db.query(models.SanjeshEntry).filter_by(case_id=case.id).order_by(models.SanjeshEntry.id.desc()):
        majors = e.majors or e.majors_ak or e.majors_pv
        if majors:
            return "، ".join(majors)
    return None


def case_staff_key(db: Session, case) -> str:
    """D-139: کلید دانشگاهی که کارشناس ستادی پرونده از آن می‌آید؛ دیپلم و مهارت همیشه «مدارس»."""
    if case.level in SCHOOL_LEVELS:
        return uni_key(SCHOOLS_NAME)
    return uni_key(case_primary_university(db, case) or "")


def university_staff_ids(db: Session, case) -> list:
    """D-138: همه‌ی کارشناس‌های ستادیِ دانشگاهِ این پرونده (اول تا سوم). D-139: دیپلم و مهارت ← «مدارس»."""
    key = case_staff_key(db, case)
    if not key:
        return []
    for u in db.query(models.University):
        if uni_key(u.name) == key:
            return u.staff_ids
    return []


def assign_staff_officers(db: Session, cases=None) -> int:
    """کارشناس ستادیِ هر پرونده = کارشناس ستادیِ دانشگاهش (تنظیمات ← دانشگاه‌ها). پرونده‌ی دانشگاهی که کارشناس ستادی
    ندارد دست نمی‌خورد؛ فارغ‌التحصیل و کنسلی هم دست نمی‌خورند. تعداد پرونده‌های عوض‌شده را برمی‌گرداند."""
    # D-138: تا سه کارشناس ستادی برای هر دانشگاه؛ پرونده پیش‌فرض به اولی سپرده می‌شود، ولی اگر دستی به دومی/سومی
    # سپرده شده باشد همان می‌ماند.
    staff = {uni_key(u.name): u.staff_ids for u in db.query(models.University) if u.staff_ids}
    if not staff:
        return 0
    if cases is None:
        cases = db.query(models.Case).filter(models.Case.status.in_(("SANJESH", "ACTIVE", "DORMANT"))).all()
    n = 0
    for c in cases:
        if c is None or c.status in ("GRADUATED", "CANCELLED"):
            continue
        ids = staff.get(case_staff_key(db, c))
        if ids and c.staff_officer_id not in ids:
            c.staff_officer_id = ids[0]
            n += 1
    if n:
        db.flush()
    return n


def migrate_staff_role(db: Session) -> int:
    """D-128: نقش «کارشناس_ستادی» (D-127) → «کارشناس»؛ دانشگاه‌های سپرده‌شده به کاربر → کارشناس ستادیِ همان دانشگاه."""
    n = 0
    for u in db.query(models.User).all():
        if u.universities:
            keys = {uni_key(x) for x in u.universities}
            for uni in db.query(models.University).filter(models.University.staff_officer_id.is_(None)):
                if uni_key(uni.name) in keys:
                    uni.staff_officer_id = u.id
            u.universities = None
            n += 1
        if u.role == "کارشناس_ستادی":
            u.role = "کارشناس"
            n += 1
    if n:
        db.commit()
    return n


def migrate_sanjesh_university_text(db: Session) -> int:
    """D-128: در ستون دانشگاهِ سنجش فقط دانشگاه طرف قرارداد؛ متن دیگری که قبلاً آن‌جا بود به «توضیح» ردیف می‌رود."""
    known = {uni_key(u.name): u.name for u in db.query(models.University) if not u.is_schools}  # D-139
    if not known:
        return 0
    n = 0
    for e in db.query(models.SanjeshEntry).filter((models.SanjeshEntry.university.isnot(None)) | (models.SanjeshEntry.accepted_university.isnot(None))):
        moved = []
        for f in ("university", "accepted_university"):
            v = getattr(e, f)
            if not v:
                continue
            hit = known.get(uni_key(v))
            if hit and hit != v:
                setattr(e, f, hit)
            elif not hit:
                moved.append(v)
                setattr(e, f, None)
        if moved:
            extra = "دانشگاه قبلی: " + "، ".join(dict.fromkeys(moved))
            e.note = f"{e.note}\n{extra}" if e.note and extra not in e.note else (e.note or extra)
            n += 1
    if n:
        db.commit()
    return n



# ---------------------------------------------------------------- D-154: شناسه‌ی معنایی لیست سنجش

def sanjesh_period_key(title: str, season: str | None = None) -> tuple | None:
    """(ارشد؟، فصل، سال) از عنوان لیست: «لیست سنجش های انجام شده ارشد 405» و «سنجش ارشد ۴۰۵» یک کلیدند.
    سال ۳ رقمی ← ۱۴xx. بدون سال ← None (قابل تطبیق نیست)."""
    import re
    t = (title or "").translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    m = re.search(r"1[34]\d\d", t) or re.search(r"(?<!\d)([34]\d\d)(?!\d)", t)
    if not m:
        return None
    y = int(m.group(0))
    y = y + 1000 if y < 1000 else y
    arshad = "ارشد" in t or season == "سالانه_ارشد"
    term = None if arshad else ("بهمن" if "بهمن" in t else "مهر" if "مهر" in t else season)
    return (arshad, term, y)


def similar_sanjesh_periods(db: Session, period) -> list:
    k = sanjesh_period_key(period.title, period.season)
    if k is None:
        return []
    return [p for p in db.query(models.SanjeshPeriod).filter(models.SanjeshPeriod.id != period.id)
            if sanjesh_period_key(p.title, p.season) == k or (p.excel_title and sanjesh_period_key(p.excel_title, p.season) == k)]



def unlink_mismatched_sanjesh_cases(db: Session) -> int:
    """D-156 (هر بار در شروع، بی‌خطر): ردیف سنجشی که به پرونده‌ی «شخص دیگری» وصل شده (کد موسسه‌ی تکراری/اشتباه در اکسل:
    کد ملی فرق دارد و نام هم واقعاً فرق دارد) از آن پرونده جدا می‌شود تا کد و پرونده‌ی اشتباه نشان ندهد."""
    from .importer import same_person_name
    n = 0
    for e in db.query(models.SanjeshEntry).filter(models.SanjeshEntry.case_id.isnot(None)):
        p = e.case.person if e.case is not None else None
        if p is None or p.national_id == e.national_id or same_person_name(e.full_name, f"{p.first_name} {p.last_name}"):
            continue
        log_action(db, user_id=None, entity_type="sanjesh_entries", entity_id=e.id, action="SANJESH_CASE_UNLINKED",
                   detail={"case_id": e.case_id, "code": e.case.institute_code or e.case.agency_code,
                           "case_person": f"{p.first_name} {p.last_name}", "entry": e.full_name})
        e.case_id = None
        if e.person_id == p.id:
            e.person_id = None
        n += 1
    if n:
        db.commit()
    return n



def check_version(obj, expected, label: str = "این مورد") -> None:
    """D-165: جلوگیری از ویرایش هم‌زمان. فرم نسخه‌ای را که باز کرده بود می‌فرستد؛ اگر در این فاصله کسی ذخیره کرده، رد می‌شود."""
    from fastapi import HTTPException
    if expected is None:
        return
    cur = getattr(obj, "row_version", 0) or 0
    if int(expected) != cur:
        raise HTTPException(409, f"{label} را کس دیگری همین الان تغییر داده است؛ صفحه را دوباره باز کنید تا تغییر او را ببینید و دوباره ذخیره کنید")



def valid_national_id(nid: str) -> bool:
    """D-165: رقم کنترل کد ملی ایران (۱۰ رقم). کد ملی موقت یا اتباع خارجی را این تابع رد می‌کند؛ فقط برای هشدار است."""
    d = "".join(ch for ch in str(nid or "") if ch.isdigit())
    if len(d) != 10 or len(set(d)) == 1:
        return False
    s = sum(int(d[i]) * (10 - i) for i in range(9)) % 11
    c = int(d[9])
    return c == s if s < 2 else c == 11 - s


# ---------------------------------------------------------------- D-173: حذف پرونده‌ی اضافه‌ی یک نفر

def case_delete_plan(db: Session, case) -> dict:
    """چه چیزی جلوی حذف را می‌گیرد و چه چیزی باید به پرونده‌ی دیگر همین نفر برود."""
    from pathlib import Path as _P
    others = [c for c in db.query(models.Case).filter(models.Case.person_id == case.person_id, models.Case.id != case.id)]
    blockers = []
    if not others:
        blockers.append("این تنها پرونده‌ی این نفر است؛ برای پاک کردن خود نفر «حذف کامل» را بزنید")
    if case.contracts:
        blockers.append("قرارداد دارد؛ اول قرارداد را از «قرارداد و اقساط» حذف کنید")
    if db.query(models.Graduation).filter_by(case_id=case.id).first():
        blockers.append("فارغ‌التحصیلی ثبت‌شده دارد")
    if db.query(models.Cancellation).filter_by(case_id=case.id).first():
        blockers.append("سابقه‌ی کنسلی دارد")
    own_docs = [d for d in case.documents if d.file_path and not d.shared_from]
    entries = db.query(models.SanjeshEntry).filter_by(case_id=case.id).all()
    withdrawals = db.query(models.Withdrawal).filter_by(case_id=case.id).all()
    folder_files = 0
    if case.folder_path and _P(case.folder_path).is_dir():
        folder_files = sum(1 for f in _P(case.folder_path).rglob("*") if f.is_file())
    move = {"documents": [d.doc_type for d in own_docs], "sanjesh_entries": len(entries), "withdrawals": len(withdrawals),
            "service_periods": [f"{sp.level} {sp.entry_term or ''} {sp.entry_year or ''} {sp.status}".strip() for sp in case.service_periods],
            "folder_files": folder_files}
    needs_target = bool(own_docs or entries or withdrawals or case.service_periods)
    return {"blockers": blockers, "move": move, "needs_target": needs_target,
            "targets": [{"case_id": c.id, "code": c.institute_code or c.agency_code, "level": c.level, "status": c.status}
                        for c in others]}


def delete_case(db: Session, case, *, reason: str, user_id: int | None, target=None) -> dict:
    """پرونده‌ی اضافه حذف می‌شود؛ مدرک‌های بارگذاری‌شده، ردیف‌های سنجش، کنسلی/راکد و دوره‌های خدمتش به پرونده‌ی مقصد
    (همان نفر) می‌رود — چیزی از بین نمی‌رود. فایل‌ها جابه‌جا نمی‌شوند؛ پوشه‌ی خالی پاک می‌شود. commit با صدازننده."""
    import shutil
    from pathlib import Path as _P
    plan = case_delete_plan(db, case)
    if plan["blockers"]:
        raise ValueError("؛ ".join(plan["blockers"]))
    if plan["needs_target"] and (target is None or target.person_id != case.person_id or target.id == case.id):
        raise ValueError("این پرونده مدرک، ردیف سنجش یا دوره‌ی خدمت دارد؛ پرونده‌ی مقصد (از پرونده‌های همین نفر) را انتخاب کنید")
    moved = {"documents": 0, "sanjesh_entries": 0, "withdrawals": 0, "service_periods": 0}
    if target is not None:
        session_info = db.info
        prev = session_info.get("doc_sharing")
        session_info["doc_sharing"] = True  # جابه‌جایی دستی؛ هوک اشتراک مدارک دوباره پخش نکند
        try:
            by_type = {d.doc_type: d for d in target.documents}
            for d in list(case.documents):
                if not d.file_path or d.shared_from:
                    continue
                t = by_type.get(d.doc_type)
                if t is not None and t.file_path == d.file_path:  # مدرک شخصیِ مشترک؛ مقصد همین فایل را دارد
                    continue
                if t is not None and not t.file_path:
                    for f in ("status", "file_path", "pages", "uploaded_at", "uploaded_by"):
                        setattr(t, f, getattr(d, f))
                else:  # مقصد این مدرک را دارد یا ردیفش نیست ← ردیف خودش (با فایلش) به مقصد می‌رود
                    d.case = target
                moved["documents"] += 1
            db.flush()
        finally:
            if prev is None:
                session_info.pop("doc_sharing", None)
            else:
                session_info["doc_sharing"] = prev
        for e in db.query(models.SanjeshEntry).filter_by(case_id=case.id):
            e.case_id = target.id
            moved["sanjesh_entries"] += 1
        for w in db.query(models.Withdrawal).filter_by(case_id=case.id):
            w.case_id = target.id
            moved["withdrawals"] += 1
        seen = {(sp.level, sp.entry_year, sp.entry_term) for sp in target.service_periods}
        for sp in list(case.service_periods):
            if (sp.level, sp.entry_year, sp.entry_term) not in seen:
                sp.case = target
                moved["service_periods"] += 1
    snapshot = {"case_id": case.id, "code": case.institute_code or case.agency_code, "level": case.level, "status": case.status,
                "reason": reason, "target_case_id": target.id if target is not None else None, "moved": moved,
                "previous_codes": case.previous_codes}
    folder = _P(case.folder_path) if case.folder_path else None
    person_id = case.person_id
    db.flush()
    db.delete(case)
    db.flush()
    if folder is not None and folder.is_dir() and not any(f.is_file() for f in folder.rglob("*")):
        shutil.rmtree(folder, ignore_errors=True)
    log_action(db, user_id=user_id, entity_type="people", entity_id=person_id, action="CASE_DELETED", detail=snapshot)
    return snapshot


# ---------------------------------------------------------------- D-198: شماره‌ی قرارداد همیشه همراه کد
from sqlalchemy import event as _event, inspect as _sa_inspect


@_event.listens_for(Session, "before_flush")
def _sync_contract_numbers(session, flush_context, instances):
    """شماره‌ی قرارداد مشتق از کد است (D-11)؛ هر جا کد پرونده عوض شود (اصلاح کد، تغییر نوع قرارداد،
    اصلاح از روی حسابداری، ادغام…) شماره‌ی قراردادهای همان پرونده هم با کد تازه یکی می‌شود.
    قبلاً شماره فقط هنگام ساخت قرارداد گذاشته می‌شد و بعد از اصلاح کد، کد غلط روی قرارداد می‌ماند."""
    for obj in list(session.dirty):
        if not isinstance(obj, models.Case):
            continue
        st = _sa_inspect(obj)
        if not (st.attrs.institute_code.history.has_changes() or st.attrs.agency_code.history.has_changes()):
            continue
        if not (obj.institute_code or obj.agency_code):
            continue
        try:
            no = derive_contract_no(obj)
        except (ValueError, code_engine.CodeError):
            continue
        for k in obj.contracts:
            if k.contract_no != no:
                old = k.contract_no
                k.contract_no = no
                from .auth import current_user_id  # log_action خودش flush می‌کند؛ این‌جا وسط flush هستیم
                session.add(models.AuditLog(user_id=current_user_id.get(), entity_type="contracts", entity_id=k.id,
                                            action="CONTRACT_NO_SYNCED", detail={"from": old, "to": no}))


# ---------------------------------------------------------------- D-202: هم‌نام‌هایی که تأیید شده دو نفرند
def distinct_pairs(db: Session) -> set:
    """جفت‌های کد ملی (مرتب) که «دو نفر جدا» تأیید شده‌اند."""
    return {(r.nid_a, r.nid_b) for r in db.query(models.DistinctPeople)}


def pair_key(a: str, b: str) -> tuple:
    return (a, b) if a <= b else (b, a)

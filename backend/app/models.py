"""
مدل‌های ORM — معادل SQLAlchemy برای schema.sql

تفاوت‌های عمدی با schema.sql (برای سازگاری با SQLite در حالت توسعه):
  - آرایه‌ها (TEXT[]) با sqlalchemy.JSON ذخیره می‌شوند (لیست پایتونی <-> JSON).
  - enum ها با sqlalchemy.Enum (در PostgreSQL واقعاً ENUM می‌سازد، در SQLite فقط
    CHECK متنی؛ در سطح برنامه همیشه کنترل می‌شود).
  - تاریخ‌های شمسی همچنان String(10) با یک CheckConstraint سطحی (طول و جای دو
    اسلش)؛ اعتبارسنجی واقعی تقویم در app/engines/*.py انجام می‌شود، نه اینجا.

اگر این فایل و schema.sql روزی از هم جدا افتادند، schema.sql (مرجع PostgreSQL) ملاک است.
"""
from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import relationship

from .database import Base

# ---------------------------------------------------------------- کمکی‌ها
LEVELS = ("01", "02", "03", "04", "05", "06", "07")
EDUCATION_SYSTEMS = ("علمی‌کاربردی", "غیرانتفاعی", "هردو", "ندارد")


def jalali_date_column(nullable=True):
    """ستون تاریخ شمسی به‌شکل متن 'YYYY/MM/DD' با یک چک سطحی روی فرمت."""
    return Column(String(10), nullable=nullable)


JALALI_FORMAT_CHECK = "length({col}) = 10 AND substr({col},5,1)='/' AND substr({col},8,1)='/'"


# ---------------------------------------------------------------- جدول‌های پایه

class Agency(Base):
    __tablename__ = "agencies"
    id = Column(Integer, primary_key=True)
    code = Column(String(2), nullable=False, unique=True)  # 01, 02, 03 ...
    name = Column(String, nullable=False)

    cases = relationship("Case", back_populates="agency")


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    full_name = Column(String, nullable=False)
    role = Column(Enum("کارشناس", "کارشناس_ستادی", "مالی", "مدیر", "دسترسی_کل", "مهندس_ناظر", name="user_role_t"), nullable=False)  # D-84: + مالی (D-128: کارشناس_ستادی دیگر نقش نیست؛ فقط برای دیتابیس قدیمی در Enum مانده)
    universities = Column(JSON)  # D-127 (کنار گذاشته در D-128: کارشناس ستادی روی خود دانشگاه تعیین می‌شود)
    username = Column(String, nullable=False, unique=True)  # طبق D-66: نام خودِ کاربر
    password_hash = Column(String, nullable=False)
    active = Column(Boolean, nullable=False, default=True)
    # فراموشی پسورد (D-66): توکن یک‌بارمصرف با انقضا
    reset_token = Column(String, unique=True)
    reset_token_expires = Column(DateTime)
    created_at = Column(DateTime, server_default=func.now())
    # D-93: کاربر حذف‌شده‌ی دارای سابقه — نامش روی پرونده‌ها (کارشناس جذب) و تاریخچه می‌ماند
    deleted_at = Column(DateTime)
    # D-94: مالک سامانه (همان کسی که سامانه را راه‌اندازی کرد) — فقط او «حذف کامل دانشجو» دارد
    is_owner = Column(Boolean, default=False)
    permissions = Column(JSON)  # D-117: دسترسی‌های جدا از نقش، فقط تفاوت‌ها {کلید: true/false} (دسترسی کل تعیین می‌کند)

    @property
    def perms(self) -> dict:
        from .auth import effective_perms
        return effective_perms(self)

    # D-103: عکس کاربر در پوشه‌ی پنهان «_تنظیمات/کاربران» (نه در دیتابیس)
    @property
    def photo_v(self) -> int:
        from .config import SETTINGS_DIR
        f = SETTINGS_DIR / "کاربران" / f"{self.id}.jpg"
        return int(f.stat().st_mtime) if f.is_file() else 0


class Person(Base):
    __tablename__ = "people"
    id = Column(Integer, primary_key=True)
    first_name = Column(String, nullable=False)
    last_name = Column(String, nullable=False)
    father_name = Column(String)
    national_id = Column(String, nullable=False, unique=True)
    id_number = Column(String)
    id_series = Column(String)
    birth_date = jalali_date_column()
    gender = Column(Enum("مرد", "زن", name="gender_t"))
    religion = Column(String)
    phone_mobile = Column(String)
    phone_landline = Column(String)
    province = Column(String)
    city = Column(String)
    address = Column(Text)
    postal_code = Column(String)
    quota = Column(String)
    quota_months = Column(Integer)
    quota_tracking_code = Column(String)
    military_service_code = Column(String)
    issued_from = Column(String)  # «صادره از» در قرارداد (DATA_DICTIONARY)
    education_info = Column(JSON)  # D-90: سوابق تحصیلی و انتخاب رشته (هم‌شکل تقاضانامه‌ی سنجش)
    disabilities = Column(JSON)  # list[str]
    foreign_nationality = Column(String)
    passport_no = Column(String)
    residence_card_no = Column(String)
    email = Column(String)
    photo_path = Column(String)
    nid_verified_by = Column(String)  # D-165: کد ملی از روی کارت ملی تأیید شد
    row_version = Column(Integer, default=0)  # D-165
    created_at = Column(DateTime, server_default=func.now())

    cases = relationship("Case", back_populates="person")

    __table_args__ = (
        CheckConstraint(JALALI_FORMAT_CHECK.format(col="birth_date"), name="ck_people_birth_date_fmt"),
    )


# ---------------------------------------------------------------- cases — قلب سیستم

class Case(Base):
    __tablename__ = "cases"
    id = Column(Integer, primary_key=True)
    person_id = Column(Integer, ForeignKey("people.id"), nullable=False)
    institute_code = Column(String(11), unique=True)  # تا تشکیل‌نشدن پرونده NULL (D-53)
    agency_id = Column(Integer, ForeignKey("agencies.id"))
    agency_code = Column(String(10), unique=True)
    level = Column(Enum(*LEVELS, name="level_t"), nullable=False)
    education_system = Column(Enum(*EDUCATION_SYSTEMS, name="education_system_t"), nullable=False, default="ندارد")
    advisor_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    staff_officer_id = Column(Integer, ForeignKey("users.id"))
    note = Column(Text)  # D-133: توضیح پرونده (ابر در لیست پرونده‌ها)
    note_by = Column(String)
    note_at = Column(DateTime)
    folder_path = Column(Text)
    status = Column(Enum("SANJESH", "ACTIVE", "GRADUATED", "CANCELLED", "DORMANT", name="case_status_t"), nullable=False, default="ACTIVE")  # D-110: DORMANT = راکد  # D-88: SANJESH = ثبت‌نام‌شده، منتظر قبولی سنجش
    same_time_peyvaste = Column(Boolean)  # فقط برای level='05' معنا دارد (D-62)
    previous_codes = Column(JSON)  # D-160: کدهای قبلیِ این پرونده (اصلاح کد / تغییر نوع قرارداد)؛ جستجو با کد قدیم هم پیدا می‌کند
    code_verified_by = Column(String)  # D-165: «تأییدشده» = کد از روی مدرک اصلی تأیید شد؛ دیگر خودکار عوض نمی‌شود
    contract_verified_by = Column(String)  # D-165: نوع قرارداد (مقطع پرونده) از روی قرارداد کاغذی تأیید شد
    row_version = Column(Integer, default=0)  # D-165: جلوگیری از ویرایش هم‌زمان
    # تأیید مالی و مدیر (D-71): تا هر دو APPROVED نشوند، ثبت‌نام/تشکیل پرونده نهایی نیست
    finance_approval = Column(Enum("PENDING", "APPROVED", "REJECTED", name="approval_status_t"), nullable=False, default="PENDING")
    manager_approval = Column(Enum("PENDING", "APPROVED", "REJECTED", name="approval_status_t"), nullable=False, default="PENDING")
    created_at = Column(DateTime, server_default=func.now())

    person = relationship("Person", back_populates="cases")
    agency = relationship("Agency", back_populates="cases")
    advisor = relationship("User", foreign_keys=[advisor_id])
    staff_officer = relationship("User", foreign_keys=[staff_officer_id])
    service_periods = relationship("ServicePeriod", back_populates="case", cascade="all, delete-orphan")
    contracts = relationship("Contract", back_populates="case", cascade="all, delete-orphan")
    documents = relationship("Document", back_populates="case", cascade="all, delete-orphan")

    @property
    def university_staff_ids(self) -> list:
        """D-138: کارشناس‌های ستادیِ دانشگاهِ این پرونده (اول تا سوم) — برای نمایش و دسترسی ویرایش در صفحه‌ی پرونده."""
        from sqlalchemy.orm import object_session
        from . import services
        db = object_session(self)
        return services.university_staff_ids(db, self) if db is not None and self.id else []

    __table_args__ = (
        CheckConstraint(
            "NOT (institute_code IS NOT NULL AND agency_code IS NOT NULL)",
            name="ck_case_has_one_code",
        ),
        CheckConstraint(
            "same_time_peyvaste IS NULL OR level = '05'",
            name="ck_peyvaste_only_for_05",
        ),
    )


# ---------------------------------------------------------------- service_periods و term_records

class ServicePeriod(Base):
    __tablename__ = "service_periods"
    id = Column(Integer, primary_key=True)
    case_id = Column(Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False)
    entry_year = Column(Integer, nullable=False)
    entry_term = Column(Enum("مهر", "بهمن", name="entry_term_t"), nullable=False)
    level = Column(Enum(*LEVELS, name="sp_level_t"), nullable=False)
    education_system = Column(Enum(*EDUCATION_SYSTEMS, name="sp_education_system_t"), nullable=False, default="ندارد")
    university_student_id = Column(String)  # شماره‌ی دانشجویی رسمی (D-58)
    accepted_university = Column(String)
    major = Column(String)
    # D-139: دیپلم (۰۱): مسئول دروس عمومی و مسئول مهارت؛ مهارت (۰۷): فقط مسئول مهارت (متن آزاد)
    general_courses_responsible = Column(String)
    skill_responsible = Column(String)
    status = Column(Enum("خدمات", "فارغ‌التحصیل", "انصراف", "بسته‌شده", name="service_status_t"), nullable=False, default="خدمات")
    close_reason = Column(String)  # D-161: فارغ‌التحصیل / تغییر رشته / تغییر دانشگاه / تغییر قرارداد / انصراف / سایر: ...
    closed_at = Column(DateTime)
    row_version = Column(Integer, default=0)  # D-165
    created_at = Column(DateTime, server_default=func.now())

    case = relationship("Case", back_populates="service_periods")
    term_records = relationship("TermRecord", back_populates="service_period", cascade="all, delete-orphan")


class TermRecord(Base):
    __tablename__ = "term_records"
    id = Column(Integer, primary_key=True)
    service_period_id = Column(Integer, ForeignKey("service_periods.id", ondelete="CASCADE"), nullable=False)
    term_label = Column(
        Enum("ترم۱", "ترم۲", "ترم۳", "ترم۴", "تابستان۱", "تابستان۲", "تابستان", "پایان‌نامه", name="term_label_t"),
        nullable=False,
    )
    unit_selection_status = Column(
        Enum("ثبت‌نشده", "انجام‌شد", "تأخیر", name="unit_status_t"), nullable=False, default="ثبت‌نشده"
    )
    exam_type = Column(Enum("حضوری", "غیرحضوری", "یک‌روزه", name="exam_type_t"))
    note = Column(Text)

    service_period = relationship("ServicePeriod", back_populates="term_records")

    __table_args__ = (UniqueConstraint("service_period_id", "term_label", name="uq_term_per_period"),)


# ---------------------------------------------------------------- contracts و payment_plan_rows

class Contract(Base):
    __tablename__ = "contracts"
    id = Column(Integer, primary_key=True)
    case_id = Column(Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False)
    contract_type = Column(Enum("دیپلم_و_مهارت", "دانشگاهی", "ارشد", name="contract_type_t"), nullable=False)
    contract_no = Column(String, nullable=False)  # مشتق از کد، هرگز دستی (D-11)
    contract_date = jalali_date_column(nullable=False)
    # ریال؛ BigInteger مثل schema.sql — Integer در PostgreSQL ۳۲ بیتی است و
    # قرارداد بالای ~۲۱۰ میلیون تومان را نمی‌پذیرفت (بازبینی 1405/07/20)
    total_amount = Column(BigInteger, nullable=False)
    discount = Column(BigInteger, nullable=False, default=0)
    prepay_amount = Column(BigInteger, nullable=False, default=0)
    prepay_date = jalali_date_column()
    payment_ref = Column(String)  # ۴ یا ۶ رقم (D-23)
    normal_installment = Column(BigInteger)
    installment_day = Column(Integer)  # ۱ تا ۲۹ (D-27)
    # D-118: پرداخت‌های دیگر پیش از اقساط [{title, amount, date}]؛ prepay_amount = جمع همه‌ی پیش‌پرداخت‌ها
    extra_payments = Column(JSON)
    first_offset = Column(Integer)  # D-119: اولین قسط چند ماه بعد از آخرین پیش‌پرداخت
    interval_months = Column(Integer)  # D-175: فاصله‌ی اقساط (۱ هر ماه، ۲ یک ماه در میان، ۳ دو ماه در میان)
    freeze_amount = Column(BigInteger)  # D-175/D-187: تنفس (همه‌ی مقطع‌ها) — جمع پرداختی پیش از تنفس (ریال)
    resume_date = Column(String)  # D-175: ادامه‌ی اقساط بعد از تنفس (شمسی)
    pdf_path = Column(String)
    created_at = Column(DateTime, server_default=func.now())

    case = relationship("Case", back_populates="contracts")
    payment_plan_rows = relationship("PaymentPlanRow", back_populates="contract", cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint("total_amount > 0", name="ck_contract_total_positive"),
        CheckConstraint("discount >= 0 AND discount <= total_amount", name="ck_contract_discount"),  # D-203: تخفیف = کل مجاز
        CheckConstraint("prepay_amount >= 0", name="ck_contract_prepay"),
        CheckConstraint(
            "installment_day IS NULL OR (installment_day BETWEEN 1 AND 29)", name="ck_contract_installment_day"
        ),
    )


class PaymentPlanRow(Base):
    __tablename__ = "payment_plan_rows"
    id = Column(Integer, primary_key=True)
    contract_id = Column(Integer, ForeignKey("contracts.id", ondelete="CASCADE"), nullable=False)
    seq = Column(Integer, nullable=False)  # 0 = پیش‌پرداخت؛ منفی = پرداخت‌های بعدی پیش از اقساط (D-118)
    kind = Column(Enum("prepay", "installment", name="row_kind_t"), nullable=False)
    title = Column(String)  # D-118: «پیش‌پرداخت دوم»، «هزینه سنجش»، …
    due_date = jalali_date_column(nullable=False)
    amount = Column(BigInteger, nullable=False)
    is_exception = Column(Boolean, nullable=False, default=False)
    exception_reasons = Column(JSON)  # list[str]

    contract = relationship("Contract", back_populates="payment_plan_rows")

    __table_args__ = (
        UniqueConstraint("contract_id", "seq", name="uq_row_per_contract"),
        CheckConstraint("amount > 0", name="ck_row_amount_positive"),
    )


# ---------------------------------------------------------------- documents

class DocumentType(Base):
    """
    فهرست قابل‌ویرایش مدارک لازم (D-75): از داخل سامانه اضافه/ویرایش/غیرفعال
    می‌شود. موقع ساخت هر پرونده، برای هر نوع فعالِ منطبق یک ردیف MISSING در
    documents ساخته می‌شود تا «کسری مدارک» از روز اول دیده شود.
    """
    __tablename__ = "document_types"
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False, unique=True)
    levels = Column(JSON)  # list[str] مثل ["02","03"]؛ NULL یعنی همه‌ی مقاطع
    gender = Column(Enum("مرد", "زن", name="doc_type_gender_t"))  # NULL یعنی همه (مثلاً پایان خدمت فقط آقایان)
    active = Column(Boolean, nullable=False, default=True)
    sort_order = Column(Integer, nullable=False, default=0)
    note = Column(Text)
    # D-168: مدرک شخصی (کارت ملی، شناسنامه، …) مال «نفر» است: یک بار بارگذاری می‌شود و در همه‌ی پرونده‌هایش دیده می‌شود
    personal = Column(Boolean)


class Document(Base):
    __tablename__ = "documents"
    id = Column(Integer, primary_key=True)
    case_id = Column(Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False)
    doc_type = Column(String, nullable=False)
    status = Column(Enum("MISSING", "UPLOADED", "VERIFIED", "REJECTED", name="doc_status_t"), nullable=False, default="MISSING")
    file_path = Column(String)  # صفحه‌ی ۱ (یا تنها فایل)
    pages = Column(JSON)  # D-118: صفحه‌های بعدی مدرک چندصفحه‌ای، {"2": مسیر، …}
    uploaded_at = Column(DateTime)
    uploaded_by = Column(Integer, ForeignKey("users.id"))
    note = Column(Text)

    case = relationship("Case", back_populates="documents")

    # D-118: شناسنامه ۵ صفحه دارد؛ بقیه‌ی مدارک یک صفحه
    @property
    def page_count(self) -> int:
        from .services import doc_page_count
        return doc_page_count(self.doc_type)

    def page_path(self, page: int):
        if page <= 1:
            return self.file_path
        return (self.pages or {}).get(str(page))

    @property
    def uploaded_pages(self) -> list[int]:
        return [n for n in range(1, self.page_count + 1) if self.page_path(n)]

    @property
    def shared_from(self):
        """D-168: فایل در پوشه‌ی پرونده‌ی دیگرِ همین نفر است ← کد (یا «پرونده‌ی دیگر») آن پرونده؛ وگرنه None."""
        case = self.case
        if not self.file_path or case is None or (case.folder_path and self.file_path.startswith(case.folder_path)):
            return None
        for other in (case.person.cases if case.person else []):
            if other.id != case.id and other.folder_path and self.file_path.startswith(other.folder_path):
                return other.institute_code or other.agency_code or "پرونده‌ی دیگر"
        return None


# ---------------------------------------------------------------- cancellations و graduations

class Cancellation(Base):
    __tablename__ = "cancellations"
    id = Column(Integer, primary_key=True)
    case_id = Column(Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False)
    cancel_date = jalali_date_column(nullable=False)
    cancel_reason = Column(Text, nullable=False)
    previous_folder_path = Column(Text)
    rescission_letter_path = Column(String)
    # تأیید مالی و مدیر (D-71): تا هر دو APPROVED نشوند، کنسلی نهایی نیست
    finance_approval = Column(Enum("PENDING", "APPROVED", "REJECTED", name="approval_status_t"), nullable=False, default="PENDING")
    manager_approval = Column(Enum("PENDING", "APPROVED", "REJECTED", name="approval_status_t"), nullable=False, default="PENDING")
    created_at = Column(DateTime, server_default=func.now())


class Withdrawal(Base):
    """
    D-108: کنسلی / انصراف / فسخ — از لیست سنجش یا خدمات به «فضای کنسلی‌ها».
    با تأیید مدیر یا دسترسی کل اجرا می‌شود: پرونده و ردیف‌های سنجش آن شخص از همه‌ی لیست‌ها برداشته
    و پوشه به «کنسلی ها» منتقل می‌شود. برگشت (فقط مدیر/دسترسی کل) با توضیح، به جای مشخص خدمات یا سنجش.
    """
    __tablename__ = "withdrawals"
    id = Column(Integer, primary_key=True)
    kind = Column(String, nullable=False)  # کنسلی | انصراف | فسخ — یا دلیل راکد (سربازی، …)
    space = Column(String, default="cancel")  # D-110: cancel = کنسلی/انصرافی | dormant = راکد (موقت)
    source = Column(String, nullable=False)  # services | sanjesh
    # D-119: ردیف واردشده از اکسل ممکن است کد ملی (شخص) نداشته باشد
    person_id = Column(Integer, ForeignKey("people.id", ondelete="CASCADE"))
    case_id = Column(Integer, ForeignKey("cases.id", ondelete="SET NULL"))
    entry_id = Column(Integer, ForeignKey("sanjesh_entries.id", ondelete="SET NULL"))
    reason = Column(Text, nullable=False)
    letter_path = Column(Text)
    status = Column(String, nullable=False, default="PENDING")  # PENDING | APPROVED | REJECTED | RESTORED
    requested_by = Column(Integer, ForeignKey("users.id"))
    requested_at = Column(DateTime, server_default=func.now())
    decided_by = Column(Integer, ForeignKey("users.id"))
    decided_at = Column(DateTime)
    decision_note = Column(Text)
    withdraw_date = Column(String)  # تاریخ شمسی اجرا
    prev_state = Column(JSON)  # برای برگشت: وضعیت پرونده، دوره‌های بسته‌شده، ردیف‌های سنجش، پوشه‌ی قبلی/فعلی
    restore_reason = Column(Text)
    restore_target = Column(JSON)
    restored_by = Column(Integer, ForeignKey("users.id"))
    restored_at = Column(DateTime)
    # D-119: ورود از شیت‌های «کنسل ها و حذفی ها» / «پرونده های راکد» اکسل موسسه — همه‌ی ستون‌های اکسل
    imported = Column(Boolean)
    excel = Column(JSON)  # {"نام و نام خانوادگی": …, "کد موسسه": …, …} به ترتیب ستون‌های اکسل
    excel_key = Column(String)  # برای ورود دوباره بدون تکرار
    full_name = Column(String)

    person = relationship("Person")
    case = relationship("Case")


class University(Base):
    """D-110: دانشگاه‌های طرف قرارداد — در سنجش و پرونده فقط همین‌ها انتخاب می‌شوند (تعریف در تنظیمات، مدیر/دسترسی کل)."""
    __tablename__ = "universities"
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False, unique=True)
    education_system = Column(String)  # علمی‌کاربردی | غیرانتفاعی | خالی
    city = Column(String)
    active = Column(Boolean, nullable=False, default=True)
    is_schools = Column(Boolean)  # D-139: ردیف ثابت «مدارس» = کارشناس‌های ستادیِ همه‌ی پرونده‌های دیپلم و مهارت
    staff_officer_id = Column(Integer, ForeignKey("users.id"))  # D-128: کارشناس ستادیِ همه‌ی دانشجوهای این دانشگاه
    staff_officer = relationship("User", foreign_keys=[staff_officer_id])
    # D-138: کارشناس ستادی دوم و سوم (اختیاری) — همان دسترسیِ کارشناس ستادی به دانشجوهای این دانشگاه
    staff_officer2_id = Column(Integer, ForeignKey("users.id"))
    staff_officer2 = relationship("User", foreign_keys=[staff_officer2_id])
    staff_officer3_id = Column(Integer, ForeignKey("users.id"))
    staff_officer3 = relationship("User", foreign_keys=[staff_officer3_id])
    created_at = Column(DateTime, server_default=func.now())

    @property
    def staff_ids(self) -> list:
        """D-138: همه‌ی کارشناس‌های ستادیِ این دانشگاه، به ترتیب (اول، دوم، سوم)."""
        return [i for i in (self.staff_officer_id, self.staff_officer2_id, self.staff_officer3_id) if i]


class Graduation(Base):
    __tablename__ = "graduations"
    id = Column(Integer, primary_key=True)
    case_id = Column(Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False)
    service_period_id = Column(Integer, ForeignKey("service_periods.id"))
    graduate_date = jalali_date_column(nullable=False)
    copy_folder_path = Column(Text)
    created_at = Column(DateTime, server_default=func.now())


# ---------------------------------------------------------------- sanjesh_periods و sanjesh_entries

class SanjeshPeriod(Base):
    __tablename__ = "sanjesh_periods"
    id = Column(Integer, primary_key=True)
    title = Column(String, nullable=False)  # «لیست سنجش بهمن ۱۴۰۵»
    level = Column(Enum(*LEVELS, name="sanjesh_period_level_t"))  # NULL برای غیر-ارشد
    season = Column(Enum("مهر", "بهمن", "سالانه_ارشد", name="sanjesh_season_t"), nullable=False)
    results_announce_at = Column(DateTime)  # برای آلارم ۴۲ ساعته
    excel_title = Column(String)  # D-154: عنوان همین لیست در اکسل موسسه؛ تغییر نام در سامانه ورود دوباره را تکراری نمی‌کند
    created_at = Column(DateTime, server_default=func.now())

    entries = relationship("SanjeshEntry", back_populates="period", cascade="all, delete-orphan")

    @property
    def active_entries(self):
        """D-108: ردیف‌هایی که به «کنسلی‌ها» نرفته‌اند. D-208: و به سنجش بعدی هم منتقل نشده‌اند (جزء آمار این لیست نیستند)."""
        return [e for e in self.entries if not e.withdrawn_id and not e.moved_on]


# D-79: نتایج سنجش. همه جز «مردود» یعنی مجاز (قبول‌شده)
SANJESH_PASS_RESULTS = ("قبول", "مجوز", "مجاز", "مجازشم")
# D-114: دو بار اعلام نتیجه: مرحله‌ی ۱ «مجاز / غیرمجاز»، مرحله‌ی ۲ «قبول / مردود (قبول نشده)»
SANJESH_FAIL_RESULTS = ("مردود", "غیرمجاز")
SANJESH_RESULTS = SANJESH_PASS_RESULTS + SANJESH_FAIL_RESULTS
# D-117: دو ستون جدا — result = نتیجه‌ی دوره‌ی اول، result2 = نتیجه‌ی دوره‌ی دوم
SANJESH_STAGE1 = ("مجاز", "مجوز", "مجازشم", "غیرمجاز")
SANJESH_STAGE1_PASS = ("مجاز", "مجوز", "مجازشم")
SANJESH_STAGE2 = ("قبول", "مردود")


class SanjeshEntry(Base):
    __tablename__ = "sanjesh_entries"

    @property
    def moved_on(self) -> bool:
        """D-208: به لیست سنجش دیگری منتقل شده ← این‌جا فقط سابقه است، نه جزء لیست و آمار."""
        return bool(self.moved_to_period_id and self.moved_to_period_id != self.period_id)

    id = Column(Integer, primary_key=True)
    period_id = Column(Integer, ForeignKey("sanjesh_periods.id", ondelete="CASCADE"), nullable=False)
    person_id = Column(Integer, ForeignKey("people.id"))
    case_id = Column(Integer, ForeignKey("cases.id"))  # اختیاری (D-53)
    full_name = Column(String, nullable=False)
    national_id = Column(String, nullable=False)
    phone = Column(String, nullable=False)
    tracking_no = Column(String)
    file_no = Column(String)
    level = Column(Enum(*LEVELS, name="se_level_t"))  # NULL برای ارشد (D-56)
    majors = Column(JSON)  # list[str]
    education_system = Column(Enum(*EDUCATION_SYSTEMS, name="se_education_system_t"), nullable=False, default="ندارد")
    same_time_peyvaste = Column(Boolean)  # فقط level='05' (D-62)
    # D-143: نظام «هردو» = دو ثبت‌نام جدا. ستون‌های بالا (tracking_no، file_no، majors) = غیرانتفاعی؛
    # این سه = علمی‌کاربردی (شماره پیگیری، شماره پرونده و رشته‌های جدا).
    tracking_no_ak = Column(String)
    file_no_ak = Column(String)
    majors_ak = Column(JSON)
    # D-144: نتیجه‌ی جدای ثبت‌نام علمی‌کاربردی (ستون‌های result/result2/accepted_university = غیرانتفاعی)
    result_ak = Column(String)
    result2_ak = Column(String)
    accepted_university_ak = Column(String)
    final_side = Column(String)  # D-144: ثبت‌نامی که قبولی نهایی شد و به خدمات رفت: ga | ak | pv
    # D-149: قرارداد ۰۵ که هم‌زمان در پیوسته هم ثبت‌نام کرده: ثبت‌نام و نتیجه‌ی جدای پیوسته
    tracking_no_pv = Column(String)
    file_no_pv = Column(String)
    majors_pv = Column(JSON)
    result_pv = Column(String)
    result2_pv = Column(String)
    accepted_university_pv = Column(String)
    advisor_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    registration_status = Column(
        Enum("در_انتظار", "انجام_شد", "کنسل_کرده", name="registration_status_t"),
        nullable=False,
        default="در_انتظار",
    )
    # D-79: قبول، مجوز، مجاز، مجازشم همه «مجاز» (قبول‌شده)اند؛ فقط مردود یعنی قبول نشده
    result = Column(Enum(*SANJESH_RESULTS, name="sanjesh_result_t"))
    result2 = Column(String)  # D-117: نتیجه‌ی دوره‌ی دوم (قبول / مردود)
    university = Column(String)  # D-117: دانشگاه انتخابی/ثبت‌نامی (از اکسل) وقتی هنوز نتیجه‌ای نیست
    id_number = Column(String)  # D-118: شماره شناسنامه (از اکسل یا شخص)
    note = Column(Text)  # D-128: توضیح (ابر روی هر ردیف)
    note_by = Column(String)
    note_at = Column(DateTime)
    birth_year = Column(String(4))  # D-118: سال تولد
    transferred_period_id = Column(Integer, ForeignKey("service_periods.id"))
    moved_to_period_id = Column(Integer)  # D-151: «انتقال به سنجش بعدی» ← دوره‌ی سنجشی که شخص به آن برده شد
    withdrawn_id = Column(Integer)  # D-108: در «کنسلی‌ها» است؛ از لیست سنجش و آلارم‌ها پنهان  # D-88: «انتقال به لیست خدمات» انجام شد
    accepted_university = Column(String)  # فقط اگر نتیجه مجاز (هر چیزی جز مردود) باشد (D-59، D-79)
    created_at = Column(DateTime, server_default=func.now())

    period = relationship("SanjeshPeriod", back_populates="entries")
    case = relationship("Case")
    advisor = relationship("User")
    person = relationship("Person")

    __table_args__ = (
        # D-79: هر نتیجه‌ای جز «مردود» مجاز است (قبلاً فقط قبول/مجوز، B3)
        CheckConstraint(
            "accepted_university IS NULL OR (result IS NOT NULL AND result <> 'مردود')",
            name="ck_accepted_university_requires_result",
        ),
    )


# ---------------------------------------------------------------- audit_log

class AuditLog(Base):
    __tablename__ = "audit_log"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    entity_type = Column(String, nullable=False)
    entity_id = Column(Integer, nullable=False)
    action = Column(String, nullable=False)
    detail = Column(JSON)
    created_at = Column(DateTime, server_default=func.now())


# ---------------------------------------------------------------- اطلاعیه‌های سنجش (D-82)

class NewsSource(Base):
    """صفحه‌ای که برای اطلاعیه‌ی جدید پایش می‌شود (پیش‌فرض: سایت سازمان سنجش)."""
    __tablename__ = "news_sources"
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    url = Column(String, nullable=False, unique=True)
    item_pattern = Column(String)  # regex آدرس خبر؛ خالی = الگوی پیش‌فرض موتور
    enabled = Column(Boolean, nullable=False, default=True)
    last_checked_at = Column(DateTime)
    last_ok_at = Column(DateTime)
    last_error = Column(Text)
    last_found = Column(Integer)  # تعداد لینک خبر در آخرین بررسی موفق


class NewsItem(Base):
    __tablename__ = "news_items"
    id = Column(Integer, primary_key=True)
    source_id = Column(Integer, ForeignKey("news_sources.id"), nullable=False)
    url = Column(String, nullable=False, unique=True)
    title = Column(String, nullable=False)
    summary = Column(Text)  # متن کوتاه از خود صفحه‌ی خبر (اگر خوانده شد)
    published_date = Column(String(10))  # شمسی، اگر در سایت پیدا شد
    dates = Column(JSON)  # همه‌ی تاریخ‌های شمسی داخل عنوان/متن
    key_date = Column(String(10))  # نزدیک‌ترین تاریخ پیشِ رو (مهلت/زمان اعلام)
    topics = Column(JSON)
    exams = Column(JSON)
    levels = Column(JSON)
    relevant = Column(Boolean, nullable=False, default=True)
    important = Column(Boolean, nullable=False, default=False)
    urgent = Column(Boolean, nullable=False, default=False)
    first_seen_at = Column(DateTime, server_default=func.now())
    read_at = Column(DateTime)

    source = relationship("NewsSource")


class WosoolRun(Base):
    """D-113: هر بار پردازش «ماشین وصول مطالبات» داخل سامانه: فایل ورودی، خروجی، گزارش و آمار."""
    __tablename__ = "wosool_runs"

    id = Column(Integer, primary_key=True)
    input_name = Column(String, nullable=False)
    input_path = Column(Text, nullable=False)
    output_path = Column(Text)
    status = Column(String, nullable=False, default="OK")  # OK | ERROR
    stats = Column(JSON)
    log = Column(Text)
    error = Column(Text)
    created_by = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime, server_default=func.now())


class WosoolPerson(Base):
    """D-171: «حافظه»ی وصول برای هر نفر (کلید: نام نرمال‌شده مثل موتور): کارشناس، وضعیت (خالی / قرمز / نام نمایندگی)
    و توضیح. وقتی همه‌ی اقساط کسی پاس شد و از اکسل رفت، کارشناسش فراموش نمی‌شود. pending = تغییرِ داده‌شده در سامانه
    که هنوز پردازش بعدی آن را مصرف نکرده (بر اکسل بارگذاری‌شده مقدم است)."""
    __tablename__ = "wosool_people"

    id = Column(Integer, primary_key=True)
    name_key = Column(String, nullable=False, unique=True)
    display_name = Column(String, nullable=False)
    coach = Column(String)
    status = Column(String)  # "" | "قرمز" | نام نمایندگی
    note = Column(Text)
    phone = Column(String)  # D-174: شماره‌ی اصلاح‌شده (09…)؛ همیشه روی ردیف‌های نفر در اکسل نوشته می‌شود
    pending = Column(Boolean, nullable=False, default=False)
    updated_by = Column(Integer, ForeignKey("users.id"))
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class WosoolNote(Base):
    """D-212: تاریخچه‌ی توضیح‌های وصول برای هر نفر. هر توضیح یک ردیف تازه با زمان و نویسنده؛ بعد از ثبت فقط
    «دسترسی کل» اصلاح/حذف می‌کند و متن اصلی (original_text) و حذف (deleted) نگه داشته می‌شود.
    source: user | legacy (توضیحِ قبل از تاریخچه) | excel (توضیحِ تازه‌ای که در اکسل بارگذاری‌شده آمد).
    WosoolPerson.note همیشه آخرین توضیح (با تاریخ) است و فقط همان در ستون «توضیحات» اکسل نوشته می‌شود."""
    __tablename__ = "wosool_notes"

    id = Column(Integer, primary_key=True)
    person_id = Column(Integer, ForeignKey("wosool_people.id"), nullable=False, index=True)
    text = Column(Text, nullable=False)
    tag = Column(String)  # تماس گرفته شد | قول پرداخت داد | جواب نداد | شماره اشتباهه | سایر
    promise_date = Column(String)  # YYYY/MM/DD برای «قول پرداخت داد»
    source = Column(String, nullable=False, default="user")
    created_by = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime, server_default=func.now())
    original_text = Column(Text)
    edited_by = Column(Integer, ForeignKey("users.id"))
    edited_at = Column(DateTime)
    deleted = Column(Boolean, nullable=False, default=False)
    deleted_by = Column(Integer, ForeignKey("users.id"))
    deleted_at = Column(DateTime)


class DebtUpload(Base):
    """D-213: «انتشار بدهی کل» — آخرین اکسل کلی حسابداری (جدا از روند وصول). با هر آپلود قبلی پاک می‌شود."""
    __tablename__ = "debt_uploads"

    id = Column(Integer, primary_key=True)
    file_name = Column(String, nullable=False)
    rows = Column(Integer, nullable=False, default=0)
    total = Column(BigInteger, nullable=False, default=0)  # ریال
    matched_rows = Column(Integer, nullable=False, default=0)
    created_by = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime, server_default=func.now())


class DebtItem(Base):
    """D-213: یک قسط مانده از اکسل «انتشار بدهی کل»؛ case_id اگر با کد موسسه (یا نام یکتا) پیدا شد."""
    __tablename__ = "debt_items"

    id = Column(Integer, primary_key=True)
    upload_id = Column(Integer, ForeignKey("debt_uploads.id"), nullable=False, index=True)
    case_id = Column(Integer, ForeignKey("cases.id"), index=True)
    match = Column(String)  # code | previous_code | name | None
    term = Column(String)
    due_date = Column(String)  # YYYY/MM/DD
    amount = Column(BigInteger, nullable=False, default=0)  # ریال
    level = Column(String)  # معین
    raw_name = Column(String)  # تفصیلی، همان‌طور که در اکسل است
    code = Column(String)  # کد موسسه‌ی پیداشده در تفصیلی


class WosoolSnapshot(Base):
    """D-113: «عکس فوری» داشبورد وصول (تجمیع‌ها) روی سرور، مشترک بین همه‌ی کامپیوترها."""
    __tablename__ = "wosool_snapshots"

    id = Column(Integer, primary_key=True)
    ts = Column(BigInteger, nullable=False, unique=True)
    run_id = Column(Integer)
    data = Column(JSON, nullable=False)
    created_by = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime, server_default=func.now())


class Feedback(Base):
    """D-116: «گزارش اشکال / پیشنهاد» کاربران در دوره‌ی آزمایشی (از هر صفحه، با تصویر اختیاری)."""
    __tablename__ = "feedback"

    id = Column(Integer, primary_key=True)
    kind = Column(String, nullable=False, default="اشکال")  # اشکال | پیشنهاد | سؤال
    page = Column(String)
    text = Column(Text, nullable=False)
    image_path = Column(Text)
    status = Column(String, nullable=False, default="OPEN")  # OPEN | DONE
    reply = Column(Text)
    user_id = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime, server_default=func.now())
    done_by = Column(Integer, ForeignKey("users.id"))
    done_at = Column(DateTime)


class ExcelOutbox(Base):
    """D-123: صف تغییرهایی که باید در اکسل‌های موسسه نوشته شوند (excel_writeback)."""
    __tablename__ = "excel_outbox"
    id = Column(Integer, primary_key=True)
    payload = Column(Text, nullable=False)  # JSON: person_ids, case_ids, sp_ids, nids, codes, names
    created_at = Column(DateTime)
    done_at = Column(DateTime)
    attempts = Column(Integer, nullable=False, default=0)


class DailyReport(Base):
    """D-192: «گزارش کار روزانه» — هر کاربر دلخواه می‌نویسد؛ تاریخ و ساعت را خودِ سامانه می‌گذارد.
    مدیر، دسترسی کل و مهندس ناظر همه را می‌بینند؛ بقیه فقط گزارش‌های خودشان را."""
    __tablename__ = "daily_reports"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    text = Column(Text, nullable=False)
    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime)


class DistinctPeople(Base):
    """D-202: دو کد ملیِ هم‌نام که کاربر تأیید کرده دو نفر جدا هستند؛ هشدار «شاید تکراری» دیگر برایشان نمی‌آید.
    nid_a < nid_b (ترتیب ثابت تا هر جفت یک بار ثبت شود)."""
    __tablename__ = "distinct_people"
    id = Column(Integer, primary_key=True)
    nid_a = Column(String, nullable=False)
    nid_b = Column(String, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime, server_default=func.now())
    __table_args__ = (UniqueConstraint("nid_a", "nid_b", name="uq_distinct_pair"),)


# ---------------------------------------------------------------- D-206: سیستم امتحانات
class ExamTerm(Base):
    """D-206: یک ترم امتحانی (سال + مهر/بهمن). mode = حالت نمایشِ فعلی (آنلاین/حضوری)؛ داده‌ی هر حالت جداست
    و با عوض کردن حالت چیزی پاک نمی‌شود."""
    __tablename__ = "exam_terms"
    id = Column(Integer, primary_key=True)
    year = Column(Integer, nullable=False)
    term = Column(String, nullable=False)  # «مهر» | «بهمن»
    mode = Column(String, nullable=False, default="online")  # online | inperson
    created_at = Column(DateTime, server_default=func.now())
    __table_args__ = (UniqueConstraint("year", "term", name="uq_exam_term"),)


class ExamEntry(Base):
    """D-206: یک دانشجوی منتخب در یک ترم امتحانی، جدا برای هر حالت (آنلاین/حضوری).
    مبلغ پرداختی به تومان. رمزهای ریلاین و هم‌آوا فقط برای مسئول، مدیر و دسترسی کل."""
    __tablename__ = "exam_entries"
    id = Column(Integer, primary_key=True)
    term_id = Column(Integer, ForeignKey("exam_terms.id", ondelete="CASCADE"), nullable=False, index=True)
    mode = Column(String, nullable=False)  # online | inperson
    case_id = Column(Integer, ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True)
    responsible_id = Column(Integer, ForeignKey("users.id"))
    paid_amount = Column(BigInteger)  # تومان
    payment_status = Column(String)  # None | APPROVED | REJECTED
    payment_by = Column(String)
    payment_at = Column(DateTime)
    entry_card_path = Column(Text)  # برگه‌ی ورود به جلسه
    schedule_path = Column(Text)  # برگه‌ی ریلاین (چارت امتحانات)
    relyn_user = Column(String)
    relyn_pass = Column(String)
    hamava_user = Column(String)
    hamava_pass = Column(String)
    done = Column(Boolean)  # حضوری: ✅ انجام شد / ❌ انجام نشد / خالی
    done_by = Column(String)
    done_at = Column(DateTime)
    note = Column(Text)
    created_by = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime, server_default=func.now())
    items = relationship("ExamItem", cascade="all, delete-orphan", order_by="ExamItem.id")
    __table_args__ = (UniqueConstraint("term_id", "mode", "case_id", name="uq_exam_entry"),)


class ExamItem(Base):
    """D-206: یک امتحانِ دانشجو (آنلاین) از روی برگه‌ی ریلاین؛ ستون‌ها به ترتیب تاریخ و ساعت.
    done=True سبز؛ خالی و تاریخ گذشته = قرمز (فقط دسترسی کل سبزش می‌کند)."""
    __tablename__ = "exam_items"
    id = Column(Integer, primary_key=True)
    entry_id = Column(Integer, ForeignKey("exam_entries.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String, nullable=False)
    date = Column(String, nullable=False)  # شمسی YYYY/MM/DD
    time = Column(String)  # HH:MM
    done = Column(Boolean)
    done_by = Column(String)
    done_at = Column(DateTime)

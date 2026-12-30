"""
اسکیمای Pydantic (نسخه‌ی ۲) برای ورودی/خروجی API.

نکته: این پروژه pydantic>=2 و fastapi>=0.100 فرض می‌کند (به همین دلیل از
model_config = ConfigDict(from_attributes=True) استفاده شده، نه orm_mode قدیمی).
"""
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

LEVELS = ("01", "02", "03", "04", "05", "06", "07")
EducationSystem = Literal["علمی‌کاربردی", "غیرانتفاعی", "هردو", "ندارد"]
ApprovalStatus = Literal["PENDING", "APPROVED", "REJECTED"]

# ---------------------------------------------------------------- Agency

class AgencyCreate(BaseModel):
    code: str = Field(pattern=r"^\d{2}$")
    name: str


class AgencyOut(AgencyCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int


# ---------------------------------------------------------------- User

class UserCreate(BaseModel):
    full_name: str
    role: str  # کارشناس | مدیر | دسترسی_کل
    username: str  # طبق D-66: نام خودِ کاربر
    password: str = Field(min_length=6, max_length=72)  # طبق D-66: انتخابی خودِ کاربر، نه ادمین
    universities: Optional[list[str]] = None  # D-127: کارشناس ستادیِ این دانشگاه‌ها


class UserUpdate(BaseModel):
    """ویرایش توسط دسترسی‌کل (D-66)؛ همه‌ی فیلدها اختیاری‌اند، فقط آنچه فرستاده شود عوض می‌شود."""
    full_name: Optional[str] = None
    role: Optional[str] = None
    username: Optional[str] = None
    active: Optional[bool] = None
    password: Optional[str] = Field(default=None, min_length=6, max_length=72)  # D-97: رمز تازه هنگام ویرایش
    permissions: Optional[dict[str, bool]] = None  # D-117: دسترسی‌های جدا از نقش (کلیدهای auth.PERM_KEYS)
    universities: Optional[list[str]] = None  # D-127


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    full_name: str
    role: str
    username: str
    active: bool
    is_owner: Optional[bool] = False
    photo_v: int = 0  # D-103: ۰ = بدون عکس؛ وگرنه نسخه (برای تازه شدن تصویر)
    permissions: Optional[dict] = None  # D-117: تفاوت‌ها با نقش
    perms: dict = {}                    # D-117: دسترسی نهایی (نقش + تفاوت‌ها)
    universities: Optional[list[str]] = None  # D-127: کارشناس ستادیِ این دانشگاه‌ها

    @field_validator("is_owner", mode="before")
    @classmethod
    def _owner_bool(cls, v):
        return bool(v)


class ForgotPasswordRequest(BaseModel):
    username: str


class ForgotPasswordOut(BaseModel):
    """
    در نبود یک کانال واقعی ارسال (پیامک/ایمیل)، توکن مستقیم در پاسخ برمی‌گردد
    — این فقط برای توسعه/تست است. قبل از استفاده‌ی واقعی باید توکن از طریق
    پیامک یا ایمیل به خودِ کاربر فرستاده شود، نه در پاسخ API.
    """
    reset_token: str
    expires_at: datetime


class ResetPasswordRequest(BaseModel):
    reset_token: str
    new_password: str = Field(min_length=6, max_length=72)


# ---------------------------------------------------------------- Person

class PersonCreate(BaseModel):
    first_name: str
    last_name: str
    father_name: Optional[str] = None
    national_id: str = Field(min_length=8, max_length=12)
    id_number: Optional[str] = None
    id_series: Optional[str] = None
    birth_date: Optional[str] = Field(default=None, pattern=r"^\d{4}/\d{2}/\d{2}$")
    gender: Optional[Literal["مرد", "زن"]] = None
    phone_mobile: Optional[str] = None
    phone_landline: Optional[str] = None
    province: Optional[str] = None
    city: Optional[str] = None
    address: Optional[str] = None
    postal_code: Optional[str] = None
    email: Optional[str] = None
    # بقیه‌ی فیلدهای فرم ثبت‌نام (DATA_DICTIONARY بخش ۳)؛ داده‌ی حساس، همه اختیاری
    religion: Optional[str] = None
    quota: Optional[str] = None
    quota_months: Optional[int] = None
    quota_tracking_code: Optional[str] = None
    military_service_code: Optional[str] = None
    issued_from: Optional[str] = None
    disabilities: Optional[list[str]] = None
    foreign_nationality: Optional[str] = None
    passport_no: Optional[str] = None
    residence_card_no: Optional[str] = None
    education_info: Optional[dict] = None  # D-90


class NationalIdIn(BaseModel):
    """D-136: کد ملی واقعی جای کد ملی موقت (فقط وقتی شخص کد موقت دارد)."""
    national_id: str = Field(pattern=r"^\d{8,10}$")

    @field_validator("national_id")
    @classmethod
    def _pad(cls, v: str) -> str:
        # اکسل صفر اول کد ملی را حذف می‌کند (۹ رقم)؛ همان‌جا به ۱۰ رقم برمی‌گردد
        return v.zfill(10)


class PersonUpdate(BaseModel):
    """ویرایش شخص؛ فقط فیلدهای فرستاده‌شده عوض می‌شوند. کد ملی از این مسیر عوض نمی‌شود."""
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    father_name: Optional[str] = None
    id_number: Optional[str] = None
    id_series: Optional[str] = None
    birth_date: Optional[str] = Field(default=None, pattern=r"^\d{4}/\d{2}/\d{2}$")
    gender: Optional[Literal["مرد", "زن"]] = None
    phone_mobile: Optional[str] = None
    phone_landline: Optional[str] = None
    province: Optional[str] = None
    city: Optional[str] = None
    address: Optional[str] = None
    postal_code: Optional[str] = None
    email: Optional[str] = None
    religion: Optional[str] = None
    quota: Optional[str] = None
    quota_months: Optional[int] = None
    quota_tracking_code: Optional[str] = None
    military_service_code: Optional[str] = None
    issued_from: Optional[str] = None
    disabilities: Optional[list[str]] = None
    foreign_nationality: Optional[str] = None
    passport_no: Optional[str] = None
    residence_card_no: Optional[str] = None
    education_info: Optional[dict] = None  # D-90
    row_version: Optional[int] = None  # D-165: نسخه‌ای که کاربر باز کرده بود (ویرایش هم‌زمان)


class PersonOut(PersonCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    # D-136: کد ملی موقت (TMP + کد موسسه) بیشتر از ۱۲ کاراکتر است؛ خروجی نباید به سقف ورودی گیر کند
    national_id: str
    photo_path: Optional[str] = None
    nid_verified_by: Optional[str] = None  # D-165
    row_version: Optional[int] = 0


# ---------------------------------------------------------------- Case

class CaseCreate(BaseModel):
    person_id: int
    level: str = Field(pattern=r"^0[1-7]$")
    education_system: EducationSystem = "ندارد"
    advisor_id: int
    staff_officer_id: Optional[int] = None
    agency_id: Optional[int] = None  # اگر None باشد، پرونده‌ی مؤسسه است
    same_time_peyvaste: Optional[bool] = None  # D-62: فقط برای مقطع 05
    # D-88: پیش‌فرض «در سنجش» (دیپلم/مهارت مستقیم «فعال»)؛ بعد از قبولی با «انتقال به خدمات» فعال می‌شود
    status: Optional[Literal["SANJESH", "ACTIVE"]] = None
    # D-112: مقطع جدید = قرارداد و کد جدید؛ پرونده‌ی فعال قبلیِ همین شخص فارغ‌التحصیل اعلام می‌شود
    close_previous: bool = False


class CaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    note: Optional[str] = None  # D-133
    note_by: Optional[str] = None
    note_at: Optional[datetime] = None
    person_id: int
    institute_code: Optional[str] = None
    agency_id: Optional[int] = None
    agency_code: Optional[str] = None
    level: str
    education_system: EducationSystem
    advisor_id: int
    staff_officer_id: Optional[int] = None
    university_staff_ids: list[int] = []  # D-138: کارشناس‌های ستادیِ دانشگاه (اول تا سوم)
    folder_path: Optional[str] = None
    status: str
    same_time_peyvaste: Optional[bool] = None
    finance_approval: ApprovalStatus = "PENDING"
    manager_approval: ApprovalStatus = "PENDING"
    previous_codes: Optional[list[str]] = None  # D-160
    code_verified_by: Optional[str] = None  # D-165
    contract_verified_by: Optional[str] = None
    row_version: Optional[int] = 0


class CaseUpdate(BaseModel):
    """ویرایش پرونده: کارشناس ستادی دستی و قابل تغییر است (D-60)؛ کد و مقطع از این مسیر عوض نمی‌شوند."""
    staff_officer_id: Optional[int] = None
    advisor_id: Optional[int] = None  # D-127: کارشناس ستادی/مدیر کارشناس جذب را عوض می‌کند
    education_system: Optional[EducationSystem] = None
    same_time_peyvaste: Optional[bool] = None
    row_version: Optional[int] = None  # D-165: نسخه‌ای که کاربر باز کرده بود


class CaseListItem(BaseModel):
    """یک ردیف جدول پرونده‌ها (همراه با نام شخص و کارشناس‌ها و وضعیت مدارک)."""
    withdraw_pending: bool = False  # D-108
    sanjesh: Optional[dict] = None  # D-170: پرونده‌ی در سنجش: دانشگاه/رشته‌ی ردیف سنجش (فقط در summary)
    note: Optional[str] = None  # D-133: توضیح (ابر)
    note_by: Optional[str] = None
    note_at: Optional[datetime] = None
    can_edit: bool = False
    letters: int = 0  # D-134: تعداد عکس نامه‌ها
    previous_codes: Optional[list[str]] = None  # D-160
    id: int
    person_id: int
    full_name: str
    national_id: str
    phone: Optional[str] = None  # D-100: ستون شماره تماس در لیست پرونده‌ها
    gender: Optional[str] = None
    institute_code: Optional[str] = None
    agency_code: Optional[str] = None
    agency_id: Optional[int] = None
    agency_name: Optional[str] = None
    level: str
    education_system: str
    university: Optional[str] = None  # D-109: دانشگاهی که در آن قبول شده / درس می‌خواند
    entry_year: Optional[int] = None
    entry_term: Optional[str] = None
    status: str
    advisor_id: int
    advisor_name: Optional[str] = None
    staff_officer_id: Optional[int] = None
    staff_officer_name: Optional[str] = None
    docs_total: int = 0
    docs_missing: int = 0
    finance_approval: str
    manager_approval: str
    same_time_peyvaste: Optional[bool] = None
    created_at: Optional[datetime] = None
    student_id: Optional[str] = None  # شماره‌ی دانشجویی (یا دانش‌آموزی برای ۰۱/۰۷) از آخرین دوره‌ی خدمت
    birth_year: Optional[str] = None  # D-118: سال تولد (از تاریخ تولد شخص)


class CaseListOut(BaseModel):
    items: list[CaseListItem]
    total: int
    counts: dict[str, int]  # ACTIVE / GRADUATED / CANCELLED (با همان فیلترها، بدون فیلتر وضعیت)
    col_options: dict[str, list[str]] = {}  # D-117: مقدارهای ستون‌های قابل انتخاب برای فیلتر ستونی
    page: int = 1  # D-130: با focus، صفحه‌ی همان پرونده


class TermRecordIn(BaseModel):
    unit_selection_status: Literal["ثبت‌نشده", "انجام‌شد", "تأخیر"] = "ثبت‌نشده"
    exam_type: Optional[Literal["حضوری", "غیرحضوری", "یک‌روزه"]] = None
    note: Optional[str] = None


class TermRecordOut(TermRecordIn):
    model_config = ConfigDict(from_attributes=True)
    id: Optional[int] = None
    service_period_id: int
    term_label: str


class AllocateCodeRequest(BaseModel):
    """ورودی endpoint اختصاص کد (مرحله‌ی ۴ WORKFLOW.md)."""
    year: int = Field(ge=1390, le=1499)
    entry: Optional[str] = None  # '01' مهر | '02' بهمن — فقط برای کد موسسه لازم است


# ---------------------------------------------------------------- Contract / Payment plan

class ExtraPayment(BaseModel):
    """D-118: پرداخت دیگرِ پیش از اقساط (پیش‌پرداخت دوم/سوم، …)؛ از مانده کم می‌شود.
    D-119: «هزینه سنجش» (separate=True) جدا از مبلغ قرارداد است: فقط ثبت و چاپ می‌شود، از اقساط کم نمی‌شود."""
    title: str = Field(min_length=1, max_length=40)
    amount: int = Field(gt=0, description="ریال")
    date: str = Field(pattern=r"^\d{4}/\d{2}/\d{2}$")
    separate: bool = False
    ref: Optional[str] = Field(default=None, pattern=r"^(\d{4}|\d{6})$")  # D-189: شناسه‌ی پرداختِ همین پیش‌پرداخت

    @model_validator(mode="after")
    def _sanjesh_fee_is_separate(self):
        if "سنجش" in self.title:
            self.separate = True
        return self


class BuildPaymentPlanRequest(BaseModel):
    """دقیقاً هفت سؤال D-23؛ ورودی endpoint ساخت قرارداد+اقساط."""
    contract_type: Literal["دیپلم_و_مهارت", "دانشگاهی", "ارشد"]
    contract_date: str = Field(pattern=r"^\d{4}/\d{2}/\d{2}$")
    total_amount: int = Field(gt=0, description="ریال")
    discount: int = Field(default=0, ge=0)
    prepay_amount: int = Field(default=0, ge=0)
    prepay_date: Optional[str] = Field(default=None, pattern=r"^\d{4}/\d{2}/\d{2}$")
    payment_ref: Optional[str] = Field(default=None, pattern=r"^(\d{4}|\d{6})$")
    normal_installment: Optional[int] = Field(default=None, gt=0)
    installment_day: Optional[int] = Field(default=None, ge=1, le=29)
    extra_payments: list[ExtraPayment] = Field(default_factory=list, max_length=10)  # D-118
    first_offset: int = Field(default=1, ge=0, le=12)  # D-119: اولین قسط چند ماه بعد از آخرین پیش‌پرداخت (۰ = همان ماه)
    interval_months: int = Field(default=1, ge=1, le=3)  # D-175: ۱ هر ماه، ۲ یک ماه در میان، ۳ دو ماه در میان
    freeze_amount: Optional[int] = Field(default=None, gt=0)  # D-175/D-187: تنفس، همه‌ی قراردادها (ریال)
    resume_date: Optional[str] = Field(default=None, pattern=r"^\d{4}/\d{2}/\d{2}$")


class PaymentPlanRowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    seq: int
    kind: str
    title: Optional[str] = None  # D-118
    due_date: str
    amount: int
    is_exception: bool
    exception_reasons: Optional[list[str]] = None


class ContractOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    case_id: int
    contract_type: Literal["دیپلم_و_مهارت", "دانشگاهی", "ارشد"]
    contract_no: str
    contract_date: str
    total_amount: int
    discount: int
    prepay_amount: int
    prepay_date: Optional[str] = None
    payment_ref: Optional[str] = None
    normal_installment: Optional[int] = None
    installment_day: Optional[int] = None
    extra_payments: Optional[list[dict]] = None  # D-118
    first_offset: Optional[int] = None  # D-119
    interval_months: Optional[int] = None  # D-175
    freeze_amount: Optional[int] = None
    resume_date: Optional[str] = None
    payment_plan_rows: list[PaymentPlanRowOut] = []


# ---------------------------------------------------------------- Document

class DocumentCreate(BaseModel):
    doc_type: str
    file_path: Optional[str] = None
    uploaded_by: Optional[int] = None
    note: Optional[str] = None


class DocumentUpdate(BaseModel):
    """تغییر وضعیت مدرک در طول زمان (کامل شد / ناقص شد / تأیید / رد) — D-75."""
    status: Optional[Literal["MISSING", "UPLOADED", "VERIFIED", "REJECTED"]] = None
    file_path: Optional[str] = None
    note: Optional[str] = None
    updated_by: Optional[int] = None


class DocumentTypeCreate(BaseModel):
    name: str = Field(min_length=2)
    levels: Optional[list[str]] = None  # None = همه‌ی مقاطع
    gender: Optional[Literal["مرد", "زن"]] = None
    active: bool = True
    sort_order: int = 0
    note: Optional[str] = None
    personal: bool = False  # D-168: مال نفر است و در همه‌ی پرونده‌هایش مشترک


class DocumentTypeUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2)
    levels: Optional[list[str]] = None
    gender: Optional[Literal["مرد", "زن"]] = None
    active: Optional[bool] = None
    sort_order: Optional[int] = None
    note: Optional[str] = None
    personal: Optional[bool] = None


class DocumentTypeOut(DocumentTypeCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    personal: Optional[bool] = False


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    case_id: int
    doc_type: str
    status: str
    file_path: Optional[str] = None
    uploaded_at: Optional[datetime] = None
    note: Optional[str] = None
    page_count: int = 1  # D-118: شناسنامه ۵ صفحه
    uploaded_pages: list[int] = []
    shared_from: Optional[str] = None  # D-168: فایل از پرونده‌ی دیگرِ همین نفر (کدش)


# ---------------------------------------------------------------- ServicePeriod

class ServicePeriodCreate(BaseModel):
    entry_year: int
    entry_term: Literal["مهر", "بهمن"]
    level: str = Field(pattern=r"^0[1-7]$")
    education_system: EducationSystem = "ندارد"
    university_student_id: Optional[str] = None
    accepted_university: Optional[str] = None
    major: Optional[str] = None
    general_courses_responsible: Optional[str] = None  # D-139: فقط دیپلم (۰۱)
    skill_responsible: Optional[str] = None  # D-139: دیپلم (۰۱) و مهارت (۰۷)
    # D-161: اگر پرونده دوره‌ی خدمتِ باز دارد، با چه دلیلی بسته شود (فارغ‌التحصیل/تغییر رشته/تغییر دانشگاه/تغییر قرارداد/انصراف/سایر)
    close_previous_reason: Optional[str] = None
    close_previous_note: Optional[str] = None


class ServicePeriodOut(ServicePeriodCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    case_id: int
    status: str
    close_reason: Optional[str] = None  # D-161
    closed_at: Optional[datetime] = None
    row_version: Optional[int] = 0


# ---------------------------------------------------------------- Sanjesh

class SanjeshPeriodCreate(BaseModel):
    title: str
    level: Optional[str] = Field(default=None, pattern=r"^0[1-7]$")  # NULL برای غیر ارشد
    season: Literal["مهر", "بهمن", "سالانه_ارشد"]
    results_announce_at: Optional[datetime] = None


class SanjeshPeriodOut(SanjeshPeriodCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    excel_title: Optional[str] = None  # D-154
    similar: list[dict] = []  # D-154: لیست‌هایی که احتمالاً همین لیست‌اند (همان فصل، سال و نوع) ← ادغام


class PeriodMergeIn(BaseModel):
    target_id: int  # این لیست در لیست مقصد ادغام و حذف می‌شود


class SanjeshEntryCreate(BaseModel):
    full_name: str
    national_id: str
    phone: str
    person_id: Optional[int] = None
    case_id: Optional[int] = None
    tracking_no: Optional[str] = None
    file_no: Optional[str] = None
    level: Optional[str] = Field(default=None, pattern=r"^0[1-7]$")  # NULL برای ارشد (D-56)
    majors: Optional[list[str]] = []
    education_system: EducationSystem = "ندارد"
    # D-149: ۰۵ + هم‌زمان پیوسته: ثبت‌نام پیوسته جدا
    tracking_no_pv: Optional[str] = None
    file_no_pv: Optional[str] = None
    majors_pv: Optional[list[str]] = None
    # D-143: نظام «هردو»: شماره پیگیری/پرونده و رشته‌های علمی‌کاربردی (ستون‌های اصلی = غیرانتفاعی)
    tracking_no_ak: Optional[str] = None
    file_no_ak: Optional[str] = None
    majors_ak: Optional[list[str]] = None
    same_time_peyvaste: Optional[bool] = None
    advisor_id: int
    registration_status: Literal["در_انتظار", "انجام_شد", "کنسل_کرده"] = "در_انتظار"
    university: Optional[str] = None  # D-117: دانشگاه انتخابی (پیش از نتیجه)
    id_number: Optional[str] = None   # D-118: شماره شناسنامه
    birth_year: Optional[str] = None  # D-118: سال تولد


class SanjeshEntryUpdate(BaseModel):
    """همه اختیاری؛ فقط فیلدهای فرستاده‌شده عوض می‌شوند (PATCH)."""
    full_name: Optional[str] = None
    national_id: Optional[str] = None
    phone: Optional[str] = None
    person_id: Optional[int] = None
    case_id: Optional[int] = None
    tracking_no: Optional[str] = None
    file_no: Optional[str] = None
    level: Optional[str] = Field(default=None, pattern=r"^0[1-7]$")
    majors: Optional[list[str]] = None
    education_system: Optional[EducationSystem] = None
    # D-149: ۰۵ + هم‌زمان پیوسته: ثبت‌نام پیوسته جدا
    tracking_no_pv: Optional[str] = None
    file_no_pv: Optional[str] = None
    majors_pv: Optional[list[str]] = None
    # D-143: نظام «هردو»: شماره پیگیری/پرونده و رشته‌های علمی‌کاربردی (ستون‌های اصلی = غیرانتفاعی)
    tracking_no_ak: Optional[str] = None
    file_no_ak: Optional[str] = None
    majors_ak: Optional[list[str]] = None
    same_time_peyvaste: Optional[bool] = None
    advisor_id: Optional[int] = None
    registration_status: Optional[Literal["در_انتظار", "انجام_شد", "کنسل_کرده"]] = None
    university: Optional[str] = None
    id_number: Optional[str] = None
    birth_year: Optional[str] = None


class SanjeshEntryOut(SanjeshEntryCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    period_id: int
    result: Optional[str] = None
    result2: Optional[str] = None      # D-117: نتیجه‌ی دوره‌ی دوم
    passed: bool = False               # D-117: قبول‌شده (قابل انتقال به خدمات)
    failed: bool = False
    accepted_university: Optional[str] = None
    # محاسبه‌شده در لایه‌ی سرویس، نه ستون دیتابیس (SANJESH.md بخش ۳)؛ پیش‌فرض
    # False چون در model_validate(entry, from_attributes=True) این فیلد روی
    # خودِ مدل ORM وجود ندارد — روتر همیشه بعد از ساخت، مقدار واقعی را جایگزین می‌کند.
    is_complete: bool = False
    needs_alarm: bool = False          # D-48: کمتر از ۴۲ ساعت به نتایج و شماره‌ها خالی
    case_code: Optional[str] = None    # کد موسسه پرونده‌ی متصل؛ None = «کد موسسه ندارد»
    open_period: Optional[str] = None  # D-161: دوره‌ی خدمتِ بازِ پرونده (برای پرسیدن دلیل بستن هنگام انتقال)
    can_form_case: bool = False        # D-162: دکمه‌ی «تشکیل پرونده» برای این کاربر
    advisor_name: Optional[str] = None
    case_status: Optional[str] = None
    case_level: Optional[str] = None
    transferred_period_id: Optional[int] = None
    result_ak: Optional[str] = None          # D-144: نتیجه‌ی ثبت‌نام علمی‌کاربردی (نظام «هردو»)
    result2_ak: Optional[str] = None
    accepted_university_ak: Optional[str] = None
    result_pv: Optional[str] = None          # D-149: نتیجه‌ی ثبت‌نام پیوسته (۰۵ هم‌زمان پیوسته)
    result2_pv: Optional[str] = None
    accepted_university_pv: Optional[str] = None
    final_side: Optional[str] = None
    moved_to_period_id: Optional[int] = None  # D-151
    moved_to_title: Optional[str] = None
    can_move_next: bool = False
    passed_sides: list[str] = []             # D-144: «ga» / «ak» / «main» — ثبت‌نام‌های قبول‌شده
    can_transfer: bool = False               # D-144: مدیر، دسترسی کل یا کارشناس ستادیِ دانشگاه قبولی
    merged: bool = False                     # D-148: ردیف از قبل در لیست بود؛ فقط خانه‌های خالی پر شد
    withdraw_pending: bool = False     # D-108: درخواست کنسلی در انتظار تأیید
    note: Optional[str] = None         # D-128: توضیح
    note_by: Optional[str] = None
    note_at: Optional[datetime] = None
    can_edit: bool = False             # D-128: همین کاربر می‌تواند ویرایش کند (توضیح و …)


class TransferToServicesIn(BaseModel):
    """D-88: داوطلبِ قبول‌شده‌ی دارای پرونده → دوره‌ی خدمت تازه و پرونده «فعال»."""
    entry_year: int = Field(ge=1390, le=1499)
    entry_term: Literal["مهر", "بهمن"]
    level: Optional[str] = Field(default=None, pattern=r"^0[1-7]$")
    education_system: Optional[EducationSystem] = None
    accepted_university: Optional[str] = None
    major: Optional[str] = None
    university_student_id: Optional[str] = None
    side: Optional[Literal["ga", "ak", "pv", "main"]] = None  # D-144/D-149: کدام ثبت‌نام قبولی نهایی است
    close_previous_reason: Optional[str] = None  # D-161: دوره‌ی خدمتِ باز با چه دلیلی بسته شود
    close_previous_note: Optional[str] = None


# ---------------------------------------------------------------- فارغ‌التحصیلی / کنسلی (D-33، D-34)

class GraduateRequest(BaseModel):
    # D-76: اگر داده نشود، تاریخ امروز (شمسی، به وقت تهران) از ساعت سیستم گرفته می‌شود
    graduate_date: Optional[str] = Field(default=None, pattern=r"^\d{4}/\d{2}/\d{2}$")
    year: Optional[int] = Field(
        default=None, ge=1390, le=1499,
        description="سالِ پوشه‌ی «فارغ التحصیل ها»؛ پیش‌فرض سالِ شمسیِ امروز (D-76)",
    )
    service_period_id: Optional[int] = None  # پیش‌فرض: آخرین دوره‌ی فعال
    final: bool = Field(
        default=True,
        description="False یعنی فرد ادامه می‌دهد (مثل 05 → کارشناسی، D-63): پرونده ACTIVE می‌ماند",
    )


class GraduationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    case_id: int
    service_period_id: Optional[int] = None
    graduate_date: str
    copy_folder_path: Optional[str] = None


class CancelRequest(BaseModel):
    # D-76: اگر داده نشود، تاریخ امروز (شمسی، به وقت تهران) از ساعت سیستم گرفته می‌شود
    cancel_date: Optional[str] = Field(default=None, pattern=r"^\d{4}/\d{2}/\d{2}$")
    year: Optional[int] = Field(
        default=None, ge=1390, le=1499, description="سالِ پوشه‌ی «کنسلی ها»؛ پیش‌فرض سالِ شمسیِ امروز (D-76)",
    )
    cancel_reason: str = Field(min_length=3)
    rescission_letter_path: str = Field(description="مسیر فایل فسخ‌نامه‌ی امضاشده؛ اجباری (D-34)")


class CancellationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    case_id: int
    cancel_date: str
    cancel_reason: str
    previous_folder_path: Optional[str] = None
    rescission_letter_path: Optional[str] = None
    finance_approval: ApprovalStatus = "PENDING"
    manager_approval: ApprovalStatus = "PENDING"


# ---------------------------------------------------------------- اطلاعیه‌های سنجش (D-82)

class NewsSourceIn(BaseModel):
    name: str = Field(min_length=2)
    url: str = Field(pattern=r"^https?://")
    item_pattern: Optional[str] = None
    enabled: bool = True


class NewsSourceUpdate(BaseModel):
    name: Optional[str] = None
    url: Optional[str] = Field(default=None, pattern=r"^https?://")
    item_pattern: Optional[str] = None
    enabled: Optional[bool] = None


class NewsSourceOut(NewsSourceIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    last_checked_at: Optional[datetime] = None
    last_ok_at: Optional[datetime] = None
    last_error: Optional[str] = None
    last_found: Optional[int] = None


class NewsItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    source_id: int
    source_name: Optional[str] = None
    url: str
    title: str
    summary: Optional[str] = None
    published_date: Optional[str] = None
    dates: Optional[list[str]] = None
    key_date: Optional[str] = None
    days_left: Optional[int] = None
    topics: Optional[list[str]] = None
    exams: Optional[list[str]] = None
    levels: Optional[list[str]] = None
    relevant: bool
    important: bool
    urgent: bool
    first_seen_at: Optional[datetime] = None
    read_at: Optional[datetime] = None


class NewsListOut(BaseModel):
    items: list[NewsItemOut]
    total: int
    counts: dict[str, int]


class SanjeshPeriodUpdate(BaseModel):
    title: Optional[str] = None
    results_announce_at: Optional[datetime] = None


class MoveNextIn(BaseModel):
    """D-151: انتقال یک ردیف سنجش به یک دوره‌ی سنجش دیگر."""
    period_id: int



class FormCaseIn(BaseModel):
    """D-162: تشکیل پرونده از لیست سنجش: ادامه با پرونده‌ی موجود، یا پرونده‌ی تازه با نوع قرارداد."""
    mode: Literal["continue", "new"]
    case_id: Optional[int] = None
    contract_level: Optional[str] = Field(default=None, pattern=r"^0[1-7]$")
    entry_year: Optional[int] = Field(default=None, ge=1390, le=1499)
    entry_term: Optional[Literal["مهر", "بهمن"]] = None
    issue_code: bool = True

-- =====================================================================
-- MOSA-ERP — schema.sql (v0.1)
-- پیاده‌سازی DATABASE_SCHEMA.md روی PostgreSQL (D-37)
-- ترتیب جدول‌ها بر اساس وابستگی FK چیده شده تا CREATE TABLE بدون خطا اجرا شود.
-- =====================================================================

BEGIN;

-- ---------------------------------------------------------------------
-- نوع تاریخ شمسی
-- ---------------------------------------------------------------------
-- !! نکته‌ی حیاتی: همه‌ی تاریخ‌های کاربردی این پروژه شمسی‌اند (قرارداد، اقساط،
-- تولد، سنجش، ...). نوع DATE خودِ PostgreSQL میلادی است و برای تاریخ شمسی
-- غلط می‌افتد (مثلاً نمی‌تواند 1405/12/29 را بپذیرد چون اسفند میلادی ۲۹ روز
-- ندارد). به همین دلیل یک Domain متنی با الگوی ثابت تعریف می‌شود؛ اعتبارسنجی
-- واقعی (ماه ۱۲، کبیسه، ممنوعیت روز ۳۰/۳۱ قسط) همان‌طور که تا الان بوده در
-- installment_engine.py/code_engine.py انجام می‌شود، نه در دیتابیس.
CREATE DOMAIN jalali_date AS TEXT
    CHECK (VALUE ~ '^[0-9]{4}/[0-9]{2}/[0-9]{2}$');

-- ---------------------------------------------------------------------
-- ENUM ها
-- ---------------------------------------------------------------------
CREATE TYPE gender_t            AS ENUM ('مرد', 'زن');
CREATE TYPE level_t             AS ENUM ('01','02','03','04','05','06','07');
CREATE TYPE entry_term_t        AS ENUM ('مهر', 'بهمن');
CREATE TYPE education_system_t  AS ENUM ('علمی‌کاربردی', 'غیرانتفاعی', 'هردو', 'ندارد');
CREATE TYPE case_status_t       AS ENUM ('SANJESH', 'ACTIVE', 'GRADUATED', 'CANCELLED');  -- D-88: SANJESH = منتظر قبولی سنجش
CREATE TYPE service_status_t    AS ENUM ('خدمات', 'فارغ‌التحصیل', 'انصراف');
CREATE TYPE term_label_t        AS ENUM ('ترم۱','ترم۲','ترم۳','ترم۴','تابستان۱','تابستان۲');
CREATE TYPE unit_status_t       AS ENUM ('ثبت‌نشده', 'انجام‌شد', 'تأخیر');
CREATE TYPE exam_type_t         AS ENUM ('حضوری', 'غیرحضوری', 'یک‌روزه');
CREATE TYPE contract_type_t     AS ENUM ('دیپلم_و_مهارت', 'دانشگاهی', 'ارشد');
CREATE TYPE row_kind_t          AS ENUM ('prepay', 'installment');
CREATE TYPE doc_status_t        AS ENUM ('MISSING', 'UPLOADED', 'VERIFIED', 'REJECTED');
CREATE TYPE sanjesh_season_t    AS ENUM ('مهر', 'بهمن', 'سالانه_ارشد');
CREATE TYPE registration_status_t AS ENUM ('در_انتظار', 'انجام_شد', 'کنسل_کرده');
CREATE TYPE sanjesh_result_t    AS ENUM ('قبول', 'مجوز', 'مجاز', 'مجازشم', 'مردود');  -- همه جز مردود یعنی مجاز (D-79)
CREATE TYPE user_role_t         AS ENUM ('کارشناس', 'مالی', 'مدیر', 'دسترسی_کل');  -- D-84: + مالی
CREATE TYPE approval_status_t   AS ENUM ('PENDING', 'APPROVED', 'REJECTED');  -- تأیید مالی/مدیر (SANJESH.md بخش ۹)

-- ---------------------------------------------------------------------
-- جدول‌های پایه (بدون وابستگی به بقیه)
-- ---------------------------------------------------------------------

CREATE TABLE agencies (
    id          SERIAL PRIMARY KEY,
    code        CHAR(2) NOT NULL UNIQUE,              -- 01، 02، 03 ...
    name        TEXT NOT NULL                          -- تات، لرستان، نمایندگی ۳
);

CREATE TABLE users (
    id                      SERIAL PRIMARY KEY,
    full_name               TEXT NOT NULL,
    role                    user_role_t NOT NULL,
    username                TEXT NOT NULL UNIQUE,         -- طبق D-66: نام خودِ کاربر
    password_hash           TEXT NOT NULL,
    active                  BOOLEAN NOT NULL DEFAULT TRUE,
    reset_token             TEXT UNIQUE,                   -- فراموشی پسورد (D-66)
    reset_token_expires     TIMESTAMPTZ,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE people (
    id                      SERIAL PRIMARY KEY,
    first_name              TEXT NOT NULL,
    last_name               TEXT NOT NULL,
    father_name             TEXT,
    national_id             TEXT NOT NULL UNIQUE,
    id_number               TEXT,
    id_series               TEXT,
    birth_date              jalali_date,
    gender                  gender_t,
    religion                TEXT,
    phone_mobile            TEXT,
    phone_landline          TEXT,
    province                TEXT,
    city                    TEXT,
    address                 TEXT,
    postal_code             TEXT,
    quota                   TEXT,
    quota_months            INT,
    quota_tracking_code     TEXT,
    military_service_code   TEXT,
    issued_from             TEXT,                           -- «صادره از» قرارداد
    education_info          JSONB,                          -- D-90: سوابق تحصیلی/انتخاب رشته
    disabilities            TEXT[],
    foreign_nationality     TEXT,
    passport_no             TEXT,
    residence_card_no       TEXT,
    email                   TEXT,
    photo_path              TEXT,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
-- cases — قلب سیستم
-- ---------------------------------------------------------------------

CREATE TABLE cases (
    id                  SERIAL PRIMARY KEY,
    person_id           INT NOT NULL REFERENCES people(id),
    institute_code      CHAR(11) UNIQUE,                -- CODE_RULES.md — تا تشکیل‌نشدن پرونده NULL (D-53)
    agency_id           INT REFERENCES agencies(id),
    agency_code         CHAR(10) UNIQUE,
    level               level_t NOT NULL,                -- مقطع اولیه‌ی پرونده
    education_system    education_system_t NOT NULL DEFAULT 'ندارد',
    advisor_id          INT NOT NULL REFERENCES users(id),      -- کارشناسِ جذب، ثابت
    staff_officer_id    INT REFERENCES users(id),               -- کارشناس ستادی، دستی/قابل تغییر
    folder_path         TEXT,
    status              case_status_t NOT NULL DEFAULT 'ACTIVE',
    same_time_peyvaste  BOOLEAN,                         -- فقط برای level='05' معنا دارد (D-62)
    -- تأیید مالی و مدیر (D-71): تا هر دو APPROVED نشوند، ثبت‌نام/تشکیل پرونده نهایی نیست
    finance_approval    approval_status_t NOT NULL DEFAULT 'PENDING',
    manager_approval    approval_status_t NOT NULL DEFAULT 'PENDING',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT case_has_one_code CHECK (
        NOT (institute_code IS NOT NULL AND agency_code IS NOT NULL)
    ),
    CONSTRAINT peyvaste_only_for_05 CHECK (
        same_time_peyvaste IS NULL OR level = '05'
    )
);

CREATE INDEX idx_cases_person ON cases(person_id);
CREATE INDEX idx_cases_advisor ON cases(advisor_id);
CREATE INDEX idx_cases_status ON cases(status);

-- ---------------------------------------------------------------------
-- service_periods و term_records
-- ---------------------------------------------------------------------

CREATE TABLE service_periods (
    id                      SERIAL PRIMARY KEY,
    case_id                 INT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    entry_year              INT NOT NULL,                -- سال شمسی، مثلاً 1405
    entry_term              entry_term_t NOT NULL,
    level                   level_t NOT NULL,             -- می‌تواند با cases.level فرق کند (کاردانی→کارشناسی)
    education_system        education_system_t NOT NULL DEFAULT 'ندارد',
    university_student_id   TEXT,                         -- شماره‌ی دانشجویی رسمی (D-58)، فرمت آزاد
    accepted_university     TEXT,                         -- نام دقیق دانشگاه/واحد
    major                   TEXT,
    status                  service_status_t NOT NULL DEFAULT 'خدمات',
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_service_periods_case ON service_periods(case_id);
CREATE INDEX idx_service_periods_year ON service_periods(entry_year, entry_term);

CREATE TABLE term_records (
    id                      SERIAL PRIMARY KEY,
    service_period_id       INT NOT NULL REFERENCES service_periods(id) ON DELETE CASCADE,
    term_label              term_label_t NOT NULL,
    unit_selection_status   unit_status_t NOT NULL DEFAULT 'ثبت‌نشده',
    exam_type               exam_type_t,
    note                    TEXT,
    UNIQUE (service_period_id, term_label)
);

-- ---------------------------------------------------------------------
-- contracts و payment_plan_rows
-- ---------------------------------------------------------------------

CREATE TABLE contracts (
    id                  SERIAL PRIMARY KEY,
    case_id             INT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    contract_type       contract_type_t NOT NULL,
    contract_no         TEXT NOT NULL,                   -- مشتق از کد، هرگز دستی (D-11)
    contract_date       jalali_date NOT NULL,
    total_amount        BIGINT NOT NULL CHECK (total_amount > 0),       -- ریال
    discount             BIGINT NOT NULL DEFAULT 0 CHECK (discount >= 0),
    prepay_amount       BIGINT NOT NULL DEFAULT 0 CHECK (prepay_amount >= 0),
    prepay_date         jalali_date,
    payment_ref         TEXT CHECK (payment_ref IS NULL OR payment_ref ~ '^[0-9]{4}$|^[0-9]{6}$'),  -- D-23
    normal_installment  BIGINT CHECK (normal_installment IS NULL OR normal_installment > 0),
    installment_day     INT CHECK (installment_day IS NULL OR (installment_day BETWEEN 1 AND 29)),  -- D-27
    pdf_path            TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT discount_lt_total CHECK (discount < total_amount)
);

CREATE INDEX idx_contracts_case ON contracts(case_id);

CREATE TABLE payment_plan_rows (
    id                  SERIAL PRIMARY KEY,
    contract_id         INT NOT NULL REFERENCES contracts(id) ON DELETE CASCADE,
    seq                 INT NOT NULL,                    -- 0 = پیش‌پرداخت
    kind                row_kind_t NOT NULL,
    due_date            jalali_date NOT NULL,
    amount              BIGINT NOT NULL CHECK (amount > 0),
    is_exception        BOOLEAN NOT NULL DEFAULT FALSE,
    exception_reasons   TEXT[],
    UNIQUE (contract_id, seq),
    CONSTRAINT no_day_30_31 CHECK (
        kind = 'prepay' OR substring(due_date FROM 9 FOR 2) NOT IN ('30', '31')
    )  -- پشتیبان دوم؛ منبع اصلیِ این قاعده installment_engine.py است (D-27).
);

CREATE INDEX idx_payment_rows_contract ON payment_plan_rows(contract_id);

-- ---------------------------------------------------------------------
-- documents
-- ---------------------------------------------------------------------

-- فهرست قابل‌ویرایش مدارک لازم (D-75)؛ موقع ساخت پرونده برای هر نوع فعالِ منطبق
-- یک ردیف MISSING در documents ساخته می‌شود.
CREATE TABLE document_types (
    id          SERIAL PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    levels      level_t[],                               -- NULL یعنی همه‌ی مقاطع
    gender      gender_t,                                -- NULL یعنی همه
    active      BOOLEAN NOT NULL DEFAULT TRUE,
    sort_order  INT NOT NULL DEFAULT 0,
    note        TEXT
);

CREATE TABLE documents (
    id              SERIAL PRIMARY KEY,
    case_id         INT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    doc_type        TEXT NOT NULL,                       -- عکس، کارت ملی، پایان خدمت، مدرک تحصیلی، ریز نمرات، ...
    status          doc_status_t NOT NULL DEFAULT 'MISSING',
    file_path       TEXT,
    uploaded_at     TIMESTAMPTZ,
    uploaded_by     INT REFERENCES users(id),
    note            TEXT
);

CREATE INDEX idx_documents_case ON documents(case_id);
CREATE INDEX idx_documents_status ON documents(status);

-- ---------------------------------------------------------------------
-- cancellations و graduations
-- ---------------------------------------------------------------------

CREATE TABLE cancellations (
    id                      SERIAL PRIMARY KEY,
    case_id                 INT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    cancel_date             jalali_date NOT NULL,
    cancel_reason           TEXT NOT NULL,
    previous_folder_path    TEXT,
    rescission_letter_path  TEXT,
    -- تأیید مالی و مدیر (D-71): تا هر دو APPROVED نشوند، کنسلی نهایی نیست (می‌ماند در آلارم)
    finance_approval        approval_status_t NOT NULL DEFAULT 'PENDING',
    manager_approval        approval_status_t NOT NULL DEFAULT 'PENDING',
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE graduations (
    id                  SERIAL PRIMARY KEY,
    case_id             INT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    service_period_id   INT REFERENCES service_periods(id),
    graduate_date       jalali_date NOT NULL,
    copy_folder_path    TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
-- sanjesh_periods و sanjesh_entries
-- ---------------------------------------------------------------------

CREATE TABLE sanjesh_periods (
    id                      SERIAL PRIMARY KEY,
    title                   TEXT NOT NULL,                -- «لیست سنجش بهمن ۱۴۰۵»
    level                   level_t,                       -- NULL برای غیر-ارشد (یک لیست چندمقطعی)
    season                  sanjesh_season_t NOT NULL,
    results_announce_at     TIMESTAMPTZ,                   -- برای آلارم ۴۲ ساعته
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE sanjesh_entries (
    id                      SERIAL PRIMARY KEY,
    period_id               INT NOT NULL REFERENCES sanjesh_periods(id) ON DELETE CASCADE,
    person_id               INT REFERENCES people(id),
    case_id                 INT REFERENCES cases(id),       -- اختیاری (D-53)
    full_name               TEXT NOT NULL,
    national_id             TEXT NOT NULL,
    phone                   TEXT NOT NULL,
    tracking_no             TEXT,                           -- تا ۴۲ ساعت قبل از نتایج می‌تواند خالی باشد
    file_no                 TEXT,
    level                   level_t,                        -- NULL برای ارشد (D-56)
    majors                  TEXT[],
    education_system        education_system_t NOT NULL DEFAULT 'ندارد',
    same_time_peyvaste      BOOLEAN,                        -- فقط مربوط به level='05' (D-62)
    advisor_id              INT NOT NULL REFERENCES users(id),
    registration_status     registration_status_t NOT NULL DEFAULT 'در_انتظار',
    result                  sanjesh_result_t,
    transferred_period_id   INT REFERENCES service_periods(id),  -- D-88: انتقال به لیست خدمات انجام شد
    accepted_university     TEXT,                           -- فقط اگر نتیجه مجاز باشد (هر چیزی جز مردود؛ D-59، D-79)
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT accepted_university_requires_result CHECK (
        accepted_university IS NULL OR (result IS NOT NULL AND result <> 'مردود')
    )
);

CREATE INDEX idx_sanjesh_entries_period ON sanjesh_entries(period_id);
CREATE INDEX idx_sanjesh_entries_case ON sanjesh_entries(case_id);
CREATE INDEX idx_sanjesh_entries_national_id ON sanjesh_entries(national_id);

-- یادداشت: «ناقص بودن» ردیف سنجش (SANJESH.md بخش ۳) یک قاعده‌ی چندفیلدی و
-- وابسته به زمان (۴۲ ساعت مانده به نتایج) است؛ به‌جای CHECK constraint، در
-- Backend محاسبه و به‌عنوان یک ستون/پرچم مجازی (is_complete) به فرانت داده می‌شود.

-- ---------------------------------------------------------------------
-- audit_log
-- ---------------------------------------------------------------------

CREATE TABLE audit_log (
    id              BIGSERIAL PRIMARY KEY,
    user_id         INT REFERENCES users(id),
    entity_type     TEXT NOT NULL,                        -- 'cases' | 'contracts' | 'documents' | ...
    entity_id       INT NOT NULL,
    action          TEXT NOT NULL,                        -- 'CODE_ASSIGNED' | 'FOLDER_CREATED' | ...
    detail          JSONB,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_audit_entity ON audit_log(entity_type, entity_id);
CREATE INDEX idx_audit_user ON audit_log(user_id);

COMMIT;

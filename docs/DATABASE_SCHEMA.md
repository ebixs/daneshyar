# DATABASE_SCHEMA — طراحی اولیه‌ی دیتابیس (فاز ۹)

**نسخه:** 0.1 (پیش‌نویس اول) · **مسیر پیشنهادی:** `03_DATABASE/schema/` · **پایه:** PostgreSQL (D-37)

این سند همه‌ی تصمیم‌های `DECISIONS.md` را به جدول تبدیل می‌کند. نوع داده‌ها راهنمای کلی‌اند؛ جزئیات دقیق (طول رشته، ایندکس) در فاز پیاده‌سازی می‌آید. هر جدول یک `id` عددی خودکار دارد که نوشته نشده مگر نکته‌ای داشته باشد.

## نقشه‌ی کلی روابط

```text
people (شخص) ──1:N── cases (پرونده) ──1:N── service_periods (دوره‌ی خدمت) ──1:N── term_records
                         │                         │
                         ├──1:N── contracts ──1:N── payment_plan_rows
                         ├──1:N── documents
                         ├──0:1── cancellation
                         └──0:N── graduations

sanjesh_periods ──1:N── sanjesh_entries ──0:1── cases (اختیاری)
agencies ──1:N── cases (وقتی پرونده مال نمایندگی باشد)
users ──1:N── cases (advisor_id، staff_officer_id)
(همه‌ی جدول‌های بالا) ──*── audit_log
```

## ۱. `people` — شخص

اطلاعات هویتی که یک‌بار ثبت می‌شود و بین چند پرونده (اگر فرد چند دوره تحصیلی داشت) مشترک است.

| ستون | نوع | توضیح |
|---|---|---|
| `id` | PK | |
| `first_name`, `last_name`, `father_name` | text | |
| `national_id` | text, unique | کد ملی |
| `id_number`, `id_series` | text | شماره/سری شناسنامه |
| `birth_date` | date (شمسی) | |
| `gender` | enum | مرد/زن |
| `religion` | text | |
| `phone_mobile`, `phone_landline` | text | |
| `province`, `city`, `address`, `postal_code` | text | |
| `quota`, `quota_months`, `quota_tracking_code` | text/int | سهمیه (فاز ۷ دیکشنری) |
| `military_service_code` | text | |
| `disabilities` | text[] | چندگزینه‌ای |
| `foreign_nationality`, `passport_no`, `residence_card_no` | text | شرطی |
| `email` | text | |
| `photo_path` | text | برای پروفایل (D-20) |

## ۲. `cases` — پرونده (هسته‌ی مرکزی سیستم)

هر پرونده = یک کد (مؤسسه یا نمایندگی)، طبق `CODE_RULES.md`. کد هرگز عوض نمی‌شود (D-12).

| ستون | نوع | توضیح |
|---|---|---|
| `id` | PK | |
| `person_id` | FK → people | |
| `institute_code` | text, unique, nullable | ۱۱ رقمی؛ تا وقتی پرونده تشکیل نشده NULL (D-53) |
| `agency_id` | FK → agencies, nullable | اگر پرونده‌ی نمایندگی است |
| `agency_code` | text, unique, nullable | ۱۰ رقمی |
| `level` | enum(01..07) | مقطعِ **اولیه‌ی** پرونده؛ برای 05 بعداً در `service_periods` سطح واقعی هر دوره جدا ثبت می‌شود |
| `education_system` | enum | علمی‌کاربردی/غیرانتفاعی/— (برای 01،07،04 که تکی است) |
| `advisor_id` | FK → users | کارشناسِ جذب (ثابت) |
| `staff_officer_id` | FK → users, nullable | کارشناس ستادی (دستی، قابل تغییر) |
| `folder_path` | text | مسیر پوشه‌ی فعلی، طبق `FILE_STRUCTURE.md` |
| `status` | enum | SANJESH (در سنجش، D-88) / ACTIVE / GRADUATED / CANCELLED |
| `same_time_peyvaste` | bool, nullable | فقط برای level=05 (D-62): هم‌زمان در پیوسته هم ثبت‌نام شده؟ |
| `created_at` | timestamp | |

قاعده‌ی D-31/D-32: `folder_path` همیشه از `institute_code`/`agency_code` + `level` + نام فرد ساخته می‌شود؛ کارشناس چیزی را دستی جابه‌جا نمی‌کند.

## ۳. `service_periods` — دوره‌ی خدمت (D-63، برای همه‌ی مقاطع، نه فقط 05)

هر پرونده حداقل یک دوره دارد؛ فقط پرونده‌ی نوع 05 معمولاً بیش از یکی دارد.

| ستون | نوع | توضیح |
|---|---|---|
| `id` | PK | |
| `case_id` | FK → cases | |
| `entry_year`, `entry_term` | int, enum(مهر/بهمن) | |
| `level` | enum | ممکن است با `cases.level` فرق کند (کاردانی→کارشناسی) |
| `education_system` | enum | مخصوص همین دوره |
| `university_student_id` | text, nullable | شماره‌ی دانشجویی رسمی دانشگاه (D-58)؛ فرمت آزاد |
| `accepted_university` | text, nullable | نام دقیق دانشگاه/واحد (از سنجش می‌آید یا مستقیم) |
| `major` | text | رشته |
| `status` | enum | خدمات(فعال) / فارغ‌التحصیل / انصراف |
| `created_at` | timestamp | |

## ۴. `term_records` — پیگیری ترم‌به‌ترم (D-61)

| ستون | نوع | توضیح |
|---|---|---|
| `id` | PK | |
| `service_period_id` | FK → service_periods | |
| `term_label` | enum | ترم۱..۴، تابستان۱، تابستان۲ |
| `unit_selection_status` | enum | ثبت‌نشده/انجام‌شد/تأخیر |
| `exam_type` | enum, nullable | حضوری/غیرحضوری/یک‌روزه |
| `note` | text | |

## ۵. `contracts` — قرارداد

| ستون | نوع | توضیح |
|---|---|---|
| `id` | PK | |
| `case_id` | FK → cases | |
| `contract_type` | enum | دیپلم‌ومهارت / دانشگاهی / ارشد (D-13) |
| `contract_no` | text | مشتق‌شده از کد، هرگز دستی (D-11) |
| `contract_date` | date | |
| `total_amount`, `discount`, `prepay_amount` | bigint (ریال) | |
| `prepay_date` | date, nullable | |
| `payment_ref` | text(4|6), nullable | D-23 |
| `normal_installment` | bigint, nullable | |
| `installment_day` | int(1-29), nullable | D-27 |
| `pdf_path` | text | فایل نهایی چاپ‌شده |
| `created_at` | timestamp | |

## ۶. `payment_plan_rows` — ردیف‌های اقساط (خروجی `installment_engine.py`)

| ستون | نوع | توضیح |
|---|---|---|
| `id` | PK | |
| `contract_id` | FK → contracts | |
| `seq` | int | ۰=پیش‌پرداخت |
| `kind` | enum | prepay/installment |
| `due_date` | date | |
| `amount` | bigint (ریال) | |
| `is_exception` | bool | |
| `exception_reasons` | text[] | amount_higher/lower، date_esfand/farvardin |

## ۷. `documents` — مدارک (D-17)

| ستون | نوع | توضیح |
|---|---|---|
| `id` | PK | |
| `case_id` | FK → cases | |
| `doc_type` | text | عکس، کارت ملی، پایان خدمت، مدرک تحصیلی، ریز نمرات، … |
| `status` | enum | MISSING(پیش‌فرض)/UPLOADED/VERIFIED/REJECTED |
| `file_path` | text, nullable | |
| `uploaded_at`, `uploaded_by` | timestamp, FK→users | |
| `note` | text | |

**`document_types`** (D-75): فهرست قابل‌ویرایش مدارک لازم — `id`، `name` (یکتا)، `levels` (مقاطع؛ NULL = همه)، `gender` (NULL = همه)، `active`، `sort_order`، `note`. موقع ساخت پرونده، برای هر نوع فعالِ منطبق یک ردیف `MISSING` در `documents` ساخته می‌شود.

## ۸. `cancellations` / `graduations` (D-33، D-34)

**`cancellations`:** `id`، `case_id`، `cancel_date`، `cancel_reason`، `previous_folder_path`، `rescission_letter_path`.
**`graduations`:** `id`، `case_id`، `service_period_id`، `graduate_date`، `copy_folder_path` (چون فارغ‌التحصیلی کپی است نه انتقال، D-33).

## ۹. `sanjesh_periods` / `sanjesh_entries` (`SANJESH.md`)

**`sanjesh_periods`:** `id`، `title` (لیست سنجش <ماه> <سال>)، `level` (NULL برای غیر ارشد)، `season` (مهر/بهمن/سالانه-ارشد)، `results_announce_at` (برای آلارم ۴۲ ساعته).

**`sanjesh_entries`:**

| ستون | نوع | توضیح |
|---|---|---|
| `id` | PK | |
| `period_id` | FK → sanjesh_periods | |
| `person_id` | FK → people, nullable | اگر شخص از قبل در سیستم بوده |
| `case_id` | FK → cases, nullable | فقط اگر پرونده از قبل داشت (D-53) |
| `full_name`, `national_id`, `phone` | text | حتی بدون person_id هم مستقیم ثبت می‌شود |
| `tracking_no`, `file_no` | text, nullable | تا ۴۲ ساعت قبل از نتایج خالی می‌ماند |
| `level` | enum, nullable | NULL برای ارشد (D-56) |
| `majors` | text[] | |
| `education_system` | enum | علمی‌کاربردی/غیرانتفاعی/هردو |
| `same_time_peyvaste` | bool | فقط مربوط به level=05 (D-62) |
| `advisor_id` | FK → users | |
| `registration_status` | enum | در انتظار/انجام‌شد/کنسل‌کرده |
| `result` | enum, nullable | قبول / مجوز (هر دو مجاز، D-71) / مردود |
| `accepted_university` | text, nullable | فقط اگر نتیجه قبول یا مجوز باشد (D-59، D-71) |
| `is_complete` | computed/bool | از روی فیلدهای بالا محاسبه می‌شود (`SANJESH.md` بخش ۳) |

## ۱۰. `agencies`، `users`، `audit_log`

**`agencies`:** `id`، `code`(۰۱/۰۲/۰۳..)، `name` (نمایندگی ۱/نمایندگی ۲/نمایندگی ۳).

**`users`:** `id`، `full_name`، `role`(کارشناس/مدیر/دسترسی‌کل)، `username`، `password_hash`، `active`.

**`audit_log`:** `id`، `user_id`، `entity_type`، `entity_id`، `action`، `detail`، `created_at` — فاز ۲۹ نقشه راه؛ هر تغییر روی هر جدول بالا اینجا ثبت می‌شود.

## ۱۱. نکات باقی‌مانده برای پیاده‌سازی (نه ابهام مفهومی)

- `institute_code` و `agency_code` باید با `code_engine.py` تولید/اعتبارسنجی شوند، نه مستقیم در دیتابیس.
- `payment_plan_rows` باید با `installment_engine.py` ساخته شود و قبل از ذخیره از `verify()` رد شود.
- ساخت/جابه‌جایی `folder_path` (در `cases`، `cancellations`، `graduations`) از طریق Local Agent انجام می‌شود، نه SQL مستقیم.
- `is_complete` در `sanjesh_entries` بهتر است یک ستون محاسبه‌شده (generated column) یا در لایه‌ی Backend باشد، نه ورودی دستی.

## ۱۲. پیاده‌سازی واقعی

این سند حالا به‌صورت DDL واقعی در `schema.sql` (۱۵ جدول، PostgreSQL؛ `document_types` در 1405/07/20 اضافه شد) نوشته شده است. یک نکته‌ی مهم در همان فایل مستند شده و اینجا هم تکرار می‌شود:

> **تاریخ‌ها شمسی‌اند.** نوع `DATE` خودِ PostgreSQL میلادی است و برای تاریخ شمسی (مثلاً اسفند ۲۹ یا ۳۰ روزه) درست کار نمی‌کند. برای همین یک نوع متنی `jalali_date` (الگوی `YYYY/MM/DD`) تعریف شده و همه‌ی تاریخ‌های کاربردی (تولد، قرارداد، پیش‌پرداخت، سررسید قسط، فسخ، فارغ‌التحصیلی) از همین نوع استفاده می‌کنند. اعتبارسنجی واقعی تقویم (کبیسه، قانون روز ۳۰/۳۱) همچنان در `installment_engine.py` و `code_engine.py` انجام می‌شود؛ دیتابیس فقط فرمت ظاهری را چک می‌کند.

## ۱۳. سؤال برای تأیید

آیا این ساختار (۱۴ جدول در `schema.sql`) در همین سطح جزئیات کافیه، یا میخوای قبلش یکی‌یکی روی جدول‌ها با هم دقیق‌تر بریم؟

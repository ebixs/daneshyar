<div align="center">

<img src="docs/banner.svg" alt="Daneshyar — دانشیار" width="100%">

# دانشیار · Daneshyar

**سامانه‌ی جامع مدیریت دانشجو برای موسسات آموزشی و مشاوره‌ی تحصیلی**
از اولین تماس داوطلب تا روز فارغ‌التحصیلی — در یک سامانه، فارسی، راست‌به‌چپ و با تاریخ شمسی.

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](#)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110%2B-009688?logo=fastapi&logoColor=white)](#)
[![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)](#)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-ready-4169E1?logo=postgresql&logoColor=white)](#)
[![SQLite](https://img.shields.io/badge/SQLite-default-003B57?logo=sqlite&logoColor=white)](#)
[![Tests](https://img.shields.io/badge/tests-69%20suites%20passing-2ea44f)](#-کیفیت-و-تست)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![RTL](https://img.shields.io/badge/UI-Persian%20%C2%B7%20RTL%20%C2%B7%20Jalali-0e7490)](#)

[فارسی](#-چرا-دانشیار) · [English](#-english) · [نصب سریع](#-نصب-و-اجرا-در-۲-دقیقه) · [معماری](#-معماری)

</div>

---

## ✨ چرا دانشیار؟

موسسه‌های مشاوره و آموزش تحصیلی معمولاً کارشان را با ده‌ها فایل اکسل، پوشه‌های پراکنده‌ی مدارک، قراردادهای Word و دفترهای قسط پیش می‌برند. نتیجه‌اش آشناست: **اطلاعات تکراری و متناقض، مدرکی که پیدا نمی‌شود، قسطی که یادمان رفت، و داوطلبی که بین دو کارشناس گم شد.**

دانشیار همه‌ی این‌ها را در یک جا جمع می‌کند:

| بدون دانشیار | با دانشیار |
|---|---|
| هر کارشناس یک اکسل جدا دارد | یک پرونده‌ی واحد برای هر دانشجو، با تاریخچه‌ی کامل |
| قرارداد دستی تایپ می‌شود | قرارداد و فرم‌ها با یک کلیک، از روی اطلاعات پرونده، در Word و PDF |
| قسط‌ها در دفتر یا ذهن | جدول اقساط خودکار، بدهی به‌روز و تطبیق با اکسل حسابداری |
| مدارک در پوشه‌های بی‌نام | بایگانی منظم، با فهرست مدارک لازم برای هر مقطع |
| «این آدم قبلاً ثبت شده بود؟» | تشخیص خودکار افراد تکراری و کد ملی نامعتبر |
| پشتیبان؟ کدام پشتیبان؟ | پشتیبان روزانه‌ی خودکار از دیتابیس و همه‌ی مدارک |

> این پروژه ابتدا به‌صورت اختصاصی برای یک موسسه‌ی مشاوره و آموزش تحصیلی ساخته شد و ماه‌ها در کار روزانه‌ی واقعی — با بیش از هزار پرونده‌ی دانشجویی — استفاده شده است. اکنون نسخه‌ی عمومی آن، بدون هیچ داده یا اطلاعات اختصاصی، در اختیار همه قرار می‌گیرد.

---

## 🚀 قابلیت‌ها

### 🎓 چرخه‌ی کامل دانشجو
```
داوطلب سنجش ──▶ ثبت‌نام ──▶ قرارداد و اقساط ──▶ پیگیری ترم‌به‌ترم ──▶ فارغ‌التحصیلی ──▶ بایگانی
                                    │
                                    └──▶ انصراف / کنسلی (با فسخ‌نامه و تسویه)
```
- **مدیریت دوره‌های سنجش:** ثبت داوطلبان هر دوره، انتخاب رشته، آمار قبولی و تبدیل داوطلب به دانشجو با یک کلیک.
- **پرونده‌ی واحد برای هر شخص:** یک نفر می‌تواند چند پرونده داشته باشد (دیپلم ← کاردانی ← کارشناسی…)؛ اطلاعات شخصی یک بار ثبت می‌شود.
- **پیگیری ترم‌به‌ترم:** وضعیت هر ترم، امتحانات، دوره‌های خدمت و یادآوری کارهای عقب‌افتاده.
- **فارغ‌التحصیلی هوشمند:** آخرین مدرک تحصیلی شخص خودکار به‌روز می‌شود تا قرارداد مقطع بعدی درست پر شود.
- **سوابق تحصیلی ساخت‌یافته:** دیپلم، کاردانی، کارشناسی و… با معدل، تاریخ و محل اخذ — و هشدار وقتی مدرک لازم برای مرحله‌ی فعلی ناقص است.

### 💰 مالی و وصول مطالبات
- **موتور قسط‌بندی:** پیش‌پرداخت، تعداد و فاصله‌ی اقساط، و جدول خودکار.
- **موتور وصول مطالبات:** تطبیق اکسل حسابداری با پرونده‌ها، گزارش مغایرت، فهرست بدهکاران و داشبورد مدیریتی.
- **انتشار بدهی کل:** حسابداری یک اکسل بارگذاری می‌کند و بدهی به‌روز هر دانشجو در سربرگ پرونده‌اش دیده می‌شود.
- **کدگذاری داوطلبان:** کد یکتای ساخت‌یافته بر اساس مقطع و نمایندگی؛ کدهای صادرشده هرگز دوباره صادر نمی‌شوند.

### 📄 اسناد و بایگانی
- **تولید خودکار قرارداد و فرم‌ها** در Word از روی قالب، و نمایش PDF.
- **چک‌لیست مدارک** برای هر مقطع و جنسیت؛ وضعیت «رسیده / نرسیده» برای هر مدرک.
- **بایگانی پوشه‌ای:** هر پرونده یک پوشه‌ی منظم روی دیسک؛ اتصال پوشه‌های قدیمی و همگام‌سازی با اکسل.
- **ورود و خروجی اکسل:** ورود انبوه از اکسل‌های قدیمی و نوشتن تغییرات به اکسل (برای تیم‌هایی که هنوز به اکسل عادت دارند).

### 🏷️ مخصوص موسسه‌ی شما
- **مشخصات موسسه از داخل سامانه:** «تنظیمات ← مشخصات موسسه»: نام، شماره ثبت، نشانی، تلفن و لوگوی سربرگ؛ بلافاصله روی قرارداد، فرم ثبت‌نام و فیش اقساط می‌نشیند.
- **قالب قرارداد عمومی، قابل شخصی‌سازی:** یک قالب قرارداد آماده داخل سامانه هست؛ اگر قرارداد خودتان را می‌خواهید، فایل Word خودتان را با جای‌نگهدارهایی مثل `{{نام_موسسه}}`، `{{نام_کامل}}` و `{{مبلغ_کل}}` در پوشه‌ی `TEMPLATES_DIR` بگذارید — شکل و قلم فایل شما دست نمی‌خورد.
- **مهر و امضا:** تصویر مهر یک بار بارگذاری می‌شود و پس از تأیید مالی و مدیر، خودکار روی اسناد می‌نشیند.

### 🧹 کیفیت داده
- **داشبورد کیفیت داده:** کد ملی موقت یا نامعتبر، پرونده‌ی بدون قرارداد یا کارشناس، سوابق تحصیلی ناقص، تلفن خالی.
- **اعتبارسنجی کد ملی** با الگوریتم رقم کنترل.
- **تشخیص افراد تکراری** با ادغام یا «جدا اعلام کردن» دو نفر.

### 👥 تیم و امنیت
- **نقش‌ها:** کارشناس، مالی، مدیر، دسترسی کل و ناظر (فقط‌خواندنی) — به‌اضافه‌ی دسترسی‌های قابل تنظیم برای هر نفر.
- **هر کارشناس پرونده‌های خودش را ویرایش می‌کند**؛ مدیر همه را.
- **گزارش کامل تغییرات (Audit log):** چه کسی، چه زمانی، چه چیزی را عوض کرد.
- **قفل خوش‌بینانه (row version):** اگر دو نفر هم‌زمان یک پرونده را ویرایش کنند، تغییر هیچ‌کس بی‌صدا پاک نمی‌شود.
- **گزارش روزانه‌ی کارشناسان** و صفحه‌ی تأییدها.

### 🛟 آسودگی خیال
- **پشتیبان خودکار روزانه** از دیتابیس (۱۴ روز آخر) و آینه‌ی کامل بایگانی مدارک — قابل تنظیم روی هارد اکسترنال.
- **اطلاعیه‌های سنجش:** خواندن خودکار اخبار، برچسب‌گذاری موضوع و استخراج مهلت‌ها با تاریخ شمسی.
- **اجرای یک‌کلیکی:** آیکون دسکتاپ روی ویندوز و مک؛ بدون نیاز به دانش فنی برای کارمندان.
- **راهنمای داخل سامانه** برای کاربران.

---

## 🏗️ معماری

```mermaid
flowchart LR
    subgraph Client["🖥️ مرورگر — React 18 + Vite (RTL، تاریخ شمسی)"]
        UI[صفحه‌ها: داشبورد، پرونده‌ها، سنجش، وصول، بایگانی، گزارش‌ها…]
    end

    subgraph API["⚙️ Backend — FastAPI"]
        R[۳۰+ Router<br/>auth · cases · people · contracts · sanjesh · wosool · archive …]
        E[موتورهای منطق خالص<br/>code · installment · doc · form · edu · folder · news · wosool]
        S[services<br/>log_action · check_version · checklists]
    end

    DB[(SQLite پیش‌فرض<br/>PostgreSQL در Production)]
    FS[[📁 بایگانی مدارک روی دیسک]]
    BK[[🛟 پشتیبان روزانه]]
    XL[[📊 اکسل / Word / PDF]]

    UI -- REST + JWT --> R
    R --> S --> DB
    R --> E
    E --> XL
    R --> FS
    DB -. هر روز .-> BK
    FS -. آینه .-> BK
```

```mermaid
stateDiagram-v2
    [*] --> SANJESH: ثبت داوطلب
    SANJESH --> ACTIVE: ثبت‌نام و قرارداد
    ACTIVE --> DORMANT: وقفه
    DORMANT --> ACTIVE: بازگشت
    ACTIVE --> GRADUATED: فارغ‌التحصیلی
    ACTIVE --> CANCELLED: انصراف / فسخ
    GRADUATED --> [*]
    CANCELLED --> [*]
```

### 🧠 تصمیم‌های مهندسی

- **موتورهای منطق خالص:** منطق کسب‌وکار (کدگذاری، قسط‌بندی، تولید سند، سوابق تحصیلی، وصول) در ماژول‌های `engines/` و بدون وابستگی به شبکه یا دیتابیس است؛ هر کدام خودآزمایی دارد و جدا تست می‌شود.
- **«خسته‌کننده» به‌عمد:** FastAPI + SQLAlchemy 2 + Pydantic 2 + React، بدون فریم‌ورک‌های عجیب. یک برنامه‌نویس تازه در یک روز راه می‌افتد.
- **SQLite برای شروع، PostgreSQL برای رشد:** موسسه‌ی کوچک بدون نصب هیچ سرویسی شروع می‌کند؛ ابزار مهاجرت `tools/migrate_to_postgres.py` آماده است.
- **حفظ داده بر هر چیز:** هیچ مسیری داده را بی‌صدا بازنویسی نمی‌کند؛ ادغام افراد، تغییر کد ملی و حذف، همه ثبت و قابل ردگیری‌اند.
- **تصمیم‌های شماره‌دار:** هر قابلیت در کد با یک شماره‌ی تصمیم (`D-xxx`) علامت خورده و تستی هم‌نام دارد (`tests/test_dxxx.py`)؛ «چرا این‌طور است؟» از روی کد و تستش پیدا می‌شود.
- **حالت پایدار و توسعه:** روی کامپیوتر کاربران، سامانه بدون reload اجرا می‌شود؛ برنامه‌نویس با یک فایل `.dev` حالت توسعه را روشن می‌کند.

---

## ⚡ نصب و اجرا در ۲ دقیقه

**پیش‌نیاز:** Python 3.11+ و Node.js 18+

### ساده‌ترین راه (ویندوز / مک)
روی `start.bat` (ویندوز) یا `start.command` (مک) دوبار کلیک کنید. سامانه بسته‌ها را نصب می‌کند، Backend را روشن می‌کند و صفحه را در مرورگر باز می‌کند.
برای آیکون دسکتاپ: `launcher/install-shortcut.bat` یا `launcher/install-shortcut.command`.

### دستی
```bash
git clone https://github.com/ebixs/daneshyar.git
cd daneshyar

# Backend
cd backend
python -m venv .venv && source .venv/bin/activate   # ویندوز: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload                         # http://127.0.0.1:8000/docs

# Frontend (ترمینال دوم)
cd frontend
npm install && npm run dev                            # http://localhost:5173
```

### تنظیمات مهم (متغیرهای محیطی)

| متغیر | کار | پیش‌فرض |
|---|---|---|
| `DATABASE_URL` | آدرس دیتابیس | `sqlite:///mosa_erp.db` |
| `FILES_ROOT` | پوشه‌ی بایگانی مدارک | کنار پروژه |
| `BACKUP_DIR` | مقصد پشتیبان روزانه (مثلاً هارد اکسترنال) | `last back up` |
| `BACKUP_HOUR` | ساعت پشتیبان روزانه | `16` |
| `AUTO_BACKUP` | خاموش/روشن کردن پشتیبان | `1` |
| `TEMPLATES_DIR` | پوشه‌ی قالب‌های Word خود موسسه (اختیاری) | `backend/templates` |

---

## 🧪 کیفیت و تست

```bash
cd backend
python run_tests.py          # همه‌ی تست‌ها
python -m tests.test_auth    # یا تک‌تک
```

- **۶۹ مجموعه تست** — هر کدام روی یک دیتابیس و پوشه‌ی موقتِ جدا، با داده‌ی ساختگی.
- تست‌ها کل API را از ورود و نقش‌ها تا تولید قرارداد، ورود اکسل، بایگانی و پشتیبان پوشش می‌دهند.

---

## 📁 ساختار پروژه

```
daneshyar/
├── backend/
│   ├── app/
│   │   ├── routers/        # ۳۰+ endpoint گروه‌بندی‌شده
│   │   ├── engines/        # منطق خالص کسب‌وکار
│   │   ├── assets/         # قالب فرم‌ها و داشبورد وصول
│   │   ├── models.py · schemas.py · services.py · auth.py
│   │   └── auto_backup.py
│   ├── tests/              # ۶۹ مجموعه تست
│   └── tools/              # مهاجرت به PostgreSQL، پاک‌سازی داده
├── frontend/src/
│   ├── pages/              # ۱۹ صفحه
│   ├── components/
│   └── lib/
├── launcher/               # آیکون دسکتاپ و پشتیبان
├── docs/                   # مستندات طراحی، دیتابیس و گردش کار
└── start.bat · start.command
```

---

## 🗺️ نقشه‌ی راه

- [x] چرخه‌ی کامل دانشجو، قرارداد و اقساط
- [x] وصول مطالبات و انتشار بدهی کل
- [x] کیفیت داده، تشخیص تکراری‌ها، سوابق تحصیلی
- [x] پشتیبان خودکار و حالت پایدار
- [x] تنظیمات برند (نام، مشخصات و لوگوی موسسه از داخل سامانه)
- [ ] داده‌ی نمونه‌ی ساختگی برای دمو
- [ ] رابط انگلیسی
- [ ] استقرار Docker

---

## 🤝 مشارکت

Issue و Pull Request خوش‌آمدند. قبل از تغییر بزرگ، یک Issue باز کنید. هر قابلیت تازه یک تست هم‌نام می‌خواهد.

**هرگز داده‌ی واقعی دانشجو را در Issue، تست یا commit قرار ندهید.**

## 📜 مجوز

[MIT](LICENSE) — آزاد برای استفاده، تغییر و استفاده‌ی تجاری.

<div align="center">

ساخته‌شده با ❤️ توسط **مهندس ابراهیم سلیمی**

</div>

---

## 🌍 English

**Daneshyar** is an open-source student-lifecycle ERP for education and academic-consulting institutes — Persian UI, right-to-left, Jalali calendar.

It replaces scattered spreadsheets, Word contracts and paper ledgers with one system that covers the whole journey: **exam applicants → enrollment → contract & installments → term-by-term tracking → graduation → archive**.

It was first built in-house for a real institute and has run its daily operations with 1,000+ student files. This public edition contains no institutional data.

### Highlights
- **Student lifecycle:** exam periods, enrollment, multiple cases per person, term tracking, graduation that updates the person's education record.
- **Finance:** installment engine, receivables reconciliation against accounting spreadsheets, live debt per student, structured applicant codes that are never reissued.
- **Documents:** one-click contracts and forms (Word/PDF) — a built-in generic template, or your own Word file with `{{placeholders}}`; institute name, address and logo set from the Settings page; per-level document checklists, folder-based archive, Excel import/write-back.
- **Data quality:** national-ID checksum validation, duplicate detection with merge/mark-distinct, missing-data dashboard.
- **Team & security:** roles (advisor, finance, manager, full access, read-only supervisor) with per-user permission overrides, full audit log, optimistic locking with row versions.
- **Peace of mind:** daily automatic backup of the database and a full mirror of the document archive, one-click desktop launcher, stable/dev run modes.

### Stack
FastAPI · SQLAlchemy 2 · Pydantic 2 · React 18 · Vite 5 · SQLite (default) / PostgreSQL · openpyxl · python-docx · pandas · bcrypt

### Quick start
```bash
cd backend && pip install -r requirements.txt && uvicorn app.main:app --reload
cd frontend && npm install && npm run dev
```

### Engineering
Pure business-logic engines with no I/O, 69 isolated test suites, numbered design decisions (`D-xxx` markers in the code, each with a matching test), and a "boring by design" stack that a new developer can pick up in a day.

### License
[MIT](LICENSE) · Built by **Ebrahim Salimi**

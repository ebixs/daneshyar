"""
نقطه‌ی ورود FastAPI.

اجرا برای توسعه:
    uvicorn app.main:app --reload

این فایل جدول‌ها را در SQLite محلی (یا هر DATABASE_URL دیگری) در لحظه‌ی
بالا آمدن می‌سازد — فقط برای توسعه مناسب است. برای Production باید از Alembic
(یا مستقیم schema.sql روی PostgreSQL) استفاده شود، نه create_all.
"""
import os

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import models
from .database import Base, _install_excel_hooks, add_missing_columns, engine, relax_contract_discount, relax_not_null, sync_pg_enums
from .database import SessionLocal
from .routers import (
    agencies, cases, contracts, dashboard, document_types, documents, news, people, sanjesh, service_periods, terms, users,
)
from . import auth, auto_backup, excel_writeback, news_service
from .routers import archive, audit, auth_routes, files, generate, purge, reports, feedback, settings_routes, system_info, universities, withdrawals, wosool, graduates
from .services import install_doc_sharing, seed_document_types
from .routers import lifecycle, data_quality, daily_reports, exams, debt
from .routers.lifecycle import cancel_approval_router

_install_excel_hooks()
install_doc_sharing(SessionLocal)  # D-168: مدارک شخصی بین پرونده‌های یک نفر مشترک
app = FastAPI(
    title="سامانه جامع موسسه دانشیار — API",
    version="0.1.0",
    description="پیاده‌سازی اولیه بر اساس DATABASE_SCHEMA.md و WORKFLOW.md",
)


# رابط کاربری React (پوشه‌ی frontend) در حالت توسعه روی پورت ۵۱۷۳ اجرا می‌شود.
# روی شبکه‌ی محلی موسسه آدرس‌های دیگر را با FRONTEND_ORIGINS (جدا با ویرگول) اضافه کنید.
_origins = [o.strip() for o in os.getenv(
    "FRONTEND_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
).split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware, allow_origins=_origins, allow_credentials=True,
    allow_methods=["*"], allow_headers=["*"],
)


@app.on_event("startup")
def on_startup():
    Base.metadata.create_all(bind=engine)
    add_missing_columns()  # D-93: ستون‌های تازه روی دیتابیس قدیمی، بدون پاک کردن داده
    sync_pg_enums()  # D-166: مقدارهای تازه‌ی Enum در PostgreSQL
    relax_contract_discount()  # D-203: تخفیف مدیریت = مبلغ کل
    relax_not_null("withdrawals", "person_id")  # D-119: کنسلی/راکدِ اکسل بدون کد ملی
    with SessionLocal() as db:
        seed_document_types(db)
        auth.ensure_owner(db)  # D-94
        from . import services as _svc
        _svc.migrate_sanjesh_results(db)  # D-117
        _svc.migrate_arshad_terms(db)  # D-118
        _svc.migrate_id_pages(db)  # D-122
        _svc.migrate_staff_role(db)  # D-128
        _svc.migrate_sanjesh_university_text(db)  # D-128
        _svc.migrate_gender_docs(db)  # D-130
        _svc.ensure_schools_row(db)  # D-139
        _svc.migrate_school_documents(db)  # D-139
        _svc.migrate_personal_doc_types(db)  # D-168
        _svc.migrate_finished_cases(db)  # D-148
        _svc.unlink_mismatched_sanjesh_cases(db)  # D-156
        from .identity_repair import repair_temp_duplicates
        repair_temp_duplicates(db)  # D-167: ثبت موقتِ همان نفرِ دارای کد ملی واقعی ← یکی
        from . import wosool_people as _wp
        _wp.migrate_notes(db)  # D-212: توضیح فعلی هر نفر ← اولین ردیف تاریخچه
        news_service.seed_sources(db)
    # D-82: پایش اطلاعیه‌های سنجش در پس‌زمینه (NEWS_POLL_MINUTES=0 خاموشش می‌کند)
    news_service.start_poller(SessionLocal)
    excel_writeback.start_worker(SessionLocal)  # D-123: تغییرهای سامانه → اکسل‌های موسسه
    auto_backup.start_scheduler()  # D-126: پشتیبان خودکار هر روز ساعت ۱۶


# D-84: همه‌ی مسیرها جز /auth و /health ورود لازم دارند
_user = [Depends(auth.require_user)]
_case = [Depends(auth.require_user), Depends(auth.case_guard)]  # تغییر پرونده فقط با دسترسی
_settings = [Depends(auth.require_user), Depends(auth.manager_writes)]

app.include_router(auth_routes.router)
app.include_router(agencies.router, dependencies=_settings)
app.include_router(users.router, dependencies=_user)
app.include_router(people.router, dependencies=_user)
app.include_router(data_quality.router, dependencies=_user)  # D-165
app.include_router(cases.router, dependencies=_case)
app.include_router(lifecycle.router, dependencies=_case)
app.include_router(cancel_approval_router, dependencies=_user)
app.include_router(contracts.router, dependencies=_case)
app.include_router(contracts.preview_router, dependencies=_user)
app.include_router(documents.router, dependencies=_case)
app.include_router(document_types.router, dependencies=_settings)
app.include_router(service_periods.router, dependencies=_case)
app.include_router(terms.router, dependencies=_case)
app.include_router(sanjesh.router, dependencies=_user)
app.include_router(dashboard.router, dependencies=_user)
app.include_router(news.router, dependencies=_user)
app.include_router(audit.router)
app.include_router(files.router, dependencies=_case)
app.include_router(generate.router, dependencies=_case)
app.include_router(reports.router)
app.include_router(settings_routes.router)
app.include_router(archive.router)
app.include_router(purge.router, dependencies=_user)
app.include_router(purge.entry_router, dependencies=_user)
app.include_router(withdrawals.router, dependencies=_user)  # D-108
app.include_router(universities.router, dependencies=_user)  # D-110
app.include_router(system_info.router)  # D-112
app.include_router(feedback.router)  # D-116
app.include_router(daily_reports.router)  # D-192
app.include_router(exams.router)  # D-206: سیستم امتحانات
app.include_router(graduates.router, dependencies=_user)  # D-130
app.include_router(graduates.case_router, dependencies=_case)
app.include_router(wosool.router)  # D-113: فقط مالی، مدیر، دسترسی کل
app.include_router(debt.router)  # D-213: انتشار بدهی کل (آپلود مالی؛ دیدن بدهی پرونده همه‌ی کارکنان)


APP_VERSION = "1405.10.22"  # D-94: باید با frontend/src/lib/version.js یکی باشد


@app.get("/health")
async def health():  # D-178: بدون threadpool؛ حتی زیر بار جواب می‌دهد
    return {"status": "ok", "version": APP_VERSION}

"""
خلاصه‌ی داشبورد اصلی: کارت‌های شاخص، آلارم‌ها، نمودار ثبت‌نام ماهانه،
عملکرد کارشناس جذب و ستادی (D-64) و آخرین پرونده‌ها.
"""
from collections import Counter

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import auth, models, services
from ..database import get_db
from .cases import case_year, load_all_cases, to_list_item

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

JALALI_MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
                 "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]


def _jalali_month_of(dt):
    t = services.from_utc(dt)
    y, m, _ = services.gregorian_to_jalali(t.year, t.month, t.day)
    return y, m


def _no_university(db, items) -> dict:
    from .cases import _fill_universities
    _fill_universities(db, items)
    live = [it for it in items if it.status in ("SANJESH", "ACTIVE") and it.level not in ("01", "07")]
    return {"cases": sum(1 for it in live if not it.university),
            "no_staff": sum(1 for it in live if it.university and not it.staff_officer_id)}


PROBLEM_LIMIT = 200  # D-137: حداکثر تعداد ردیفی که در داشبورد فهرست می‌شود (شمارش کامل است)


def _case_problems(c: models.Case) -> list[str]:
    """D-137: دلیل‌های ناقص بودن یک پرونده‌ی فعال/در سنجش، به فارسی."""
    reasons = []
    p = c.person
    if p is not None:
        if services.is_temp_national_id(p.national_id):
            reasons.append("کد ملی موقت")
        if not (p.first_name or "").strip() or not (p.last_name or "").strip() or "؟" in (p.first_name or "") + (p.last_name or ""):
            reasons.append("نام یا فامیل ناقص")
        if not (p.phone_mobile or "").strip():
            reasons.append("شماره موبایل ندارد")
    if not c.institute_code:
        reasons.append("کد موسسه ندارد")
    missing = sum(1 for d in c.documents if d.status == "MISSING")
    if missing:
        reasons.append(f"{missing} مدرک ناقص")
    if c.advisor is None or not c.advisor.active or c.advisor.full_name.startswith("ثبت از اکسل"):
        reasons.append("کارشناس مشخص نیست")
    return reasons


def _problem_cases(cases: list[models.Case]) -> dict:
    found = []
    for c in cases:
        if c.status not in ("ACTIVE", "SANJESH"):
            continue
        reasons = _case_problems(c)
        if reasons:
            found.append({
                "case_id": c.id,
                "name": f"{c.person.first_name} {c.person.last_name}" if c.person else "",
                "national_id": c.person.national_id if c.person else "",
                "level": c.level,
                "reasons": reasons,
            })
    found.sort(key=lambda x: (-len(x["reasons"]), x["name"]))
    return {"total": len(found), "items": found[:PROBLEM_LIMIT]}


def _jseries(jdates, months) -> list[int]:
    """تاریخ‌های شمسی متنی (۱۴۰۵/۰۹/۱۰) ← تعداد هر ماه"""
    cnt = Counter()
    for d in jdates:
        parts = None
        if d:
            t = str(d).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")).replace("-", "/").split("/")
            parts = (int(t[0]), int(t[1])) if len(t) >= 2 and t[0].isdigit() and t[1].isdigit() else None
        if parts:
            cnt[(parts[0], parts[1])] += 1
    return [cnt.get(ym, 0) for ym in months]


@router.get("/summary")
def summary(db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    cases = load_all_cases(db)
    see_all = auth.can(me, "view_all") or auth.can(me, "edit_all_cases")
    if not see_all:  # D-127: داشبورد کارشناس فقط دانشجوهای خودش
        cases = [c for c in cases if auth.in_scope(me, c)]
    items = [to_list_item(c) for c in cases]
    status_counts = Counter(c.status for c in cases)
    this_year = services.today_jalali()[0]

    # ---- مدارک
    active = [it for it in items if it.status == "ACTIVE"]
    missing_counter = Counter(
        d.doc_type for c in cases if c.status == "ACTIVE" for d in c.documents if d.status == "MISSING"
    )

    # ---- تأییدها
    pending_cases = [it for it in items if "PENDING" in (it.finance_approval, it.manager_approval)]
    pending_cancels = (
        db.query(models.Cancellation)
        .filter((models.Cancellation.finance_approval == "PENDING") | (models.Cancellation.manager_approval == "PENDING"))
        .count()
    ) + db.query(models.Withdrawal).filter_by(status="PENDING").count()  # D-108
    if not see_all:
        pending_cancels = 0

    # ---- سنجش: جدیدترین دوره
    sanjesh = None
    period = db.query(models.SanjeshPeriod).order_by(models.SanjeshPeriod.id.desc()).first()
    alarm_total = 0
    for p in db.query(models.SanjeshPeriod).all():
        alarm_total += sum(1 for e in p.active_entries if services.sanjesh_needs_alarm(e, p) and (see_all or auth.can_view_entry(me, e)))
    if period:
        entries = [e for e in period.active_entries if see_all or auth.can_view_entry(me, e)]
        hours_left = None
        if period.results_announce_at:
            hours_left = round((services.as_tehran(period.results_announce_at) - services.now_tehran()).total_seconds() / 3600)
        sanjesh = {
            "id": period.id,
            "title": period.title,
            "hours_left": hours_left,
            "total": len(entries),
            "incomplete": sum(1 for e in entries if not services.sanjesh_entry_is_complete(e, period)),
            "cancelled": sum(1 for e in entries if e.registration_status == "کنسل_کرده"),
            "alarm": sum(1 for e in entries if services.sanjesh_needs_alarm(e, period)),
        }

    # ---- نمودار: پرونده‌های ساخته‌شده در ۶ ماه شمسی اخیر
    ty, tm, _ = services.today_jalali()
    months = []
    y, m = ty, tm
    for _ in range(6):
        months.append((y, m))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    months.reverse()
    created = Counter(_jalali_month_of(c.created_at) for c in cases if c.created_at)
    monthly = [{"year": y, "month": m, "label": JALALI_MONTHS[m - 1], "count": created.get((y, m), 0)} for y, m in months]

    # ---- عملکرد کارشناس‌ها (D-64)
    users = db.query(models.User).filter_by(active=True).all()
    if not see_all:
        users = [u for u in users if u.id == me.id]
    s_entries = db.query(models.SanjeshEntry).all()
    advisors = []
    for u in users:
        recruited = [c for c in cases if c.advisor_id == u.id]
        mine_s = [e for e in s_entries if e.advisor_id == u.id and (e.result or e.result2)]
        accepted = sum(1 for e in mine_s if services.sanjesh_passed(e))
        row = {
            "user_id": u.id,
            "name": u.full_name,
            "role": u.role,
            "recruited_total": len(recruited),
            "recruited_this_year": sum(1 for c in recruited if case_year(c) == this_year),
            "staff_active": sum(1 for c in cases if c.staff_officer_id == u.id and c.status == "ACTIVE"),
            "sanjesh_results": len(mine_s),
            "acceptance_rate": round(accepted * 100 / len(mine_s)) if mine_s else None,
        }
        if row["recruited_total"] or row["staff_active"] or row["sanjesh_results"]:
            advisors.append(row)
    advisors.sort(key=lambda r: (-r["recruited_this_year"], -r["recruited_total"], r["name"]))

    # ---- D-199: روند ۶ ماه (کارت‌های شاخص با نمودار کوچک)
    def series(dates):
        cnt = Counter(_jalali_month_of(d) for d in dates if d)
        return [cnt.get(ym, 0) for ym in months]
    W = models.Withdrawal
    wd = [w for w in db.query(W).all() if see_all or (w.case_id and any(c.id == w.case_id for c in cases))]
    trend = {
        "new_cases": [x["count"] for x in monthly],
        "sanjesh": series([e.created_at for e in s_entries if see_all or auth.can_view_entry(me, e)]),
        "graduated": series([g.created_at for g in db.query(models.Graduation).all() if see_all or any(c.id == g.case_id for c in cases)]),
        "cancelled": _jseries([w.withdraw_date for w in wd if w.space != "dormant"], months),
    }

    # ---- D-199: ثبت‌نام ماهانه امسال در برابر پارسال (۱۲ ماه شمسی)
    by_month = Counter(_jalali_month_of(c.created_at) for c in cases if c.created_at)
    years = {str(y): [by_month.get((y, m), 0) for m in range(1, 13)] for y in (this_year - 1, this_year)}

    # ---- D-199: کارهای امروز من (هر کاربر، روی پرونده‌ها و ردیف‌های خودش)
    mine = [c for c in cases if me.id in (c.advisor_id, c.staff_officer_id)]
    my_items = [to_list_item(c) for c in mine]
    my_entries = [e for e in (period.active_entries if period else []) if e.advisor_id == me.id]
    tasks = [
        {"key": "docs", "label": "پرونده‌های من با کسری مدارک", "count": sum(1 for it in my_items if it.status == "ACTIVE" and it.docs_missing),
         "to": f"/cases?missing=1&advisor={me.id}", "tone": "red"},
        {"key": "sanjesh", "label": "ردیف‌های سنجش ناقص من", "count": sum(1 for e in my_entries if not services.sanjesh_entry_is_complete(e, period)),
         "to": "/sanjesh?filter=incomplete", "tone": "yellow"},
        {"key": "tmp", "label": "پرونده‌های من با کد ملی موقت", "count": sum(1 for c in mine if services.is_temp_national_id(c.person.national_id if c.person else "")),
         "to": "/data-quality", "tone": "blue"},
    ]
    if auth.can(me, "finance") or auth.can(me, "approve_manager"):
        tasks.append({"key": "approvals", "label": "منتظر تأیید من", "count": len(pending_cases) + pending_cancels, "to": "/approvals", "tone": "gray"})

    return {
        "today": services.today_jalali_str(),
        "trend": trend,
        "years": years,
        "tasks": tasks,
        "this_year": this_year,
        "cases": {
            "active": status_counts.get("ACTIVE", 0),
            "in_sanjesh": status_counts.get("SANJESH", 0),  # D-88
            "graduated": status_counts.get("GRADUATED", 0),
            "cancelled": status_counts.get("CANCELLED", 0),
            "dormant": status_counts.get("DORMANT", 0),  # D-110
            "new_this_year": sum(1 for c in cases if case_year(c) == this_year),
        },
        "documents": {
            "cases_with_missing": sum(1 for it in active if it.docs_missing),
            "top_missing": missing_counter.most_common(1)[0][0] if missing_counter else None,
        },
        "approvals": {"cases": len(pending_cases), "cancellations": pending_cancels},
        "sanjesh": sanjesh,
        "sanjesh_alarm_total": alarm_total,
        "monthly": monthly,
        "advisors": advisors,
        "recent_cases": [it.model_dump() for it in items[:5]],
        # D-128: آلارم دسترسی کل — پرونده‌های بدون دانشگاه (پس بدون کارشناس ستادی) و بدون کارشناس ستادی
        "no_university": _no_university(db, items) if me.role == "دسترسی_کل" else None,
        # D-137: پرونده‌های فعال/در سنجش که کمبودی دارند (کد ملی موقت، مدرک، موبایل، ...)
        "problem_cases": _problem_cases(cases),
    }

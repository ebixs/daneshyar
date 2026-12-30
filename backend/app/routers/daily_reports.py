"""
D-192: «گزارش کار روزانه» — صفحه‌ی سفیدی که هر کاربر (دلخواه) گزارش کارش را می‌نویسد.
- تاریخ و ساعت را سامانه خودکار ثبت می‌کند (کاربر وارد نمی‌کند).
- مدیر، دسترسی کل و مهندس ناظر گزارش همه را می‌بینند؛ بقیه فقط گزارش‌های خودشان را.
- هر کس فقط گزارش خودش را، و فقط در همان روز، ویرایش یا حذف می‌کند (بعد از آن سابقه ثابت می‌ماند).
- مهندس ناظر فقط خواندنی است (require_user تغییر را رد می‌کند).
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import auth, models, services
from ..database import get_db

router = APIRouter(prefix="/daily-reports", tags=["daily-reports"])
SEE_ALL = ("مدیر", "دسترسی_کل")
MAX_LEN = 20000


def sees_all(user) -> bool:
    return user.role in SEE_ALL or auth.is_readonly(user)


def _tehran_day(dt):
    return services.from_utc(dt).date() if dt else None


def _today():
    return datetime.now(timezone.utc).astimezone(services.TEHRAN_TZ).date()


def _out(r: models.DailyReport, names: dict, me) -> dict:
    mine = r.user_id == me.id
    return {"id": r.id, "user_id": r.user_id, "user": names.get(r.user_id), "text": r.text,
            "created_at": services.from_utc(r.created_at), "updated_at": services.from_utc(r.updated_at),
            "editable": mine and not auth.is_readonly(me) and _tehran_day(r.created_at) == _today()}


class ReportIn(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_LEN)


def _clean(text: str) -> str:
    t = (text or "").strip()
    if not t:
        raise HTTPException(422, "گزارش خالی است")
    return t


@router.get("")
def list_reports(user_id: Optional[int] = None, days: Optional[int] = 30,
                 me: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    """days: گزارش‌های چند روز اخیر (۰ یا خالی = همه)."""
    q = db.query(models.DailyReport)
    if not sees_all(me):
        q = q.filter(models.DailyReport.user_id == me.id)
    elif user_id:
        q = q.filter(models.DailyReport.user_id == user_id)
    if days:
        since = datetime.combine(_today() - timedelta(days=days - 1), datetime.min.time(), tzinfo=services.TEHRAN_TZ)
        q = q.filter(models.DailyReport.created_at >= since.astimezone(timezone.utc).replace(tzinfo=None))
    rows = q.order_by(models.DailyReport.created_at.desc(), models.DailyReport.id.desc()).all()
    names = {u.id: u.full_name for u in db.query(models.User)}
    return {"see_all": sees_all(me), "items": [_out(r, names, me) for r in rows]}


@router.post("")
def create_report(payload: ReportIn, me: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    r = models.DailyReport(user_id=me.id, text=_clean(payload.text))  # زمان را سرور می‌گذارد
    db.add(r)
    db.commit()
    db.refresh(r)
    return _out(r, {me.id: me.full_name}, me)


def _own_today(db, report_id: int, me) -> models.DailyReport:
    r = db.get(models.DailyReport, report_id)
    if r is None or (r.user_id != me.id and not sees_all(me)):
        raise HTTPException(404, "گزارش پیدا نشد")
    if r.user_id != me.id:
        raise HTTPException(403, "فقط نویسنده‌ی گزارش می‌تواند آن را تغییر دهد")
    if _tehran_day(r.created_at) != _today():
        raise HTTPException(409, "گزارش روزهای قبل ثابت است و تغییر نمی‌کند")
    return r


@router.put("/{report_id}")
def update_report(report_id: int, payload: ReportIn, me: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    r = _own_today(db, report_id, me)
    r.text = _clean(payload.text)
    r.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.commit()
    return _out(r, {me.id: me.full_name}, me)


@router.delete("/{report_id}")
def delete_report(report_id: int, me: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    r = _own_today(db, report_id, me)
    db.delete(r)
    db.commit()
    return {"ok": True}

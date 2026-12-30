"""اطلاعیه‌های آنلاین سازمان سنجش (D-82)."""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import auth, models, news_service, schemas, services
from ..database import get_db
from ..engines import news_engine as ne

router = APIRouter(prefix="/news", tags=["news"])


def _out(item: models.NewsItem, today: str) -> schemas.NewsItemOut:
    out = schemas.NewsItemOut.model_validate(item, from_attributes=True)
    out.source_name = item.source.name if item.source else None
    if item.key_date:
        out.days_left = ne.days_until(item.key_date, today)
    return out


def _filter(q, flt: str):
    N = models.NewsItem
    if flt == "important":
        return q.filter(N.important.is_(True))
    if flt == "unread":
        return q.filter(N.read_at.is_(None), N.relevant.is_(True))
    if flt == "relevant":
        return q.filter(N.relevant.is_(True))
    if flt == "upcoming":
        return q.filter(N.key_date.is_not(None), N.relevant.is_(True))
    if flt == "hidden":  # D-195: کنار گذاشته‌شده‌ها (برای بررسی فیلتر توسط مدیر)
        return q.filter(N.relevant.is_(False))
    return q


@router.get("", response_model=schemas.NewsListOut)
def list_news(
    filter: Literal["all", "relevant", "important", "unread", "upcoming", "hidden"] = "relevant",
    level: Optional[str] = None,
    q: Optional[str] = None,
    page: int = 1,
    page_size: int = 30,
    db: Session = Depends(get_db),
):
    today = services.today_jalali_str()
    N = models.NewsItem
    base = db.query(N)
    counts = {
        "all": base.count(),
        "relevant": _filter(base, "relevant").count(),
        "important": _filter(base, "important").count(),
        "unread": _filter(base, "unread").count(),
        "upcoming": _filter(base, "upcoming").count(),
        "hidden": _filter(base, "hidden").count(),
    }
    query = _filter(base, filter)
    items = query.order_by(N.first_seen_at.desc(), N.published_date.desc(), N.id).all()
    if level:
        items = [i for i in items if level in (i.levels or [])]
    if q:
        needle = ne.norm(q)
        items = [i for i in items if needle in ne.norm(f"{i.title} {i.summary or ''}")]
    if filter == "upcoming":
        items.sort(key=lambda i: i.key_date)
    total = len(items)
    page = max(1, page)
    chunk = items[(page - 1) * page_size: page * page_size]
    return schemas.NewsListOut(items=[_out(i, today) for i in chunk], total=total, counts=counts)


@router.get("/summary")
def news_summary(db: Session = Depends(get_db)):
    """برای داشبورد و منو: مهم‌های خوانده‌نشده، نزدیک‌ترین مهلت‌ها، وضعیت آخرین بررسی."""
    today = services.today_jalali_str()
    N = models.NewsItem
    unread_important = (
        db.query(N).filter(N.important.is_(True), N.read_at.is_(None))
        .order_by(N.urgent.desc(), N.first_seen_at.desc(), N.published_date.desc(), N.id).all()
    )
    upcoming = (
        db.query(N).filter(N.key_date.is_not(None), N.relevant.is_(True), N.key_date >= today)
        .order_by(N.key_date).limit(5).all()
    )
    latest = db.query(N).filter(N.relevant.is_(True)).order_by(N.first_seen_at.desc(), N.published_date.desc(), N.id).limit(6).all()
    sources = db.query(models.NewsSource).filter_by(enabled=True).all()
    last_ok = max((s.last_ok_at for s in sources if s.last_ok_at), default=None)
    errors = [{"name": s.name, "error": s.last_error} for s in sources if s.last_error]
    return {
        "unread_important": len(unread_important),
        "unread_urgent": sum(1 for i in unread_important if i.urgent),
        "important": [_out(i, today) for i in unread_important[:5]],
        "upcoming": [_out(i, today) for i in upcoming],
        "latest": [_out(i, today) for i in latest],
        "last_ok_at": services.as_tehran(last_ok) if last_ok else None,
        "errors": errors,
        "sources": len(sources),
    }


@router.post("/refresh")
def refresh(db: Session = Depends(get_db)):
    """«بررسی همین حالا»: همه‌ی منبع‌های فعال همین الان خوانده می‌شوند."""
    results = news_service.check_all(db)
    news_service.refresh_key_dates(db)
    return {"results": results, "new": sum(r["new"] for r in results)}


@router.post("/{item_id}/read", response_model=schemas.NewsItemOut)
def mark_read(item_id: int, read: bool = True, db: Session = Depends(get_db)):
    item = db.get(models.NewsItem, item_id)
    if not item:
        raise HTTPException(404, "اطلاعیه پیدا نشد")
    item.read_at = services.now_tehran().replace(tzinfo=None) if read else None
    db.commit()
    db.refresh(item)
    return _out(item, services.today_jalali_str())


@router.post("/read-all")
def mark_all_read(db: Session = Depends(get_db)):
    now = services.now_tehran().replace(tzinfo=None)
    n = db.query(models.NewsItem).filter(models.NewsItem.read_at.is_(None)).update({"read_at": now})
    db.commit()
    return {"marked": n}


# ---------------------------------------------------------------- منبع‌ها

@router.get("/sources", response_model=list[schemas.NewsSourceOut])
def list_sources(db: Session = Depends(get_db)):
    return db.query(models.NewsSource).order_by(models.NewsSource.id).all()


@router.post("/sources", response_model=schemas.NewsSourceOut, dependencies=[Depends(auth.require_perm("settings"))])
def add_source(payload: schemas.NewsSourceIn, db: Session = Depends(get_db)):
    if db.query(models.NewsSource).filter_by(url=payload.url).first():
        raise HTTPException(409, "این آدرس قبلاً اضافه شده است")
    _check_pattern(payload.item_pattern)
    s = models.NewsSource(**payload.model_dump())
    db.add(s)
    db.commit()
    db.refresh(s)
    return s


@router.patch("/sources/{source_id}", response_model=schemas.NewsSourceOut, dependencies=[Depends(auth.require_perm("settings"))])
def update_source(source_id: int, payload: schemas.NewsSourceUpdate, db: Session = Depends(get_db)):
    s = db.get(models.NewsSource, source_id)
    if not s:
        raise HTTPException(404, "منبع پیدا نشد")
    data = payload.model_dump(exclude_unset=True)
    _check_pattern(data.get("item_pattern"))
    for k, v in data.items():
        setattr(s, k, v)
    db.commit()
    db.refresh(s)
    return s


def _check_pattern(pattern: Optional[str]) -> None:
    if not pattern:
        return
    import re

    try:
        re.compile(pattern)
    except re.error as e:
        raise HTTPException(422, f"الگوی آدرس خبر نامعتبر است: {e}")

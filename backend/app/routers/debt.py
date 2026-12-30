"""
D-213: «انتشار بدهی کل» — آپلود اکسل کلی حسابداری (مالی، مدیر، دسترسی کل) و نمایش بدهی بروز هر پرونده
با جزئیات اقساط برای همه‌ی کارکنان. جدا از روند وصول مطالبات (هیچ چیزی از وصول خوانده یا نوشته نمی‌شود).
"""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from .. import auth, debt_board as db_, models, services
from ..database import get_db

router = APIRouter(prefix="/debt", tags=["debt"])
finance = auth.require_perm("wosool")  # همان کسانی که به وصول دسترسی دارند
MAX_UPLOAD = 40 * 1024 * 1024


def _latest(db: Session):
    return db.query(models.DebtUpload).order_by(models.DebtUpload.id.desc()).first()


def _upload_out(db: Session, up) -> dict | None:
    if up is None:
        return None
    by = db.get(models.User, up.created_by) if up.created_by else None
    t = services.from_utc(up.created_at)
    return {"id": up.id, "file_name": up.file_name, "rows": up.rows, "total": up.total, "matched_rows": up.matched_rows,
            "by": by.full_name if by else "", "at": f"{services.to_jalali_str(t)} {t:%H:%M}" if t else ""}


@router.post("/upload")
async def upload(file: UploadFile = File(...), me: models.User = Depends(finance), db: Session = Depends(get_db)):
    """اکسل تازه ← مرجع قبلی کامل پاک و این جایگزین می‌شود."""
    name = Path(file.filename or "x.xlsx").name
    if Path(name).suffix.lower() not in (".xlsx", ".xlsm"):
        raise HTTPException(422, "فایل باید اکسل (xlsx) باشد")
    data = await file.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "حجم فایل بیشتر از ۴۰ مگابایت است")
    try:
        parsed = db_.parse(data)
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception:
        raise HTTPException(422, "اکسل خوانده نشد؛ فایل را بررسی کنید")
    if not parsed["items"]:
        raise HTTPException(422, "هیچ قسطی در اکسل پیدا نشد")
    idx = db_.case_index(db)
    prev = _latest(db)
    prev_name = prev.file_name if prev else None
    if prev is not None:
        db.expunge(prev)  # شناسه در SQLite دوباره استفاده می‌شود
    db.query(models.DebtItem).delete(synchronize_session=False)
    db.query(models.DebtUpload).delete(synchronize_session=False)
    up = models.DebtUpload(file_name=name, rows=len(parsed["items"]), total=sum(i["amount"] for i in parsed["items"]),
                           created_by=me.id)
    db.add(up)
    db.flush()
    matched = 0
    for it in parsed["items"]:
        cid, how = db_.match(it, idx)
        matched += cid is not None
        db.add(models.DebtItem(upload_id=up.id, case_id=cid, match=how, **it))
    up.matched_rows = matched
    services.log_action(db, user_id=me.id, entity_type="debt_uploads", entity_id=up.id, action="DEBT_BOARD_UPLOADED",
                        detail={"file": name, "sheet": parsed["sheet"], "rows": up.rows, "matched_rows": matched,
                                "bad_rows": parsed["bad_rows"], "total": up.total,
                                "replaced": prev_name})
    db.commit()
    return {**status(db), "bad_rows": parsed["bad_rows"], "sheet": parsed["sheet"]}


@router.get("/status", dependencies=[Depends(finance)])
def status(db: Session = Depends(get_db)):
    """خلاصه‌ی آخرین اکسل + افرادِ وصل‌نشده به پرونده."""
    up = _latest(db)
    if up is None:
        return {"upload": None, "people": 0, "matched_people": 0, "matched_total": 0, "unmatched": []}
    rows = db.query(models.DebtItem).filter_by(upload_id=up.id).all()
    groups = defaultdict(lambda: {"count": 0, "total": 0, "code": "", "level": ""})
    matched_cases, matched_total = set(), 0
    for r in rows:
        if r.case_id:
            matched_cases.add(r.case_id)
            matched_total += r.amount
        else:
            g = groups[r.raw_name]
            g["count"] += 1
            g["total"] += r.amount
            g["code"] = g["code"] or (r.code or "")
            g["level"] = g["level"] or (r.level or "")
    unmatched = sorted(({"name": k, **v} for k, v in groups.items()), key=lambda x: -x["total"])
    return {"upload": _upload_out(db, up), "people": len(matched_cases) + len(groups), "matched_people": len(matched_cases),
            "matched_total": matched_total, "unmatched": unmatched}


@router.get("/cases/{case_id}", dependencies=[Depends(auth.require_user)])
def case_debt(case_id: int, db: Session = Depends(get_db)):
    """بدهی بروز یک پرونده از آخرین اکسل «انتشار بدهی کل» (همه‌ی کارکنان)."""
    up = _latest(db)
    if up is None:
        return {"available": False}
    rows = (db.query(models.DebtItem).filter_by(upload_id=up.id, case_id=case_id)
            .order_by(models.DebtItem.due_date, models.DebtItem.id).all())
    today = services.today_jalali_str()
    items = [{"due_date": r.due_date, "amount": r.amount, "term": r.term or "", "overdue": r.due_date <= today} for r in rows]
    over = [i for i in items if i["overdue"]]
    return {"available": True, "upload": _upload_out(db, up), "today": today,
            "total": sum(i["amount"] for i in items), "count": len(items),
            "overdue_total": sum(i["amount"] for i in over), "overdue_count": len(over), "items": items}

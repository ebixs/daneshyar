"""
D-116: «گزارش اشکال / پیشنهاد» — هر کاربر از هر صفحه می‌فرستد (متن + صفحه + تصویر اختیاری)؛
مدیر و دسترسی کل در «تنظیمات ← گزارش‌های کاربران» می‌بینند، پاسخ می‌دهند و «رسیدگی شد» می‌زنند.
هر کاربر گزارش‌های خودش و پاسخ‌ها را می‌بیند.
"""
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import auth, models, services
from ..config import SETTINGS_DIR
from ..database import get_db

router = APIRouter(prefix="/feedback", tags=["feedback"])
ADMIN = ("مدیر", "دسترسی_کل")
IMG_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif"}


def _out(f: models.Feedback, users: dict) -> dict:
    return {"id": f.id, "kind": f.kind, "page": f.page, "text": f.text, "has_image": bool(f.image_path and Path(f.image_path).is_file()),
            "status": f.status, "reply": f.reply, "user": users.get(f.user_id), "user_id": f.user_id,
            "created_at": services.from_utc(f.created_at), "done_by": users.get(f.done_by), "done_at": services.from_utc(f.done_at)}


@router.post("")
async def send(kind: str = Form("اشکال"), text: str = Form(...), page: str = Form(""), image: Optional[UploadFile] = File(None),
               me: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    if len(text.strip()) < 3:
        raise HTTPException(422, "توضیح را بنویسید")
    if kind not in ("اشکال", "پیشنهاد", "سؤال"):
        kind = "اشکال"
    f = models.Feedback(kind=kind, text=text.strip()[:4000], page=page[:300], user_id=me.id)
    db.add(f)
    db.flush()
    if image is not None and image.filename:
        ext = Path(image.filename).suffix.lower()
        data = await image.read()
        if ext not in IMG_EXT or len(data) > 10 * 1024 * 1024:
            raise HTTPException(422, "تصویر باید PNG یا JPG و کمتر از ۱۰ مگابایت باشد")
        path = SETTINGS_DIR / "گزارش‌های کاربران" / f"{f.id}{ext}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        f.image_path = str(path)
    services.log_action(db, user_id=me.id, entity_type="feedback", entity_id=f.id, action="FEEDBACK_SENT", detail={"kind": kind, "page": page})
    db.commit()
    return {"id": f.id}


@router.get("")
def list_feedback(status: Optional[str] = None, me: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    """مدیر/دسترسی کل: همه؛ بقیه: فقط گزارش‌های خودشان."""
    q = db.query(models.Feedback)
    if not auth.can(me, "feedback_manage"):
        q = q.filter(models.Feedback.user_id == me.id)
    if status:
        q = q.filter(models.Feedback.status == status)
    users = {u.id: u.full_name for u in db.query(models.User).all()}
    return [_out(f, users) for f in q.order_by(models.Feedback.id.desc()).limit(500)]


@router.get("/open-count")
def open_count(me: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    if not auth.can(me, "feedback_manage"):
        return {"open": 0}
    return {"open": db.query(models.Feedback).filter_by(status="OPEN").count()}


class Resolve(BaseModel):
    reply: Optional[str] = None
    done: bool = True


@router.post("/{fid}/resolve")
def resolve(fid: int, payload: Resolve, me: models.User = Depends(auth.require_perm("feedback_manage")), db: Session = Depends(get_db)):
    f = db.get(models.Feedback, fid)
    if not f:
        raise HTTPException(404, "گزارش پیدا نشد")
    if payload.reply is not None:
        f.reply = payload.reply.strip() or None
    f.status = "DONE" if payload.done else "OPEN"
    f.done_by, f.done_at = (me.id, datetime.now(timezone.utc)) if payload.done else (None, None)
    services.log_action(db, user_id=me.id, entity_type="feedback", entity_id=f.id, action="FEEDBACK_RESOLVED", detail={"done": payload.done})
    db.commit()
    return {"ok": True}


@router.get("/{fid}/image")
def image(fid: int, me: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    f = db.get(models.Feedback, fid)
    if not f or not f.image_path or not Path(f.image_path).is_file():
        raise HTTPException(404, "تصویر نیست")
    if not auth.can(me, "feedback_manage") and f.user_id != me.id:
        raise HTTPException(403, "دسترسی ندارید")
    return FileResponse(f.image_path)

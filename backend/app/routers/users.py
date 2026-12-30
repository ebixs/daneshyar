"""
مدیریت کاربران (D-66، D-84):
  - نام کاربری = نام خودِ فرد؛ رمز اولیه را دسترسی‌کل می‌گذارد، خودِ کاربر بعد از
    ورود از «تغییر رمز» عوضش می‌کند.
  - فقط «دسترسی کل» کاربر می‌سازد/ویرایش/غیرفعال/حذف می‌کند و رمز فراموش‌شده را
    دوباره تنظیم می‌کند. فهرست کاربران برای همه‌ی واردشده‌ها قابل دیدن است
    (برای انتخاب کارشناس در فرم‌ها).
"""
import secrets
from datetime import datetime, timezone

import io

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from typing import Optional

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import auth, models, schemas, services
from ..config import SETTINGS_DIR
from ..database import get_db
from ..security import PasswordTooLong, hash_password

router = APIRouter(prefix="/users", tags=["users"])

VALID_ROLES = auth.ROLES
admin_only = auth.require_roles("دسترسی_کل")


class SetPasswordIn(BaseModel):
    new_password: str = Field(min_length=6, max_length=72)


@router.post("", response_model=schemas.UserOut, dependencies=[Depends(admin_only)])
def create_user(payload: schemas.UserCreate, db: Session = Depends(get_db)):
    if payload.role not in VALID_ROLES:
        raise HTTPException(422, f"نقش نامعتبر؛ یکی از {VALID_ROLES}")
    payload.username = payload.username.strip()
    payload.full_name = payload.full_name.strip()
    _free_or_explain(db, payload.username)
    try:
        password_hash = hash_password(payload.password)
    except PasswordTooLong as e:
        raise HTTPException(422, str(e))
    user = models.User(full_name=payload.full_name, role=payload.role, username=payload.username, password_hash=password_hash)
    db.add(user)
    try:
        db.flush()
        services.log_action(db, user_id=None, entity_type="users", entity_id=user.id, action="USER_CREATED",
                            detail={"username": user.username, "role": user.role})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "این نام کاربری قبلاً گرفته شده است")
    db.refresh(user)
    return user


@router.get("", response_model=list[schemas.UserOut])
def list_users(db: Session = Depends(get_db)):
    return db.query(models.User).filter(models.User.deleted_at.is_(None)).order_by(models.User.id).all()


@router.get("/permission-defs", dependencies=[Depends(admin_only)])
def permission_defs():
    """D-117: فهرست دسترسی‌های قابل تنظیم برای هر کاربر و پیش‌فرض هر نقش."""
    return [{"key": k, "label": l, "defaults": {r: auth.role_default(r, k) for r in auth.ROLES_ORDER}} for k, l, _ in auth.PERM_DEFS]


@router.get("/{user_id}", response_model=schemas.UserOut)
def get_user(user_id: int, db: Session = Depends(get_db)):
    user = db.get(models.User, user_id)
    if not user:
        raise HTTPException(404, "کاربر پیدا نشد")
    return user


def _free_or_explain(db: Session, username: str, except_id: Optional[int] = None) -> None:
    """
    D-97: نام کاربری تکراری — اگر مال یک کاربر حذف‌شده است، آزادش می‌کند؛ وگرنه می‌گوید مال چه کسی است
    (کاربر غیرفعال یا کاربری که از اکسل ساخته شده هم در فهرست کاربران هست).
    """
    holder = db.query(models.User).filter(func.lower(models.User.username) == username.lower()).first()
    if holder is None or holder.id == except_id:
        return
    if holder.deleted_at is not None:
        holder.username = f"حذف‌شده_{holder.id}_{secrets.token_hex(3)}"
        db.flush()
        return
    state = "غیرفعال" if not holder.active else "فعال"
    raise HTTPException(409, f"نام کاربری «{username}» مال کاربر {state} «{holder.full_name}» است؛ "
                             f"اگر همان شخص است، همان کاربر را «ویرایش» کنید، وگرنه نام کاربری دیگری بگذارید")


def _other_admins(db: Session, user: models.User) -> int:
    return db.query(models.User).filter(
        models.User.role == "دسترسی_کل", models.User.active.is_(True), models.User.id != user.id
    ).count()


@router.put("/{user_id}", response_model=schemas.UserOut, dependencies=[Depends(admin_only)])
def update_user(user_id: int, payload: schemas.UserUpdate, db: Session = Depends(get_db)):
    user = _live_user(db, user_id)
    data = payload.model_dump(exclude_unset=True)
    if data.get("username"):
        data["username"] = data["username"].strip()
        _free_or_explain(db, data["username"], except_id=user.id)
    new_password = data.pop("password", None)
    if new_password:
        try:
            user.password_hash = hash_password(new_password)
        except PasswordTooLong as e:
            raise HTTPException(422, str(e))
    if "role" in data and data["role"] not in VALID_ROLES:
        raise HTTPException(422, f"نقش نامعتبر؛ یکی از {VALID_ROLES}")
    if user.is_owner and (data.get("role", "دسترسی_کل") != "دسترسی_کل" or data.get("active") is False):
        raise HTTPException(409, "نقش مالک سامانه عوض نمی‌شود و غیرفعال نمی‌شود")
    losing_admin = user.role == "دسترسی_کل" and (data.get("role", "دسترسی_کل") != "دسترسی_کل" or data.get("active") is False)
    if losing_admin and _other_admins(db, user) == 0:
        raise HTTPException(409, "سامانه باید دست‌کم یک کاربر فعال «دسترسی کل» داشته باشد")
    if "permissions" in data:
        # D-117: فقط تفاوت با پیش‌فرض نقش ذخیره می‌شود (اگر نقش عوض شود، بقیه از نقش جدید می‌آیند)
        role = data.get("role") or user.role
        bad = [k for k in (data["permissions"] or {}) if k not in auth.PERM_KEYS]
        if bad:
            raise HTTPException(422, f"دسترسی نامعتبر: {bad}")
        diff = {k: bool(v) for k, v in (data["permissions"] or {}).items() if bool(v) != auth.role_default(role, k)}
        data["permissions"] = diff or None
    data.pop("universities", None)  # D-128: کارشناس ستادی روی خود دانشگاه تعیین می‌شود
    for field, value in data.items():
        setattr(user, field, value)
    services.log_action(db, user_id=None, entity_type="users", entity_id=user.id, action="USER_UPDATED", detail=data)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "این نام کاربری قبلاً گرفته شده است")
    db.refresh(user)
    return user


@router.post("/{user_id}/set-password", response_model=schemas.UserOut, dependencies=[Depends(admin_only)])
def set_password(user_id: int, payload: SetPasswordIn, db: Session = Depends(get_db)):
    """رمز فراموش‌شده: دسترسی‌کل رمز موقت می‌گذارد و به خودِ فرد می‌گوید."""
    user = _live_user(db, user_id)
    try:
        user.password_hash = hash_password(payload.new_password)
    except PasswordTooLong as e:
        raise HTTPException(422, str(e))
    services.log_action(db, user_id=None, entity_type="users", entity_id=user.id, action="PASSWORD_RESET_BY_ADMIN")
    db.commit()
    db.refresh(user)
    return user


def _usage(db: Session, user: models.User) -> dict:
    return {
        "advisor_cases": db.query(models.Case).filter_by(advisor_id=user.id).count(),
        "staff_cases": db.query(models.Case).filter_by(staff_officer_id=user.id).count(),
        "sanjesh_entries": db.query(models.SanjeshEntry).filter_by(advisor_id=user.id).count(),
        "activities": db.query(models.AuditLog).filter_by(user_id=user.id).count(),
    }


def _live_user(db: Session, user_id: int) -> models.User:
    user = db.get(models.User, user_id)
    if not user or user.deleted_at is not None:
        raise HTTPException(404, "کاربر پیدا نشد")
    return user


@router.get("/{user_id}/usage", dependencies=[Depends(admin_only)])
def user_usage(user_id: int, db: Session = Depends(get_db)):
    """پیش از حذف: این کاربر کجاها ثبت شده است."""
    return _usage(db, _live_user(db, user_id))


@router.delete("/{user_id}", dependencies=[Depends(admin_only)])
def delete_user(user_id: int, me: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    """
    D-93: حذف کاربر.
      - کارشناس ستادیِ هر پرونده‌ای بوده، از آن پرونده برداشته می‌شود (خالی می‌ماند تا کس دیگری تعیین شود).
      - کارشناس جذب پرونده‌ها و ردیف‌های سنجش، و همه‌ی فعالیت‌های ثبت‌شده‌اش با نام خودش می‌ماند.
      - دیگر در فهرست کاربران و انتخاب‌ها نمی‌آید و نمی‌تواند وارد شود.
      - اگر هیچ سابقه‌ای نداشته باشد، کامل پاک می‌شود.
    """
    user = _live_user(db, user_id)
    if user.id == me.id:
        raise HTTPException(409, "خودتان را نمی‌توانید حذف کنید")
    if user.is_owner:
        raise HTTPException(409, "مالک سامانه حذف نمی‌شود")
    if user.role == "دسترسی_کل" and _other_admins(db, user) == 0:
        raise HTTPException(409, "سامانه باید دست‌کم یک کاربر فعال «دسترسی کل» داشته باشد")
    usage = _usage(db, user)
    # D-138: از کارشناس ستادیِ دانشگاه‌ها (اول/دوم/سوم) هم برداشته می‌شود؛ نفر بعدی جای او را می‌گیرد
    for uni in db.query(models.University):
        if user.id in uni.staff_ids:
            rest = [i for i in uni.staff_ids if i != user.id] + [None] * 3
            uni.staff_officer_id, uni.staff_officer2_id, uni.staff_officer3_id = rest[:3]
    staff_cases = [c.id for c in db.query(models.Case).filter_by(staff_officer_id=user.id)]
    if staff_cases:
        db.query(models.Case).filter(models.Case.id.in_(staff_cases)).update({"staff_officer_id": None}, synchronize_session=False)
        for cid in staff_cases:
            services.log_action(db, user_id=None, entity_type="cases", entity_id=cid, action="STAFF_OFFICER_REMOVED",
                                detail={"previous": user.full_name, "reason": "حذف کاربر"})
    keep = usage["advisor_cases"] or usage["sanjesh_entries"] or usage["activities"]
    if keep:
        user.deleted_at = datetime.now(timezone.utc).replace(tzinfo=None)
        user.active = False
        user.username = f"حذف‌شده_{user.id}_{user.username}"[:120]  # نام کاربری برای فرد دیگری آزاد می‌شود
        user.password_hash = hash_password(secrets.token_urlsafe(24))
        user.reset_token = None
        services.log_action(db, user_id=None, entity_type="users", entity_id=user.id, action="USER_DELETED",
                            detail={"full_name": user.full_name, "staff_cases_cleared": len(staff_cases), "kept_history": True})
    else:
        services.log_action(db, user_id=None, entity_type="users", entity_id=user.id, action="USER_DELETED",
                            detail={"full_name": user.full_name, "kept_history": False})
        db.delete(user)
    db.commit()
    return {"deleted": True, "kept_history": bool(keep), "staff_cases_cleared": len(staff_cases), **usage}


# ---------------------------------------------------------------- D-103: عکس کاربر
def _photo_file(user_id: int):
    return SETTINGS_DIR / "کاربران" / f"{user_id}.jpg"


def _may_edit_photo(me: models.User, user_id: int) -> None:
    if me.id != user_id and me.role != "دسترسی_کل":
        raise HTTPException(403, "عکس هر کاربر را خودش یا دسترسی کل عوض می‌کند")


@router.post("/{user_id}/photo", response_model=schemas.UserOut)
async def upload_photo(user_id: int, file: UploadFile = File(...), me: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    _may_edit_photo(me, user_id)
    user = _live_user(db, user_id)
    data = await file.read()
    if not data or len(data) > 15 * 1024 * 1024:
        raise HTTPException(422, "فایل عکس خالی یا بیش از ۱۵ مگابایت است")
    try:
        from PIL import Image, ImageOps
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
        w, h = im.size
        side = min(w, h)  # مربع از وسط عکس
        im = im.crop(((w - side) // 2, (h - side) // 4 if h > w else 0, (w - side) // 2 + side, ((h - side) // 4 if h > w else 0) + side))
        im.thumbnail((400, 400))
    except Exception:
        raise HTTPException(422, "این فایل عکس نیست (JPG یا PNG بفرستید)")
    f = _photo_file(user_id)
    f.parent.mkdir(parents=True, exist_ok=True)
    im.save(f, "JPEG", quality=88)
    services.log_action(db, user_id=me.id, entity_type="users", entity_id=user_id, action="USER_PHOTO_SET", detail={})
    db.commit()
    db.refresh(user)
    return user


@router.delete("/{user_id}/photo", response_model=schemas.UserOut)
def delete_photo(user_id: int, me: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    _may_edit_photo(me, user_id)
    user = _live_user(db, user_id)
    _photo_file(user_id).unlink(missing_ok=True)
    return user


@router.get("/{user_id}/photo")
def get_photo(user_id: int):
    f = _photo_file(user_id)
    if not f.is_file():
        raise HTTPException(404, "این کاربر عکس ندارد")
    return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "no-cache"})


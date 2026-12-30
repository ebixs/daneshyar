"""
D-108: فضای «کنسلی / انصرافی».

- درخواست (از لیست سنجش، لیست پرونده‌ها یا پروفایل): نوع (کنسلی، انصراف، فسخ)، توضیح اجباری و نامه‌ی فسخ اختیاری.
- اجرا فقط با تأیید «مدیر» یا «دسترسی کل»؛ اگر خودِ مدیر/دسترسی کل درخواست بدهد، همان لحظه تأیید و اجرا می‌شود.
  اجرا: پرونده «کنسل»، دوره‌های خدمت فعال «انصراف»، همه‌ی ردیف‌های سنجش آن شخص از لیست‌ها پنهان،
  پوشه به «<سال>/کنسلی ها» (نامه داخل «فصخ نامه»). هر چیزی که عوض می‌شود در prev_state می‌ماند تا برگشت دقیق باشد.
- برگشت فقط برای مدیر/دسترسی کل، با توضیح اجباری و مقصد مشخص:
  خدمات (بازکردن همان دوره‌های قبلی یا دوره‌ی خدمت تازه) یا سنجش (یک دوره‌ی سنجش مشخص).
"""
from __future__ import annotations

import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import auth, models, services
from ..config import FILES_ROOT, SETTINGS_DIR
from ..database import get_db
from ..engines import folder_engine as fe

router = APIRouter(prefix="/withdrawals", tags=["withdrawals"])
ADMIN = ("مدیر", "دسترسی_کل")
KINDS = ("کنسلی", "انصراف", "فسخ")
# D-110: «راکد» — فریز موقت (نه سنجش، نه خدمات، نه کنسلی) تا تکلیف روشن شود
DORMANT_KINDS = ("سربازی", "بیماری / درمان", "مالی", "شخصی / خانوادگی", "سایر")
SPACES = ("cancel", "dormant")
STATUS_LABEL = {"PENDING": "در انتظار تأیید", "APPROVED": "در کنسلی‌ها", "REJECTED": "رد شد", "RESTORED": "برگشت داده شد"}


def _space(w) -> str:
    return w.space or "cancel"
LETTERS_DIR = SETTINGS_DIR / "نامه‌های کنسلی"
manager = auth.require_perm("withdraw_decide")  # D-117: پیش‌فرض مدیر و دسترسی کل


def _now():
    return datetime.now(timezone.utc)


def _is_admin(u: models.User) -> bool:
    return auth.can(u, "withdraw_decide")


def _rel(p: Optional[str]) -> Optional[str]:
    if not p:
        return None
    try:
        return str(Path(p).relative_to(FILES_ROOT)).replace("\\", "/")
    except ValueError:
        return str(p)


def _xl(w, *words) -> str:
    """D-119: مقدار ستونی از اکسل که همه‌ی این کلمه‌ها را در سرستونش دارد."""
    for h, v in (w.excel or {}).items():
        if all(x in h for x in words) and v:
            return v
    return ""


def _out(db: Session, w: models.Withdrawal, users: Optional[dict] = None) -> dict:
    p = w.person
    c = w.case
    users = users if users is not None else {u.id: u.full_name for u in db.query(models.User).all()}
    st = w.prev_state or {}
    entry = db.get(models.SanjeshEntry, w.entry_id) if w.entry_id else None
    sp = max(c.service_periods, key=lambda x: x.id) if c and c.service_periods else None
    major = (sp.major if sp else None) or (", ".join(entry.majors or []) if entry else "")
    return {
        "id": w.id, "kind": w.kind, "source": w.source, "status": w.status, "space": _space(w),
        "status_label": "راکد" if (w.status == "APPROVED" and _space(w) == "dormant") else STATUS_LABEL.get(w.status, w.status),
        "person_id": w.person_id,
        # D-145: کنسلیِ ردیف سنجشی که شخص ندارد: نام، کد ملی و تماس از خود ردیف سنجش
        "full_name": f"{p.first_name} {p.last_name}" if p else (w.full_name or _xl(w, "نام") or (entry.full_name if entry else None) or "—"),
        "national_id": p.national_id if p else (_xl(w, "کد ملی") or (entry.national_id if entry else None)),
        "phone": ((p.phone_mobile or p.phone_landline) if p else None) or _xl(w, "تماس") or (entry.phone if entry else None) or None,
        "case_id": w.case_id, "code": ((c.institute_code or c.agency_code) if c else None) or _xl(w, "کد موسسه") or None,
        "level": c.level if c else st.get("entry_level"), "level_text": _xl(w, "مقطع"),
        "case_status": c.status if c else None,
        # D-119: همه‌ی ستون‌های لیست اکسل موسسه (برای ردیف‌های سامانه از پرونده/شخص/ردیف سنجش)
        "birth_year": _xl(w, "سال تولد") or (services.birth_year_of(p.birth_date) if p else None) or "",
        "prev_service": _xl(w, "خدمت قبلی") or "",
        "major": _xl(w, "رشته") or major or "",
        "file_no": _xl(w, "شماره پرونده") or (entry.file_no if entry else "") or "",
        "id_number": _xl(w, "شناسنامه") or (p.id_number if p else "") or "",
        "from_list": _xl(w, "از لیست") or (st.get("sanjesh_period_title") or ("لیست سنجش" if w.source == "sanjesh" else "لیست خدمات")),
        "advisor": _xl(w, "کارشناس") or (c.advisor.full_name if c and c.advisor else ""),
        "imported": bool(w.imported), "excel": w.excel,
        "reason": w.reason, "has_letter": bool(w.letter_path and Path(w.letter_path).is_file()),
        "letter_name": Path(w.letter_path).name if w.letter_path else None,
        "withdraw_date": w.withdraw_date, "requested_by": users.get(w.requested_by), "requested_at": services.from_utc(w.requested_at),
        "decided_by": users.get(w.decided_by), "decided_at": services.from_utc(w.decided_at), "decision_note": w.decision_note,
        "folder": _rel(st.get("new_folder")), "previous_folder": _rel(st.get("previous_folder")),
        "sanjesh_period": st.get("sanjesh_period_title"),
        "restore_reason": w.restore_reason, "restore_target": w.restore_target, "restored_by": users.get(w.restored_by),
        "restored_at": services.from_utc(w.restored_at), "legacy": False,
    }


def _pending_for(db: Session, person_id: int) -> Optional[models.Withdrawal]:
    return db.query(models.Withdrawal).filter_by(person_id=person_id, status="PENDING").first()


# ---------------------------------------------------------------- فهرست
@router.get("")
def list_withdrawals(space: str = "cancel", db: Session = Depends(get_db), me: Optional[models.User] = Depends(auth.require_user)):
    """همه‌ی درخواست‌ها و موارد یک فضا (کنسلی / راکد)؛ برای کنسلی، پرونده‌های کنسلِ قدیمی هم برای برگشت."""
    if space not in SPACES + ("all",):
        raise HTTPException(422, "space باید cancel یا dormant باشد")
    users = {u.id: u.full_name for u in db.query(models.User).all()}
    see_all = me is None or auth.can(me, "view_all") or auth.can(me, "edit_all_cases") or auth.can(me, "withdraw_decide")

    def mine(w) -> bool:  # D-127
        if see_all or w.requested_by == me.id:
            return True
        if w.case is not None:
            return auth.in_scope(me, w.case)
        if w.entry_id:
            e = db.get(models.SanjeshEntry, w.entry_id)
            return e is not None and auth.entry_in_scope(me, e)
        return False

    rows = [_out(db, w, users) for w in db.query(models.Withdrawal).order_by(models.Withdrawal.id.desc()).all()
            if (space == "all" or _space(w) == space) and mine(w)]
    if space == "dormant":
        return rows
    covered = {r["case_id"] for r in rows if r["status"] in ("APPROVED", "PENDING") and r["case_id"]}
    for c in db.query(models.Case).filter_by(status="CANCELLED").all():
        if not see_all and not auth.in_scope(me, c):
            continue
        if c.id in covered:
            continue
        old = db.query(models.Cancellation).filter_by(case_id=c.id).order_by(models.Cancellation.id.desc()).first()
        p = c.person
        rows.append({
            "id": None, "kind": "کنسلی", "source": "services", "status": "APPROVED", "space": "cancel", "status_label": "در کنسلی‌ها (قدیمی)",
            "person_id": c.person_id, "full_name": f"{p.first_name} {p.last_name}", "national_id": p.national_id,
            "phone": p.phone_mobile or p.phone_landline, "case_id": c.id, "code": c.institute_code or c.agency_code, "level": c.level,
            "case_status": c.status, "reason": old.cancel_reason if old else "کنسلی ثبت‌شده پیش از فضای کنسلی‌ها",
            "has_letter": bool(old and old.rescission_letter_path and Path(old.rescission_letter_path).is_file()),
            "letter_name": Path(old.rescission_letter_path).name if old and old.rescission_letter_path else None,
            "withdraw_date": old.cancel_date if old else None, "requested_by": None, "requested_at": None, "decided_by": None,
            "decided_at": None, "decision_note": None, "folder": _rel(c.folder_path), "previous_folder": _rel(old.previous_folder_path) if old else None,
            "sanjesh_period": None, "restore_reason": None, "restore_target": None, "restored_by": None, "restored_at": None, "legacy": True,
        })
    return rows


# ---------------------------------------------------------------- D-131: افزودن نامه بعد از ثبت (فقط مدیر و دسترسی کل)
letter_admin = auth.require_roles("مدیر", "دسترسی_کل")
LETTER_EXT = {".pdf", ".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".heic", ".doc", ".docx"}


async def _save_letter(file: UploadFile, stem: str) -> Path:
    if file is None or not file.filename:
        raise HTTPException(422, "فایل نامه انتخاب نشده")
    ext = Path(file.filename).suffix.lower() or ".pdf"
    if ext not in LETTER_EXT:
        raise HTTPException(422, "نامه باید PDF، عکس یا Word باشد")
    data = await file.read()
    if not data:
        raise HTTPException(422, "فایل نامه خالی است")
    LETTERS_DIR.mkdir(parents=True, exist_ok=True)
    dest = LETTERS_DIR / f"{stem}{ext}"
    n = 2
    while dest.exists():
        dest = LETTERS_DIR / f"{stem} ({n}){ext}"
        n += 1
    dest.write_bytes(data)
    return dest


def _letter_into_folder(case: Optional[models.Case], letter: Path) -> None:
    """یک نسخه در پوشه‌ی «فسخ قرارداد» همان پرونده (اگر پوشه هست)."""
    if case is None or not case.folder_path or not Path(case.folder_path).is_dir():
        return
    try:
        d = Path(case.folder_path) / fe.RESCISSION_DIR
        d.mkdir(exist_ok=True)
        shutil.copy2(letter, d / letter.name)
    except OSError:
        pass


@router.post("/{wid}/letter")
async def add_letter(wid: int, file: UploadFile = File(...), me: models.User = Depends(letter_admin), db: Session = Depends(get_db)):
    """نامه‌ای که موقع ثبت کنسلی/راکد گذاشته نشده بود، بعداً اضافه (یا عوض) می‌شود."""
    w = db.get(models.Withdrawal, wid)
    if not w:
        raise HTTPException(404, "مورد پیدا نشد")
    if w.status not in ("APPROVED", "PENDING"):
        raise HTTPException(409, "این مورد دیگر در کنسلی/راکد نیست")
    dest = await _save_letter(file, f"{w.id} {fe.clean_name(w.kind or 'کنسلی')} نامه")
    replaced = bool(w.letter_path)
    w.letter_path = str(dest)
    st = w.prev_state or {}
    if st.get("cancellation_id"):
        canc = db.get(models.Cancellation, st["cancellation_id"])
        if canc:
            canc.rescission_letter_path = str(dest)
    case = db.get(models.Case, w.case_id) if w.case_id else None
    if w.status == "APPROVED":
        _letter_into_folder(case, dest)
    services.log_action(db, user_id=me.id, entity_type="withdrawals", entity_id=w.id, action="WITHDRAW_LETTER_ADDED",
                        detail={"file": dest.name, "replaced": replaced})
    db.commit()
    return _out(db, w)


@router.post("/legacy/{case_id}/letter")
async def add_legacy_letter(case_id: int, file: UploadFile = File(...), me: models.User = Depends(letter_admin), db: Session = Depends(get_db)):
    """کنسلیِ قدیمی (پیش از فضای کنسلی‌ها): نامه روی همان رکورد کنسلی پرونده می‌نشیند."""
    case = db.get(models.Case, case_id)
    if not case or case.status != "CANCELLED":
        raise HTTPException(404, "پرونده‌ی کنسل‌شده پیدا نشد")
    old = db.query(models.Cancellation).filter_by(case_id=case.id).order_by(models.Cancellation.id.desc()).first()
    if old is None:
        old = models.Cancellation(case_id=case.id, cancel_reason="کنسلی ثبت‌شده پیش از فضای کنسلی‌ها", cancel_date=services.today_jalali_str(),
                                  finance_approval="APPROVED", manager_approval="APPROVED")
        db.add(old)
        db.flush()
    dest = await _save_letter(file, f"قدیمی {case.id} کنسلی نامه")
    old.rescission_letter_path = str(dest)
    _letter_into_folder(case, dest)
    services.log_action(db, user_id=me.id, entity_type="cases", entity_id=case.id, action="WITHDRAW_LETTER_ADDED",
                        detail={"file": dest.name, "legacy": True})
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- D-183: حذف و چرخاندن نامه (فقط مدیر و دسترسی کل)
ROTATABLE = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp"}


def _letter_holder(db: Session, wid: Optional[int], case_id: Optional[int]):
    """(مسیر نامه، تابع عوض کردن مسیر، پرونده، (نوع، شناسه) برای لاگ)"""
    if wid is not None:
        w = db.get(models.Withdrawal, wid)
        if not w:
            raise HTTPException(404, "مورد پیدا نشد")
        canc = None
        if (w.prev_state or {}).get("cancellation_id"):
            canc = db.get(models.Cancellation, w.prev_state["cancellation_id"])

        def set_path(v):
            if canc is not None and canc.rescission_letter_path == w.letter_path:
                canc.rescission_letter_path = v
            w.letter_path = v
        return w.letter_path, set_path, (db.get(models.Case, w.case_id) if w.case_id else None), ("withdrawals", w.id)
    case = db.get(models.Case, case_id)
    old = db.query(models.Cancellation).filter_by(case_id=case_id).order_by(models.Cancellation.id.desc()).first() if case else None
    if not old:
        raise HTTPException(404, "کنسلی این پرونده پیدا نشد")

    def set_legacy(v):
        old.rescission_letter_path = v
    return old.rescission_letter_path, set_legacy, case, ("cases", case.id)


def _delete_letter(db: Session, me, wid=None, case_id=None):
    path, set_path, case, (et, eid) = _letter_holder(db, wid, case_id)
    if not path:
        raise HTTPException(404, "نامه‌ای برای این مورد نیست")
    p = Path(path)
    if p.is_file():  # پاک نمی‌شود؛ به «حذف‌شده» می‌رود که برگشت‌پذیر بماند
        trash = LETTERS_DIR / "حذف‌شده"
        trash.mkdir(parents=True, exist_ok=True)
        dest = trash / p.name
        n = 2
        while dest.exists():
            dest = trash / f"{p.stem} ({n}){p.suffix}"
            n += 1
        shutil.move(str(p), str(dest))
    if case is not None and case.folder_path:
        copy = Path(case.folder_path) / fe.RESCISSION_DIR / p.name
        if copy.is_file():
            try:
                copy.unlink()
            except OSError:
                pass
    set_path(None)
    services.log_action(db, user_id=me.id, entity_type=et, entity_id=eid, action="WITHDRAW_LETTER_DELETED", detail={"file": p.name})
    db.commit()
    return {"ok": True}


def _rotate_letter(db: Session, me, deg: int, wid=None, case_id=None):
    from PIL import Image, ImageOps
    if deg not in (90, -90, 180):
        raise HTTPException(422, "زاویه باید ۹۰، منفی ۹۰ یا ۱۸۰ باشد")
    path, _, case, (et, eid) = _letter_holder(db, wid, case_id)
    if not path or not Path(path).is_file():
        raise HTTPException(404, "نامه‌ای برای این مورد نیست")
    p = Path(path)
    ext = p.suffix.lower()
    if ext not in ROTATABLE:
        raise HTTPException(422, "فقط نامه‌ی عکسی چرخانده می‌شود (PDF و Word نه)")
    tmp = p.with_name(p.stem + ".rotating" + p.suffix)
    with Image.open(p) as im:
        out = ImageOps.exif_transpose(im).rotate(-deg, expand=True)  # مثبت = ساعت‌گرد
        if ext in (".jpg", ".jpeg"):
            out = out.convert("RGB")
            out.save(tmp, quality=95)
        else:
            out.save(tmp)
    tmp.replace(p)
    _letter_into_folder(case, p)  # نسخه‌ی پوشه‌ی «فسخ قرارداد» هم به‌روز می‌شود
    services.log_action(db, user_id=me.id, entity_type=et, entity_id=eid, action="WITHDRAW_LETTER_ROTATED", detail={"file": p.name, "deg": deg})
    db.commit()
    return {"ok": True}


@router.delete("/{wid}/letter")
def delete_letter(wid: int, me: models.User = Depends(letter_admin), db: Session = Depends(get_db)):
    return _delete_letter(db, me, wid=wid)


@router.delete("/legacy/{case_id}/letter")
def delete_legacy_letter(case_id: int, me: models.User = Depends(letter_admin), db: Session = Depends(get_db)):
    return _delete_letter(db, me, case_id=case_id)


@router.post("/{wid}/letter/rotate")
def rotate_letter(wid: int, deg: int = 90, me: models.User = Depends(letter_admin), db: Session = Depends(get_db)):
    return _rotate_letter(db, me, deg, wid=wid)


@router.post("/legacy/{case_id}/letter/rotate")
def rotate_legacy_letter(case_id: int, deg: int = 90, me: models.User = Depends(letter_admin), db: Session = Depends(get_db)):
    return _rotate_letter(db, me, deg, case_id=case_id)


@router.get("/legacy/{case_id}/letter")
def legacy_letter(case_id: int, db: Session = Depends(get_db)):
    old = (db.query(models.Cancellation).filter_by(case_id=case_id).order_by(models.Cancellation.id.desc()).first())
    if not old or not old.rescission_letter_path or not Path(old.rescission_letter_path).is_file():
        raise HTTPException(404, "نامه‌ای برای این مورد نیست")
    return FileResponse(old.rescission_letter_path, filename=Path(old.rescission_letter_path).name)


@router.get("/{wid}/letter")
def letter(wid: int, db: Session = Depends(get_db)):
    w = db.get(models.Withdrawal, wid)
    if not w or not w.letter_path or not Path(w.letter_path).is_file():
        raise HTTPException(404, "نامه‌ای برای این مورد نیست")
    return FileResponse(w.letter_path, filename=Path(w.letter_path).name)


# ---------------------------------------------------------------- درخواست
@router.post("")
async def request_withdrawal(
    kind: str = Form(...),
    reason: str = Form(..., min_length=3),
    space: str = Form("cancel"),
    case_id: Optional[int] = Form(None),
    entry_id: Optional[int] = Form(None),
    file: Optional[UploadFile] = File(None),
    me: models.User = Depends(auth.require_user),
    db: Session = Depends(get_db),
):
    if space not in SPACES:
        raise HTTPException(422, "space باید cancel یا dormant باشد")
    if space == "cancel" and kind not in KINDS:
        raise HTTPException(422, "نوع باید کنسلی، انصراف یا فسخ باشد")
    if space == "dormant" and kind not in DORMANT_KINDS:
        raise HTTPException(422, "دلیل راکد باید یکی از این‌ها باشد: " + "، ".join(DORMANT_KINDS))
    case = db.get(models.Case, case_id) if case_id else None
    entry = db.get(models.SanjeshEntry, entry_id) if entry_id else None
    if case_id and not case or entry_id and not entry or not (case or entry):
        raise HTTPException(404, "پرونده یا ردیف سنجش پیدا نشد")
    if entry and not case and entry.case_id:
        case = db.get(models.Case, entry.case_id)
    person_id = case.person_id if case else entry.person_id
    if not person_id and entry:
        person = db.query(models.Person).filter_by(national_id=entry.national_id).first()
        person_id = person.id if person else None
    if not person_id:
        # داوطلبِ فقط-سنجش که هنوز شخص ندارد: از همان ردیف ساخته می‌شود تا در فضای کنسلی‌ها نام و تماس داشته باشد
        parts = (entry.full_name or "").split(" ", 1)
        person = models.Person(first_name=parts[0], last_name=parts[1] if len(parts) > 1 else "", national_id=entry.national_id,
                               phone_mobile=entry.phone)
        db.add(person)
        db.flush()
        entry.person_id = person_id = person.id
    if case and case.status == "CANCELLED":
        raise HTTPException(409, "این پرونده همین حالا در کنسلی‌هاست")
    if case and case.status == "DORMANT":
        raise HTTPException(409, "این پرونده همین حالا راکد است؛ اول از «راکد» برگردانید")
    if entry and entry.withdrawn_id:
        raise HTTPException(409, "این داوطلب همین حالا در کنسلی‌ها یا راکد است")
    if _pending_for(db, person_id):
        raise HTTPException(409, "برای این شخص یک درخواست (کنسلی یا راکد) در انتظار تأیید هست")
    w = models.Withdrawal(kind=kind, space=space, source="sanjesh" if entry and not case_id else "services", person_id=person_id,
                          case_id=case.id if case else None, entry_id=entry.id if entry else None, reason=reason.strip(),
                          requested_by=me.id, status="PENDING")
    db.add(w)
    db.flush()
    if file is not None and file.filename:
        data = await file.read()
        if data:
            LETTERS_DIR.mkdir(parents=True, exist_ok=True)
            ext = Path(file.filename).suffix.lower() or ".pdf"
            dest = LETTERS_DIR / f"{w.id} {fe.clean_name(kind)} نامه{ext}"
            dest.write_bytes(data)
            w.letter_path = str(dest)
    services.log_action(db, user_id=me.id, entity_type="withdrawals", entity_id=w.id, action="WITHDRAW_REQUESTED",
                        detail={"kind": kind, "reason": reason, "case_id": w.case_id, "entry_id": w.entry_id})
    if _is_admin(me):  # خودِ مدیر/دسترسی کل: همین درخواست تأیید است
        _execute(db, w, me, note="ثبت و تأیید هم‌زمان توسط " + me.full_name)
    db.commit()
    return _out(db, w)


# ---------------------------------------------------------------- تأیید / رد
class Decision(BaseModel):
    decision: Literal["APPROVED", "REJECTED"]
    note: Optional[str] = None


@router.post("/{wid}/decide")
def decide(wid: int, payload: Decision, me: models.User = Depends(manager), db: Session = Depends(get_db)):
    w = db.get(models.Withdrawal, wid)
    if not w:
        raise HTTPException(404, "درخواست پیدا نشد")
    if w.status != "PENDING":
        raise HTTPException(409, "این درخواست قبلاً بررسی شده است")
    if payload.decision == "REJECTED":
        w.status, w.decided_by, w.decided_at, w.decision_note = "REJECTED", me.id, _now(), payload.note
        services.log_action(db, user_id=me.id, entity_type="withdrawals", entity_id=w.id, action="WITHDRAW_REJECTED", detail={"note": payload.note})
    else:
        _execute(db, w, me, note=payload.note)
    db.commit()
    return _out(db, w)


def _execute(db: Session, w: models.Withdrawal, me: models.User, note: Optional[str] = None) -> None:
    """اجرای کنسلی: همه‌ی تغییرات در prev_state ثبت می‌شود."""
    st: dict = {}
    case = db.get(models.Case, w.case_id) if w.case_id else None
    moved = None
    dormant = _space(w) == "dormant"
    if case and case.status in ("CANCELLED", "DORMANT"):
        raise HTTPException(409, "این پرونده همین حالا کنسل یا راکد است")
    if case:
        st["case_status"] = case.status
        # D-120: کل پوشه به «<سال>/کنسلی ها» یا «<سال>/راکد ها» (راکد: دوره‌ی خدمت باز می‌ماند)
        moved = services.move_case_folder_to_space(db, case, _space(w), None if dormant else w.letter_path)
        if moved:
            st.update(previous_folder=str(moved[0]), new_folder=str(moved[1]))
    if case and dormant:
        case.status = "DORMANT"
    elif case:
        periods = db.query(models.ServicePeriod).filter_by(case_id=case.id, status="خدمات").all()
        for sp in periods:
            sp.status = "انصراف"
        st["closed_periods"] = [sp.id for sp in periods]
        case.status = "CANCELLED"
        canc = models.Cancellation(case_id=case.id, cancel_date=services.today_jalali_str(), cancel_reason=f"{w.kind}: {w.reason}",
                                   previous_folder_path=st.get("previous_folder"), rescission_letter_path=w.letter_path,
                                   finance_approval="APPROVED", manager_approval="APPROVED")
        db.add(canc)
        db.flush()
        st["cancellation_id"] = canc.id
    # همه‌ی ردیف‌های سنجش همین شخص از لیست‌ها برداشته می‌شوند
    p = db.get(models.Person, w.person_id)
    q = db.query(models.SanjeshEntry).filter(models.SanjeshEntry.withdrawn_id.is_(None))
    entries = q.filter((models.SanjeshEntry.person_id == w.person_id) | (models.SanjeshEntry.national_id == p.national_id)
                       | (models.SanjeshEntry.case_id == (case.id if case else -1))).all()
    for e in entries:
        e.withdrawn_id = w.id
    st["hidden_entries"] = [e.id for e in entries]
    if w.entry_id:
        e = db.get(models.SanjeshEntry, w.entry_id)
        if e:
            per = db.get(models.SanjeshPeriod, e.period_id)
            st.update(entry_level=e.level, sanjesh_period_title=per.title if per else None)
    w.prev_state = st
    w.status, w.decided_by, w.decided_at, w.decision_note = "APPROVED", me.id, _now(), note
    w.withdraw_date = services.today_jalali_str()
    try:
        services.log_action(db, user_id=me.id, entity_type="withdrawals", entity_id=w.id, action="WITHDRAW_APPROVED",
                            detail={"kind": w.kind, "space": _space(w), "case_id": w.case_id, "entries": st["hidden_entries"], "folder": st.get("new_folder")})
        if case:
            services.log_action(db, user_id=me.id, entity_type="cases", entity_id=case.id, action="DORMANT" if dormant else "CANCELLED",
                                detail={"reason": f"{w.kind}: {w.reason}", "withdrawal": w.id})
        db.flush()
    except Exception:
        if moved:
            shutil.move(str(moved[1]), str(moved[0]))
        raise


# ---------------------------------------------------------------- برگشت
class RestoreIn(BaseModel):
    reason: str = Field(min_length=3)
    target: Literal["services", "sanjesh"]
    # خدمات: «reopen» همان دوره‌های بسته‌شده یا «new» دوره‌ی خدمت تازه
    period_mode: Literal["reopen", "new"] = "reopen"
    entry_year: Optional[int] = Field(default=None, ge=1390, le=1499)
    entry_term: Optional[Literal["مهر", "بهمن"]] = None
    level: Optional[str] = Field(default=None, pattern=r"^0[1-7]$")
    education_system: Optional[str] = None
    major: Optional[str] = None
    accepted_university: Optional[str] = None
    university_student_id: Optional[str] = None
    # سنجش: کدام دوره + مشخصات ردیف (مقطع، نظام، رشته‌ها) تا اطلاعات ناقص نماند
    sanjesh_period_id: Optional[int] = None
    majors: Optional[list[str]] = None


def _restore_info(db: Session, w: Optional[models.Withdrawal], case: Optional[models.Case], person_id: int) -> dict:
    """پیش‌فرض‌های فرم برگشت: کد موسسه، دوره‌های خدمت قبلی و آخرین ردیف سنجش."""
    st = (w.prev_state or {}) if w else {}
    dormant = bool(w) and _space(w) == "dormant"
    periods = []
    if case:
        closed = set(st.get("closed_periods") or [])
        for sp in sorted(case.service_periods, key=lambda x: x.id):
            reopen = (sp.status == "خدمات") if dormant else (sp.id in closed or (not w and sp.status == "انصراف"))
            periods.append({"id": sp.id, "entry_year": sp.entry_year, "entry_term": sp.entry_term, "level": sp.level,
                            "education_system": sp.education_system, "major": sp.major, "accepted_university": sp.accepted_university,
                            "university_student_id": sp.university_student_id, "status": sp.status, "reopen": reopen})
    q = db.query(models.SanjeshEntry).filter(models.SanjeshEntry.person_id == person_id)
    last = q.order_by(models.SanjeshEntry.id.desc()).first()
    return {
        "code": (case.institute_code if case else None), "case_level": case.level if case else None,
        "case_system": case.education_system if case else None, "periods": periods,
        "sanjesh": {"period_id": last.period_id, "level": last.level, "education_system": last.education_system, "majors": last.majors or [],
                    "accepted_university": last.accepted_university} if last else None,
    }


@router.get("/{wid}/restore-info", dependencies=[Depends(manager)])
def restore_info(wid: int, db: Session = Depends(get_db)):
    w = db.get(models.Withdrawal, wid)
    if not w:
        raise HTTPException(404, "مورد پیدا نشد")
    return _restore_info(db, w, db.get(models.Case, w.case_id) if w.case_id else None, w.person_id)


@router.get("/legacy/{case_id}/restore-info", dependencies=[Depends(manager)])
def restore_info_legacy(case_id: int, db: Session = Depends(get_db)):
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    return _restore_info(db, None, case, case.person_id)


@router.post("/{wid}/restore")
def restore(wid: int, payload: RestoreIn, me: models.User = Depends(manager), db: Session = Depends(get_db)):
    w = db.get(models.Withdrawal, wid)
    if not w:
        raise HTTPException(404, "مورد پیدا نشد")
    return _restore(db, w, payload, me)


@router.post("/legacy/{case_id}/restore")
def restore_legacy(case_id: int, payload: RestoreIn, me: models.User = Depends(manager), db: Session = Depends(get_db)):
    """کنسلیِ قدیمی (پیش از این فضا): اول یک رکورد کنسلی برایش ساخته و بعد برگشت داده می‌شود."""
    case = db.get(models.Case, case_id)
    if not case or case.status != "CANCELLED":
        raise HTTPException(404, "پرونده‌ی کنسل‌شده پیدا نشد")
    old = db.query(models.Cancellation).filter_by(case_id=case.id).order_by(models.Cancellation.id.desc()).first()
    st = {"case_status": "ACTIVE", "closed_periods": [sp.id for sp in case.service_periods if sp.status == "انصراف"],
          "previous_folder": old.previous_folder_path if old else None, "new_folder": case.folder_path,
          "cancellation_id": old.id if old else None, "hidden_entries": []}
    w = models.Withdrawal(kind="کنسلی", source="services", person_id=case.person_id, case_id=case.id,
                          reason=old.cancel_reason if old else "کنسلی قدیمی", letter_path=old.rescission_letter_path if old else None,
                          status="APPROVED", prev_state=st, withdraw_date=old.cancel_date if old else None)
    db.add(w)
    db.flush()
    return _restore(db, w, payload, me)


def _restore(db: Session, w: models.Withdrawal, payload: RestoreIn, me: models.User) -> dict:
    if w.status != "APPROVED":
        raise HTTPException(409, "فقط موردی که در کنسلی‌هاست برگشت داده می‌شود")
    if not w.person_id:  # D-119: ردیف اکسل بدون کد ملی
        raise HTTPException(409, "این ردیف از اکسل کد ملی ندارد و به شخصی در سامانه وصل نیست؛ برای برگشت، او را از «ثبت‌نام جدید» یا لیست سنجش وارد کنید")
    st = dict(w.prev_state or {})
    case = db.get(models.Case, w.case_id) if w.case_id else None
    target: dict = {"target": payload.target}
    uni = services.check_university(db, payload.accepted_university) if payload.accepted_university else None
    if payload.target == "services":
        if not case:
            raise HTTPException(409, "این داوطلب پرونده ندارد؛ فقط به سنجش برمی‌گردد")
        if payload.period_mode == "new":
            if not (payload.entry_year and payload.entry_term):
                raise HTTPException(422, "برای دوره‌ی خدمت تازه، سال و نوبت ورود را بدهید")
            lv = payload.level or case.level
            if lv == "05":  # D-80: ۰۵ اول کاردانی، بعد کارشناسی
                lv = "03" if db.query(models.ServicePeriod).filter_by(case_id=case.id, level="02").count() else "02"
            services.check_contract_covers(db, case, lv)
            sp = models.ServicePeriod(case_id=case.id, entry_year=payload.entry_year, entry_term=payload.entry_term,
                                      level=lv, education_system=payload.education_system or case.education_system,
                                      major=payload.major, accepted_university=uni,
                                      university_student_id=payload.university_student_id, status="خدمات")
            db.add(sp)
            db.flush()
            target.update(period_mode="new", service_period_id=sp.id, entry_year=sp.entry_year, entry_term=sp.entry_term, level=sp.level)
        else:
            ids = st.get("closed_periods") or []
            periods = db.query(models.ServicePeriod).filter(models.ServicePeriod.id.in_(ids or [-1])).all()
            if _space(w) == "dormant":  # راکد دوره را نبسته بود: همان دوره‌ی باز ادامه پیدا می‌کند
                periods = db.query(models.ServicePeriod).filter_by(case_id=case.id, status="خدمات").all()
            if not periods:
                raise HTTPException(409, "دوره‌ی خدمت قبلی‌ای برای بازکردن نیست؛ «دوره‌ی خدمت تازه» را انتخاب کنید")
            for sp in periods:
                sp.status = "خدمات"
            # مشخصاتِ ویرایش‌شده در فرم برگشت روی آخرین دوره‌ی بازشده
            sp = max(periods, key=lambda x: x.id)
            if payload.entry_year:
                sp.entry_year = payload.entry_year
            if payload.entry_term:
                sp.entry_term = payload.entry_term
            if payload.level:
                sp.level = payload.level
            if payload.education_system:
                sp.education_system = payload.education_system
            if payload.major is not None:
                sp.major = payload.major.strip() or sp.major
            if payload.accepted_university:
                sp.accepted_university = services.check_university(db, payload.accepted_university, sp.accepted_university)
            if payload.university_student_id is not None:
                sp.university_student_id = payload.university_student_id.strip() or sp.university_student_id
            target.update(period_mode="reopen", service_period_ids=[x.id for x in periods])
        case.status = "ACTIVE"
    else:
        per = db.get(models.SanjeshPeriod, payload.sanjesh_period_id) if payload.sanjesh_period_id else None
        if not per:
            raise HTTPException(422, "دوره‌ی سنجش مقصد را انتخاب کنید")
        target.update(sanjesh_period_id=per.id, sanjesh_period=per.title)
        if case:
            case.status = "SANJESH"
    # ردیف‌های سنجش پنهان‌شده دوباره دیده می‌شوند
    hidden = db.query(models.SanjeshEntry).filter(models.SanjeshEntry.withdrawn_id == w.id).all()
    for e in hidden:
        e.withdrawn_id = None
    if payload.target == "sanjesh" and not any(e.period_id == payload.sanjesh_period_id for e in hidden):
        base = max(hidden, key=lambda e: e.id) if hidden else None
        p = db.get(models.Person, w.person_id)
        advisor = (base.advisor_id if base else None) or (case.advisor_id if case else None) or me.id
        ne = models.SanjeshEntry(period_id=payload.sanjesh_period_id, person_id=w.person_id, case_id=case.id if case else None,
                                 full_name=f"{p.first_name} {p.last_name}".strip(), national_id=p.national_id,
                                 phone=(base.phone if base else None) or p.phone_mobile or p.phone_landline or "—",
                                 level=(base.level if base else None) or (case.level if case and case.level != "04" else None),
                                 majors=base.majors if base else [], education_system=(base.education_system if base else None) or
                                 (case.education_system if case else "ندارد"), advisor_id=advisor, registration_status="در_انتظار")
        db.add(ne)
        db.flush()
        target["new_entry_id"] = ne.id
    if payload.target == "sanjesh":
        e = (db.query(models.SanjeshEntry).filter_by(period_id=payload.sanjesh_period_id, person_id=w.person_id)
             .order_by(models.SanjeshEntry.id.desc()).first())
        if e:
            if payload.level:
                e.level = payload.level
            if payload.education_system:
                e.education_system = payload.education_system
            if payload.majors:
                e.majors = [m.strip() for m in payload.majors if m and m.strip()][:3]
            if payload.accepted_university:
                e.accepted_university = services.check_university(db, payload.accepted_university, e.accepted_university)
    # پوشه برمی‌گردد سر جای قبلی (اگر آن جا پر شده باشد، با پسوند «برگشتی»)
    if case and case.folder_path and Path(case.folder_path).is_dir() and st.get("previous_folder"):
        src, back = Path(case.folder_path), Path(st["previous_folder"])
        try:
            fe._safe(FILES_ROOT, back)
            if back.exists():
                back = back.with_name(back.name + " (برگشتی)")
            back.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(back))
            services.rebase_case_paths(db, case, str(src), str(back))
            case.folder_path = str(back)
            target["folder"] = _rel(str(back))
        except Exception as e:  # پوشه سر جایش در «کنسلی ها» می‌ماند؛ برگشت پرونده انجام می‌شود
            target["folder_error"] = str(e)
    if case and st.get("cancellation_id"):
        old = db.get(models.Cancellation, st["cancellation_id"])
        if old:
            db.delete(old)
    target["space"] = _space(w)
    w.status, w.restore_reason, w.restore_target, w.restored_by, w.restored_at = "RESTORED", payload.reason.strip(), target, me.id, _now()
    services.log_action(db, user_id=me.id, entity_type="withdrawals", entity_id=w.id, action="WITHDRAW_RESTORED",
                        detail={"reason": payload.reason, **target})
    if case:
        services.log_action(db, user_id=me.id, entity_type="cases", entity_id=case.id,
                            action="RESTORED_FROM_DORMANT" if _space(w) == "dormant" else "RESTORED_FROM_CANCEL",
                            detail={"reason": payload.reason, **target})
    db.commit()
    return _out(db, w)

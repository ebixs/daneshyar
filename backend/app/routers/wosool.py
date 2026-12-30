"""
D-113: «ماشین وصول مطالبات» داخل سامانه — فقط مالی (حسابداری)، مدیر و دسترسی کل.

بارگذاری اکسل ← اجرای همان موتور تطبیق (engines/wosool_engine.py، منطق دست‌نخورده) ← خروجی اکسل.
فایل‌ها روی سرور: <FILES_ROOT>/_وصول مطالبات/<تاریخ و ساعت>/ (ورودی) و همان‌جا /Excel (خروجی).
داشبورد مدیریتی همان داشبورد قبلی است که از سامانه باز می‌شود و تاریخچه‌اش روی سرور است.
"""
from __future__ import annotations

import re
import shutil
import threading
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import auth, launcher, models, services
from .. import wosool_people as wp  # D-171
from .. import wosool_accounting as wa  # D-194
from ..config import FILES_ROOT
from ..database import get_db
from ..engines import folder_engine as fe

router = APIRouter(prefix="/wosool", tags=["wosool"])
finance = auth.require_perm("wosool")  # D-117: پیش‌فرض مالی، مدیر، دسترسی کل
ASSETS = Path(__file__).resolve().parents[1] / "assets" / "wosool"
WOSOOL_DIR = "_وصول مطالبات"
MAX_UPLOAD = 40 * 1024 * 1024
_ENGINE_LOCK = wp.ENGINE_LOCK  # موتور stdout را جمع می‌کند؛ دو اجرای همزمان نه (به‌روزرسانی اکسل از سامانه هم، D-171)


def _root() -> Path:
    return FILES_ROOT / WOSOOL_DIR


def _out(db: Session, r: models.WosoolRun, users: Optional[dict] = None) -> dict:
    users = users or {u.id: u.full_name for u in db.query(models.User).all()}
    return {
        "id": r.id, "input_name": r.input_name, "status": r.status, "stats": r.stats or {}, "error": r.error,
        "output_name": Path(r.output_path).name if r.output_path else None,
        "has_output": bool(r.output_path and Path(r.output_path).is_file()),
        "created_by": users.get(r.created_by), "created_at": services.from_utc(r.created_at),
    }


def _run(db: Session, rid: int) -> models.WosoolRun:
    r = db.get(models.WosoolRun, rid)
    if not r:
        raise HTTPException(404, "پردازش پیدا نشد")
    return r


def _send(path: Path) -> FileResponse:
    fe._safe(FILES_ROOT, path)
    if not path.is_file():
        raise HTTPException(404, "فایل روی سرور پیدا نشد")
    return FileResponse(path, filename=path.name,
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(path.name)}"})


@router.get("/runs", dependencies=[Depends(finance)])
def list_runs(db: Session = Depends(get_db)):
    users = {u.id: u.full_name for u in db.query(models.User).all()}
    return [_out(db, r, users) for r in db.query(models.WosoolRun).order_by(models.WosoolRun.id.desc()).limit(200)]


@router.post("/runs")
async def create_run(file: UploadFile = File(...), me: models.User = Depends(finance), db: Session = Depends(get_db)):
    """فایل اکسل (شیت‌های main_sheet_ebi و main_sheet_ahmadi) ← پردازش ← خروجی اکسل در سرور."""
    name = Path(file.filename or "wosool.xlsx").name
    if Path(name).suffix.lower() not in (".xlsx", ".xlsm"):
        raise HTTPException(422, "فقط فایل اکسل (xlsx) با شیت‌های main_sheet_ebi و main_sheet_ahmadi")
    data = await file.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "حجم فایل بیشتر از ۴۰ مگابایت است")
    from starlette.concurrency import run_in_threadpool
    # D-178: پردازش (۱۰ تا ۴۰ ثانیه) در threadpool؛ قبلاً در این مدت کل سرور برای همه می‌ایستاد
    return await run_in_threadpool(_create_run_sync, name, data, me, db)


async def _read_xlsx(file: UploadFile, what: str) -> bytes:
    name = Path(file.filename or "x.xlsx").name
    if Path(name).suffix.lower() not in (".xlsx", ".xlsm"):
        raise HTTPException(422, f"{what} باید فایل اکسل (xlsx) باشد")
    data = await file.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "حجم فایل بیشتر از ۴۰ مگابایت است")
    return data


def _base_run(db: Session, base_run_id: Optional[int]) -> models.WosoolRun:
    """D-194: فایل پایه = خروجی آخرین پردازش موفق (یا پردازش انتخابی)."""
    q = db.query(models.WosoolRun).filter(models.WosoolRun.status == "OK")
    r = q.filter(models.WosoolRun.id == base_run_id).first() if base_run_id else q.order_by(models.WosoolRun.id.desc()).first()
    if r is None or not r.output_path or not Path(r.output_path).is_file():
        raise HTTPException(422, "خروجی پردازش قبلیِ موفق روی سرور پیدا نشد؛ یک بار «فایل کامل وصول» را پردازش کنید")
    return r


def _accounting_preview(data: bytes, acc_name: str, base_run_id: Optional[int], db: Session) -> tuple:
    parsed = wa.parse_accounting(data)
    base = _base_run(db, base_run_id)
    info = {"accounting_file": acc_name, "sheet": parsed["sheet"], **parsed["summary"],
            "base": {"id": base.id, "name": Path(base.output_path).name, "created_at": services.from_utc(base.created_at)},
            **wa.compare(base.output_path, parsed)}
    return parsed, base, info


@router.post("/accounting/preview")
async def accounting_preview(file: UploadFile = File(...), base_run_id: Optional[int] = Form(None),
                             me: models.User = Depends(finance), db: Session = Depends(get_db)):
    """D-194: پیش‌نمایش اکسل حسابداری — بدون ساختن فایل یا پردازش."""
    data = await _read_xlsx(file, "اکسل حسابداری")
    from starlette.concurrency import run_in_threadpool
    _, _, info = await run_in_threadpool(_accounting_preview, data, Path(file.filename or "").name, base_run_id, db)
    return info


@router.post("/runs/from-accounting")
async def create_run_from_accounting(file: UploadFile = File(...), base_run_id: Optional[int] = Form(None),
                                     me: models.User = Depends(finance), db: Session = Depends(get_db)):
    """D-194: اکسل حسابداری ← جایگزین جدول main_sheet_ahmadi در خروجی آخرین پردازش ← همان پردازش همیشگی."""
    data = await _read_xlsx(file, "اکسل حسابداری")
    acc_name = Path(file.filename or "حسابداری.xlsx").name
    from starlette.concurrency import run_in_threadpool

    def work():
        parsed, base, info = _accounting_preview(data, acc_name, base_run_id, db)
        built = wa.build_input(base.output_path, parsed)
        return _create_run_sync(wa.base_name(base.output_path), built, me, db,
                                accounting=(acc_name, data, {k: info[k] for k in ("rows", "removed_as_paid", "new_terms")} | {"base_run": base.id}))
    return await run_in_threadpool(work)


def _create_run_sync(name: str, data: bytes, me: models.User, db: Session, accounting: Optional[tuple] = None) -> dict:
    y, m, d = services.today_jalali()
    stamp = f"{y:04d}-{m:02d}-{d:02d}_{services.now_tehran().strftime('%H-%M-%S')}"
    folder = _root() / stamp
    folder.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r'[\\/:*?"<>|]', "_", name)
    src = folder / safe
    src.write_bytes(data)
    if accounting:  # D-194: اکسل حسابداریِ داده‌شده هم کنار ورودی نگه داشته می‌شود
        acc_name, acc_data, _ = accounting
        (folder / ("حسابداری - " + re.sub(r'[\\/:*?"<>|]', "_", acc_name))).write_bytes(acc_data)

    run = models.WosoolRun(input_name=name, input_path=str(src), created_by=me.id)
    try:
        from ..engines.wosool_engine import run_engine
        with _ENGINE_LOCK:
            try:  # D-171: حافظه از اکسلِ ورودی (کسی که همه‌ی اقساطش در این پردازش پاس می‌شود هم)
                wp.ensure_seeded(db)
                wp.learn_from_file(db, str(src))
                db.commit()  # D-178: قفل نوشتن دیتابیس در طول اجرای موتور نگه داشته نشود
            except Exception:  # noqa: BLE001 — پردازش اصلی نباید به‌خاطر حافظه متوقف شود
                db.rollback()
            res = run_engine(str(src))
        run.output_path = res.get("output_file")
        run.log = res.get("log")
        run.stats = {k: v for k, v in res.items() if k not in ("output_file", "log")}
        run.status = "OK"
        try:  # D-171: تغییرهای سامانه + کارشناسِ قسط بی‌کارشناس از حافظه + ستون توضیحات (منطق موتور دست‌نخورده)
            fin = wp.finalize(db, run.output_path)
            db.rollback()  # D-178: فقط خواندن بود؛ نوشتن‌های کوتاهِ بعدی در تراکنش تازه
            db.query(models.WosoolPerson).filter_by(pending=True).update({"pending": False})
            wp.learn_from_file(db, run.output_path)
            run.stats = {**run.stats, "no_coach": len(fin["no_coach"]), "memory_filled": fin["changed_rows"]}
            if fin.get("phone_mismatch_removed"):  # D-174: مغایرتِ فقط از تلفنِ اصلاح‌شده‌ی عمدی
                run.stats["phone_mismatch_removed"] = fin["phone_mismatch_removed"]
            if fin.get("mismatch_count") is not None:
                run.stats["mismatch_count"] = fin["mismatch_count"]
        except Exception as e:  # noqa: BLE001 — خروجی موتور سالم می‌ماند؛ فقط گزارش
            run.stats = {**run.stats, "memory_error": f"{type(e).__name__}: {e}"}
    except Exception as e:  # خطای داده (شیت/ستون نبود) — پیام برای کاربر
        run.status, run.error = "ERROR", f"{type(e).__name__}: {e}"
    if accounting:
        run.stats = {**(run.stats or {}), "accounting": {"file": accounting[0], **accounting[2]}}
    db.add(run)
    db.flush()
    services.log_action(db, user_id=me.id, entity_type="wosool_runs", entity_id=run.id, action="WOSOOL_RUN",
                        detail={"file": name, "status": run.status, **(run.stats or {})})
    db.commit()
    return {**_out(db, run), "log": run.log}


@router.get("/runs/{rid}", dependencies=[Depends(finance)])
def get_run(rid: int, db: Session = Depends(get_db)):
    r = _run(db, rid)
    return {**_out(db, r), "log": r.log}


@router.get("/runs/{rid}/output", dependencies=[Depends(finance)])
def run_output(rid: int, db: Session = Depends(get_db)):
    r = _run(db, rid)
    if not r.output_path:
        raise HTTPException(404, "این پردازش خروجی ندارد")
    services.log_file_access(db, entity_type="wosool_runs", entity_id=r.id, action="WOSOOL_DOWNLOADED", file=Path(r.output_path).name)
    return _send(Path(r.output_path))


@router.get("/runs/{rid}/input", dependencies=[Depends(finance)])
def run_input(rid: int, db: Session = Depends(get_db)):
    return _send(Path(_run(db, rid).input_path))


@router.get("/runs/{rid}/output/open", dependencies=[Depends(finance)])
def run_output_open(rid: int, request: Request, db: Session = Depends(get_db)):
    r = _run(db, rid)
    if not r.output_path:
        raise HTTPException(404, "این پردازش خروجی ندارد")
    return launcher.open_on_desktop(request, Path(r.output_path))


@router.delete("/runs/{rid}")
def delete_run(rid: int, me: models.User = Depends(auth.require_roles("مدیر")), db: Session = Depends(get_db)):
    """پاک کردن یک پردازش اشتباه (فایل‌های ورودی و خروجی همان پردازش هم از سرور پاک می‌شوند)."""
    r = _run(db, rid)
    folder = Path(r.input_path).parent
    if folder.parent == _root() and folder.is_dir():
        fe._safe(FILES_ROOT, folder)
        shutil.rmtree(folder, ignore_errors=True)
    services.log_action(db, user_id=me.id, entity_type="wosool_runs", entity_id=r.id, action="WOSOOL_DELETED", detail={"file": r.input_name})
    db.query(models.WosoolSnapshot).filter_by(run_id=r.id).delete()
    db.delete(r)
    db.commit()
    return {"deleted": True}


# ---------------------------------------------------------------- داشبورد

class SnapshotIn(BaseModel):
    ts: int
    run_id: Optional[int] = None
    data: dict


@router.get("/snapshots", dependencies=[Depends(finance)])
def list_snapshots(db: Session = Depends(get_db)):
    return [{"ts": s.ts, "run_id": s.run_id, "data": s.data} for s in db.query(models.WosoolSnapshot).order_by(models.WosoolSnapshot.ts)]


@router.post("/snapshots")
def save_snapshot(payload: SnapshotIn, me: models.User = Depends(finance), db: Session = Depends(get_db)):
    """هر بار باز کردن خروجی یک پردازش فقط یک عکس‌فوری دارد (همان قبلی جایگزین می‌شود)."""
    q = db.query(models.WosoolSnapshot)
    old = q.filter_by(run_id=payload.run_id).first() if payload.run_id else None
    if old is not None:  # تاریخ همان پردازش ثابت می‌ماند
        old.data = {**payload.data, "ts": old.ts}
    elif (same := q.filter_by(ts=payload.ts).first()) is not None:
        same.data = payload.data
    else:
        db.add(models.WosoolSnapshot(ts=payload.ts, run_id=payload.run_id, data=payload.data, created_by=me.id))
    db.commit()
    return {"ok": True}


@router.delete("/snapshots")
def clear_snapshots(me: models.User = Depends(auth.require_roles("مدیر")), db: Session = Depends(get_db)):
    n = db.query(models.WosoolSnapshot).delete()
    services.log_action(db, user_id=me.id, entity_type="wosool_runs", entity_id=0, action="WOSOOL_DELETED", detail={"snapshots": n})
    db.commit()
    return {"deleted": n}


@router.get("/dashboard", response_class=HTMLResponse, dependencies=[Depends(finance)])
def dashboard():
    return HTMLResponse((ASSETS / "dashboard.html").read_text(encoding="utf-8"),
                        headers={"Cache-Control": "no-store", "X-Frame-Options": "SAMEORIGIN"})


@router.get("/static/{name}")
def static(name: str):
    """کتابخانه‌های داشبورد (بدون داده)؛ بدون اینترنت هم کار می‌کند."""
    path = ASSETS / name
    if name not in ("xlsx.full.min.js", "chart.umd.min.js", "html2canvas.min.js") or not path.is_file():
        raise HTTPException(404, "پیدا نشد")
    return FileResponse(path, media_type="application/javascript", headers={"Cache-Control": "max-age=604800"})


# ---------------------------------------------------------------- D-114: گزارش سررسید از فایل وصول

_COLS = ("term", "telephone", "date", "price_of_mounth", "state", "name_family", "status", "coach", "counter")


def _jdate(v):
    """تاریخ سررسید main_sheet_ebi ← (سال، ماه، روز) شمسی؛ متن شمسی (۱۴۰۵/۰۷/۰۱، 405-7-1)،
    عدد ۸ رقمی (14050701)، تاریخ میلادی اکسل یا عدد سریال اکسل."""
    from datetime import date, datetime, timedelta
    if v is None or v == "":
        return None
    if isinstance(v, (datetime, date)):
        return services.gregorian_to_jalali(v.year, v.month, v.day)
    if isinstance(v, (int, float)):
        n = int(v)
        if 13000101 <= n <= 14991230:
            return n // 10000, n // 100 % 100, n % 100
        if 20000 < n < 80000:  # سریال اکسل
            d = date(1899, 12, 30) + timedelta(days=n)
            return services.gregorian_to_jalali(d.year, d.month, d.day)
        return None
    s = str(v).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")).strip()
    m = re.match(r"^(\d{2,4})\s*[/\-.]\s*(\d{1,2})\s*[/\-.]\s*(\d{1,2})", s)
    if not m:
        return None
    y, mo, d = (int(x) for x in m.groups())
    if y < 100:
        y += 1400
    elif y < 1000:
        y += 1000
    if 1300 < y < 1500 and 1 <= mo <= 12 and 1 <= d <= 31:
        return y, mo, d
    if y > 1900:  # میلادی متنی
        return services.gregorian_to_jalali(y, mo, d)
    return None


def _amount(v) -> int:
    """مبلغ/عدد: «20,000,000.00»، «۲۰٬۰۰۰٬۰۰۰ ریال» یا عدد اکسل ← عدد صحیح (بدون صفرهای اعشار)."""
    from .reports import _money_value
    x = _money_value(v)
    return x if isinstance(x, int) else 0


def _parse_jalali_param(s: str):
    if not s:
        return None
    t = _jdate(s)
    if not t:
        raise HTTPException(422, f"تاریخ نامعتبر: {s} (مثل ۱۴۰۵/۰۸/۰۱)")
    return t


@router.post("/dues.xlsx")
async def dues_from_wosool(date_from: str = Form(""), date_to: str = Form(""), run_id: Optional[int] = Form(None),
                           file: Optional[UploadFile] = File(None), me: models.User = Depends(finance), db: Session = Depends(get_db)):
    """گزارش سررسید از شیت main_sheet_ebi یک فایل وصول (خروجی یک پردازش یا فایل بارگذاری‌شده) در بازه‌ی انتخابی."""
    from openpyxl import load_workbook
    import io as _io
    if file is not None and file.filename:
        data = await file.read()
        src_name = file.filename
    else:
        r = _run(db, run_id) if run_id else (db.query(models.WosoolRun).filter(models.WosoolRun.output_path.isnot(None))
                                             .order_by(models.WosoolRun.id.desc()).first())
        if r is None or not r.output_path or not Path(r.output_path).is_file():
            raise HTTPException(404, "هنوز خروجی وصولی روی سرور نیست؛ فایل را بارگذاری کنید")
        data = Path(r.output_path).read_bytes()
        src_name = Path(r.output_path).name
    try:
        wb = load_workbook(_io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise HTTPException(422, "فایل اکسل خوانده نشد")
    name = next((n for n in wb.sheetnames if n.strip() == "main_sheet_ebi"), None)
    if not name:
        raise HTTPException(422, "شیت main_sheet_ebi در این فایل نیست")
    rows = list(wb[name].iter_rows(values_only=True))
    hdr_i, cols = None, {}
    for i, row in enumerate(rows[:6]):
        names = [str(c).strip().lower() if c is not None else "" for c in row]
        if "term" in names and "date" in names:
            hdr_i, cols = i, {n: j for j, n in enumerate(names) if n in _COLS}
            break
    if hdr_i is None:
        raise HTTPException(422, "سرستون‌های term و date در main_sheet_ebi پیدا نشد")
    lo, hi = _parse_jalali_param(date_from), _parse_jalali_param(date_to)
    get = lambda row, k: row[cols[k]] if k in cols and cols[k] < len(row) else None
    out, bad = [], 0
    for row in rows[hdr_i + 1:]:
        term = get(row, "term")
        if term in (None, "") or _amount(term) <= 0:
            continue
        jd = _jdate(get(row, "date"))
        if jd is None:
            bad += 1
            continue
        if (lo and jd < lo) or (hi and jd > hi):
            continue
        out.append((jd, row))
    out.sort(key=lambda x: (x[0], _amount(get(x[1], "term"))))
    fmt = lambda t: f"{t[0]:04d}/{t[1]:02d}/{t[2]:02d}"
    data_rows, total, red_total = [], 0, 0
    for i, (jd, row) in enumerate(out, 1):
        amt = _amount(get(row, "price_of_mounth"))
        st = str(get(row, "status") or "").strip()
        total += amt
        red_total += amt if st == "قرمز" else 0
        data_rows.append([i, fmt(jd), str(get(row, "name_family") or "").strip(), get(row, "telephone"),
                          amt, st or "عادی", str(get(row, "coach") or "").strip(), str(get(row, "state") or "").strip(),
                          get(row, "term")])
    data_rows.append([])
    first_total = len(data_rows) + 2  # ردیف اکسل (سرستون = ۱)
    data_rows.append(["", "جمع کل", f"{len(out)} قسط", "", total, "", "", "", ""])
    data_rows.append(["", "جمع بدون قرمز", "", "", total - red_total, "", "", "", ""])
    data_rows.append(["", "جمع قرمز", "", "", red_total, "", "", "", ""])
    if bad:
        data_rows.append(["", f"{bad} ردیف تاریخ نامعتبر داشت و در گزارش نیامد", "", "", "", "", "", "", ""])
    from .reports import _xlsx
    services.log_action(db, user_id=me.id, entity_type="wosool_runs", entity_id=run_id or 0, action="WOSOOL_DUES_REPORT",
                        detail={"file": src_name, "from": date_from, "to": date_to, "rows": len(out)})
    db.commit()
    title = "سررسید اقساط از وصول"
    return _xlsx(title, ["ردیف", "تاریخ سررسید", "نام و نام خانوادگی", "تلفن", "مبلغ (ریال)", "وضعیت", "کارشناس پیگیری", "state", "term"],
                 data_rows, [10, 16.6, 32, 15.7, 15.3, 11.3, 18.9, 14.9, 11], bold_rows={first_total, first_total + 1, first_total + 2})


# ---------------------------------------------------------------- D-171: افراد، کارشناس، قرمز/نمایندگی، توضیح

def _latest_index(db: Session):
    run = wp.latest_run(db)
    if run is None or not Path(run.output_path).is_file():
        return None, {"unpaid": [], "paid": []}
    return run, wp.load_index(run.output_path)


def _options(db: Session, idx: dict) -> dict:
    coaches, agencies = {}, {}
    for r in idx["unpaid"]:
        if r["coach"]:
            coaches.setdefault(wp.norm(r["coach"]), r["coach"])
        if r["status"] and r["status"] != wp.RED:
            agencies.setdefault(wp.norm(r["status"]), r["status"])
    for p in db.query(models.WosoolPerson).all():
        if wp.clean(p.coach):
            coaches.setdefault(wp.norm(p.coach), wp.clean(p.coach))
        if wp.clean(p.status) and p.status != wp.RED:
            agencies.setdefault(wp.norm(p.status), wp.clean(p.status))
    coaches.setdefault(wp.norm(wp.REPRESENTATION_COACH), wp.REPRESENTATION_COACH)
    return {"coaches": sorted(coaches.values()), "agencies": sorted(agencies.values())}


_CODE = re.compile(r"(?<!\d)(1[34]\d{9})(?!\d)")
_FA_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")


def _person_out(db: Session, key: str, idx: dict, p: Optional[models.WosoolPerson], today: str, detail=False) -> dict:
    un = [r for r in idx["unpaid"] if r["key"] == key]
    pd_ = [r for r in idx["paid"] if r["key"] == key]
    name = (p.display_name if p else None) or (un[0]["name"] if un else pd_[0]["name"] if pd_ else key)
    if p is not None:
        status, coach = wp.effective(p)
    else:
        status = wp.RED if any(r["status"] == wp.RED for r in un) else next((r["status"] for r in un if r["status"]), "")
        coach = next((r["coach"] for r in un if r["coach"]), "")
    m = _CODE.search(name.translate(_FA_DIGITS))
    case = db.query(models.Case).filter(models.Case.institute_code == m.group(1)).first() if m else None
    over = [r for r in un if r["date"] and r["date"] <= today]
    out = {
        "key": key, "name": name, "status": status, "coach": coach,
        "normal_coach": wp.clean(p.coach) if p is not None else coach,  # پیشنهاد برای خروج از قرمز/نمایندگی
        "note": (p.note if p is not None else None) or "", "pending": bool(p is not None and p.pending),
        "unpaid_count": len(un), "unpaid_sum": sum(r["amount"] for r in un),
        "overdue_count": len(over), "overdue_sum": sum(r["amount"] for r in over),
        "paid_count": len(pd_), "paid_sum": sum(r["amount"] for r in pd_),
        "phone": (wp.clean(p.phone) if p is not None and wp.clean(p.phone) else "") or next((r["phone"] for r in un if r["phone"]), ""),
        "phone_fixed": bool(p is not None and wp.clean(p.phone)),
        "level": next((r["level"] for r in un if r["level"]), ""),
        "case_id": case.id if case else None,
        "no_coach_rows": sum(1 for r in un if not r["status"] and not r["coach"]),
    }
    if detail:
        out["notes"] = _notes_out(db, p) if p is not None and p.id is not None else []
        out["note_tags"] = list(wp.NOTE_TAGS)
        out["unpaid"] = sorted(un, key=lambda r: r["date"])
        out["paid"] = sorted(pd_, key=lambda r: r["date"])
    return out


# ---- D-212: تاریخچه‌ی توضیح‌ها (ثبت‌شده‌ها فقط با «دسترسی کل» اصلاح/حذف می‌شوند)

NOTES_ADMIN = "دسترسی_کل"
_SOURCE_LABEL = {"legacy": "قبل از تاریخچه", "excel": "از اکسل بارگذاری‌شده"}


def _utcnow():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _when(dt) -> str:
    t = services.from_utc(dt)
    return f"{services.to_jalali_str(t)} {t:%H:%M}" if t else ""


def _notes_out(db: Session, p: models.WosoolPerson) -> list[dict]:
    rows = (db.query(models.WosoolNote).filter_by(person_id=p.id)
            .order_by(models.WosoolNote.created_at.desc(), models.WosoolNote.id.desc()).all())
    ids = {i for n in rows for i in (n.created_by, n.edited_by, n.deleted_by) if i}
    names = {u.id: u.full_name for u in db.query(models.User).filter(models.User.id.in_(ids))} if ids else {}
    return [{
        "id": n.id, "text": "" if n.deleted else n.text, "tag": n.tag or "", "promise_date": n.promise_date or "",
        "source": n.source, "source_label": _SOURCE_LABEL.get(n.source, ""),
        "by": names.get(n.created_by, ""), "at": _when(n.created_at),
        "edited": bool(n.edited_at), "edited_by": names.get(n.edited_by, ""), "edited_at": _when(n.edited_at),
        "original_text": "" if n.deleted else (n.original_text or ""),
        "deleted": bool(n.deleted), "deleted_by": names.get(n.deleted_by, ""), "deleted_at": _when(n.deleted_at),
    } for n in rows]


def _sync_note(p: models.WosoolPerson, db: Session) -> None:
    """آخرین توضیحِ حذف‌نشده (با تاریخ) ← p.note ← ستون «توضیحات» اکسل."""
    latest = wp.active_notes(db, p.id)
    p.note = wp.note_line(latest[0], _when(latest[0].created_at)) if latest else None


def _check_note(text: str, tag: Optional[str], promise_date: Optional[str]) -> tuple[str, Optional[str], Optional[str]]:
    text, tag = (text or "").strip(), wp.clean(tag) or None
    if tag is not None and tag not in wp.NOTE_TAGS:
        raise HTTPException(422, "برچسب نامعتبر است")
    if not text and tag is None:
        raise HTTPException(422, "متن توضیح یا برچسب لازم است")
    if len(text) > 2000:
        raise HTTPException(422, "توضیح خیلی بلند است (حداکثر ۲۰۰۰ نویسه)")
    pd_ = None
    if tag == wp.PROMISE_TAG and wp.clean(promise_date):
        t = _parse_jalali_param(promise_date)
        if not t:
            raise HTTPException(422, "تاریخ قول پرداخت نامعتبر است (مثلاً ۱۴۰۵/۱۰/۰۵)")
        pd_ = f"{t[0]:04d}/{t[1]:02d}/{t[2]:02d}"
    return text, tag, pd_


def _add_note(db: Session, me: models.User, p: models.WosoolPerson, text: str, tag=None, promise_date=None):
    if p.id is None:
        db.flush()
    n = models.WosoolNote(person_id=p.id, text=text, tag=tag, promise_date=promise_date, source="user",
                          created_by=me.id, created_at=_utcnow())
    db.add(n)
    db.flush()
    _sync_note(p, db)
    return n


def _today() -> str:
    y, m, d = services.today_jalali()
    return f"{y:04d}/{m:02d}/{d:02d}"


@router.get("/people", dependencies=[Depends(finance)])
def search_people(q: str = "", db: Session = Depends(get_db)):
    """جست‌وجوی نام یا کد موسسه در آخرین اکسل وصول + حافظه (حداکثر ۵۰ نفر)."""
    wp.ensure_seeded(db)
    run, idx = _latest_index(db)
    reg = wp.registry(db)
    nq = wp.norm(q.translate(_FA_DIGITS))
    keys, seen = [], set()
    for k in [r["key"] for r in idx["unpaid"]] + list(reg) + [r["key"] for r in idx["paid"]]:
        if k and k not in seen and (not nq or nq in k):
            seen.add(k)
            keys.append(k)
            if len(keys) >= 50:
                break
    today = _today()
    return {"run_id": run.id if run else None, "items": [_person_out(db, k, idx, reg.get(k), today) for k in keys],
            **_options(db, idx), "sync": wp.SYNC}


@router.get("/people/no-coach", dependencies=[Depends(finance)])
def people_without_coach(db: Session = Depends(get_db)):
    """قسط‌های غیرقرمزِ بی‌کارشناس در آخرین اکسل (نفر تازه‌ی بی‌سابقه): یک بار تعیین، بعد قسط‌های بعدی خودکار."""
    wp.ensure_seeded(db)
    run, idx = _latest_index(db)
    reg = wp.registry(db)
    today = _today()
    keys = []
    for r in idx["unpaid"]:
        if not r["status"] and not r["coach"] and r["key"] not in keys:
            p = reg.get(r["key"])
            if p is None or not wp.effective(p)[1] and not wp.effective(p)[0]:
                keys.append(r["key"])
    return {"items": [_person_out(db, k, idx, reg.get(k), today) for k in keys], **_options(db, idx), "sync": wp.SYNC}


@router.get("/people/sync", dependencies=[Depends(finance)])
def people_sync(db: Session = Depends(get_db)):
    return {**wp.SYNC, "pending": db.query(models.WosoolPerson).filter_by(pending=True).count()}


@router.post("/people/sync")
def people_sync_now(me: models.User = Depends(finance)):
    from ..database import SessionLocal
    wp.schedule_refresh(SessionLocal, delay=0.1)
    return wp.SYNC


@router.get("/people/{key}")
def get_person(key: str, me: models.User = Depends(finance), db: Session = Depends(get_db)):
    run, idx = _latest_index(db)
    reg = wp.registry(db)
    if key not in reg and not any(r["key"] == key for r in idx["unpaid"] + idx["paid"]):
        raise HTTPException(404, "این نفر در وصول پیدا نشد")
    return {**_person_out(db, key, idx, reg.get(key), _today(), detail=True), **_options(db, idx),
            "notes_admin": me.role == NOTES_ADMIN}


class PersonEditIn(BaseModel):
    status: Optional[str] = None  # "" عادی | «قرمز» | نام نمایندگی
    coach: Optional[str] = None
    note: Optional[str] = None
    phone: Optional[str] = None  # D-174


class AssignIn(BaseModel):
    items: list[dict]  # [{key, coach}]


def _canon(value: str, known: list[str]) -> Optional[str]:
    return next((k for k in known if wp.norm(k) == wp.norm(value)), None)


def _edit(db: Session, me: models.User, key: str, payload: PersonEditIn, idx: dict, opts: dict) -> dict:
    p = db.query(models.WosoolPerson).filter_by(name_key=key).first()
    if p is None:
        row = next((r for r in idx["unpaid"] + idx["paid"] if r["key"] == key), None)
        if row is None:
            raise HTTPException(404, "این نفر در وصول پیدا نشد")
        p = models.WosoolPerson(name_key=key, display_name=row["name"], pending=False)
        db.add(p)
    before = {"status": wp.clean(p.status), "coach": wp.clean(p.coach), "note": p.note or "", "phone": wp.clean(p.phone)}
    admin = me.role in auth.ADMIN_ROLES
    data = payload.model_dump(exclude_unset=True)
    if "status" in data and data["status"] is not None:
        st = wp.clean(data["status"])
        if st and st != wp.RED:
            canon = _canon(st, opts["agencies"])
            if canon is None and not admin:
                raise HTTPException(403, "نمایندگی تازه را فقط مدیر یا دسترسی کل اضافه می‌کند")
            st = canon or st
        p.status = st
    if wp.clean(data.get("coach")):
        co = wp.clean(data["coach"])
        canon = _canon(co, opts["coaches"])
        if canon is None and not admin:
            raise HTTPException(403, "نام کارشناس تازه را فقط مدیر یا دسترسی کل اضافه می‌کند")
        co = canon or co
        if co == wp.REPRESENTATION_COACH and not wp.clean(p.status):
            raise HTTPException(422, "«مدیر» کارشناس نمایندگی‌هاست؛ برای نمایندگی، نمایندگی را انتخاب کنید")
        p.coach = co
    if not wp.clean(p.status) and not wp.clean(p.coach):
        raise HTTPException(422, "قسط غیرقرمز نباید بی‌کارشناس بماند؛ کارشناس را انتخاب کنید")
    new_note = None
    if "note" in data and (data["note"] or "").strip() and (data["note"] or "").strip() != wp.clean(p.note):
        new_note = (data["note"] or "").strip()  # D-212: توضیح تازه = ردیف تازه‌ی تاریخچه؛ قبلی‌ها پاک نمی‌شوند
    if data.get("phone") is not None:
        ph = wp.norm_phone(data["phone"])
        current = next((r["phone"] for r in idx["unpaid"] if r["key"] == key and r["phone"]), "")
        if ph and not (len(ph) == 11 and ph.startswith("09")):
            raise HTTPException(422, "شماره‌ی همراه باید ۱۱ رقم و با ۰۹ شروع شود")
        p.phone = ph if ph and ph != current else (None if not ph or ph == current and not p.phone else ph)
    if new_note:
        _add_note(db, me, p, *_check_note(new_note, None, None))
    after = {"status": wp.clean(p.status), "coach": wp.clean(p.coach), "note": p.note or "", "phone": wp.clean(p.phone)}
    if after == before and p.id is not None:
        return after
    p.pending = True
    p.updated_by = me.id
    db.flush()
    services.log_action(db, user_id=me.id, entity_type="wosool_people", entity_id=p.id, action="WOSOOL_PERSON_UPDATED",
                        detail={"name": p.display_name, "before": before, "after": after})
    return after


@router.patch("/people/{key}")
def edit_person(key: str, payload: PersonEditIn, me: models.User = Depends(finance), db: Session = Depends(get_db)):
    """کارشناس، قرمز / نمایندگی و توضیح یک نفر ← حافظه + آخرین اکسل (چند ثانیه بعد) + پردازش بعدی."""
    from ..database import SessionLocal
    run, idx = _latest_index(db)
    _edit(db, me, key, payload, idx, _options(db, idx))
    db.commit()
    wp.schedule_refresh(SessionLocal)
    return {**_person_out(db, key, idx, wp.registry(db).get(key), _today(), detail=True), **_options(db, idx), "sync": wp.SYNC}


@router.post("/people/assign")
def assign_coaches(payload: AssignIn, me: models.User = Depends(finance), db: Session = Depends(get_db)):
    """تعیین کارشناس چند نفرِ بی‌کارشناس با هم (یک بار نوشتن در اکسل)."""
    from ..database import SessionLocal
    run, idx = _latest_index(db)
    opts = _options(db, idx)
    n = 0
    for it in payload.items:
        if wp.clean(it.get("coach")):
            _edit(db, me, it["key"], PersonEditIn(coach=it["coach"]), idx, opts)
            n += 1
    db.commit()
    if n:
        wp.schedule_refresh(SessionLocal)
    return {"assigned": n, "sync": wp.SYNC}


class NoteIn(BaseModel):
    text: str = ""
    tag: Optional[str] = None
    promise_date: Optional[str] = None


def _person_or_new(db: Session, key: str, idx: dict) -> models.WosoolPerson:
    p = db.query(models.WosoolPerson).filter_by(name_key=key).first()
    if p is None:
        row = next((r for r in idx["unpaid"] + idx["paid"] if r["key"] == key), None)
        if row is None:
            raise HTTPException(404, "این نفر در وصول پیدا نشد")
        p = models.WosoolPerson(name_key=key, display_name=row["name"], pending=False)
        db.add(p)
        db.flush()
    return p


def _note_done(db: Session, me: models.User, key: str, idx: dict, p: models.WosoolPerson) -> dict:
    from ..database import SessionLocal
    p.pending = True
    p.updated_by = me.id
    db.commit()
    wp.schedule_refresh(SessionLocal)
    return {**_person_out(db, key, idx, wp.registry(db).get(key), _today(), detail=True), **_options(db, idx),
            "notes_admin": me.role == NOTES_ADMIN, "sync": wp.SYNC}


@router.post("/people/{key}/notes")
def add_person_note(key: str, payload: NoteIn, me: models.User = Depends(finance), db: Session = Depends(get_db)):
    """D-212: توضیح تازه با زمان و نویسنده (قبلی‌ها می‌مانند)؛ آخرینش در ستون «توضیحات» اکسل."""
    run, idx = _latest_index(db)
    p = _person_or_new(db, key, idx)
    text, tag, pd_ = _check_note(payload.text, payload.tag, payload.promise_date)
    n = _add_note(db, me, p, text, tag, pd_)
    services.log_action(db, user_id=me.id, entity_type="wosool_people", entity_id=p.id, action="WOSOOL_NOTE_ADDED",
                        detail={"name": p.display_name, "note_id": n.id, "tag": tag, "promise_date": pd_, "text": text[:300]})
    return _note_done(db, me, key, idx, p)


def _own_note(db: Session, me: models.User, key: str, note_id: int):
    if me.role != NOTES_ADMIN:
        raise HTTPException(403, "توضیح ثبت‌شده را فقط «دسترسی کل» اصلاح یا حذف می‌کند")
    p = db.query(models.WosoolPerson).filter_by(name_key=key).first()
    n = db.get(models.WosoolNote, note_id)
    if p is None or n is None or n.person_id != p.id or n.deleted:
        raise HTTPException(404, "این توضیح پیدا نشد")
    return p, n


@router.patch("/people/{key}/notes/{note_id}")
def edit_person_note(key: str, note_id: int, payload: NoteIn, me: models.User = Depends(finance), db: Session = Depends(get_db)):
    """D-212: اصلاح توضیح ثبت‌شده — فقط دسترسی کل؛ متن اصلی و «اصلاح شد توسط … در …» می‌ماند."""
    run, idx = _latest_index(db)
    p, n = _own_note(db, me, key, note_id)
    text, tag, pd_ = _check_note(payload.text, payload.tag, payload.promise_date)
    if (text, tag, pd_) == (n.text, n.tag, n.promise_date):
        return _note_done(db, me, key, idx, p)
    before = {"text": n.text, "tag": n.tag, "promise_date": n.promise_date}
    if n.original_text is None:
        n.original_text = n.text
    n.text, n.tag, n.promise_date = text, tag, pd_
    n.edited_by, n.edited_at = me.id, _utcnow()
    db.flush()
    _sync_note(p, db)
    services.log_action(db, user_id=me.id, entity_type="wosool_people", entity_id=p.id, action="WOSOOL_NOTE_EDITED",
                        detail={"name": p.display_name, "note_id": n.id, "before": before,
                                "after": {"text": text, "tag": tag, "promise_date": pd_}})
    return _note_done(db, me, key, idx, p)


@router.delete("/people/{key}/notes/{note_id}")
def delete_person_note(key: str, note_id: int, me: models.User = Depends(finance), db: Session = Depends(get_db)):
    """D-212: حذف توضیح — فقط دسترسی کل؛ ردیف نمی‌رود، «حذف شد توسط … در …» نشان داده می‌شود و متنش در لاگ می‌ماند."""
    run, idx = _latest_index(db)
    p, n = _own_note(db, me, key, note_id)
    n.deleted, n.deleted_by, n.deleted_at = True, me.id, _utcnow()
    db.flush()
    _sync_note(p, db)
    services.log_action(db, user_id=me.id, entity_type="wosool_people", entity_id=p.id, action="WOSOOL_NOTE_DELETED",
                        detail={"name": p.display_name, "note_id": n.id, "text": n.text, "tag": n.tag})
    return _note_done(db, me, key, idx, p)


# ---------------------------------------------------------------- D-177: سررسیدهای یک تاریخ / بازه، داخل سامانه

@router.get("/dues", dependencies=[Depends(finance)])
def dues_list(date_from: str = "", date_to: str = "", status: str = "all", coach: str = "", q: str = "",
              include_paid: bool = False, db: Session = Depends(get_db)):
    """اقساط مانده‌ی آخرین اکسل وصول (main_sheet_ebi) با سررسید در بازه؛ اختیاری: پرداخت‌شده‌های همان بازه
    (شیت «چک‌های پاس‌شده حذف‌شده»). status: all | normal | red | agency."""
    lo, hi = _parse_jalali_param(date_from), _parse_jalali_param(date_to)
    fmt = lambda t: f"{t[0]:04d}/{t[1]:02d}/{t[2]:02d}" if t else ""
    lo_s, hi_s = fmt(lo), fmt(hi)
    if lo_s and hi_s and lo_s > hi_s:
        raise HTTPException(422, "تاریخ «از» بعد از «تا» است")
    run, idx = _latest_index(db)
    reg = wp.registry(db)
    nq = wp.norm(q.translate(_FA_DIGITS))
    in_range = lambda d: bool(d) and len(d) == 10 and (not lo_s or d >= lo_s) and (not hi_s or d <= hi_s)
    rows = []
    for r in idx["unpaid"]:
        if not in_range(r["date"]):
            continue
        st = r["status"]
        kind = "red" if st == wp.RED else "agency" if st else "normal"
        if status != "all" and kind != status:
            continue
        if coach and wp.norm(r["coach"]) != wp.norm(coach):
            continue
        if nq and nq not in r["key"]:
            continue
        p = reg.get(r["key"])
        rows.append({"key": r["key"], "term": r["term"], "date": r["date"], "name": r["name"], "amount": r["amount"],
                     "phone": (wp.clean(p.phone) if p is not None and wp.clean(p.phone) else "") or r["phone"],
                     "level": r["level"], "status": st, "coach": r["coach"], "note": (p.note if p is not None else None) or "",
                     "paid": False})
    if include_paid:
        for r in idx["paid"]:
            if not in_range(r["date"]) or (nq and nq not in r["key"]):
                continue
            p = reg.get(r["key"])
            st, co = wp.effective(p) if p is not None else ("", "")
            kind = "red" if st == wp.RED else "agency" if st else "normal"
            if (status != "all" and kind != status) or (coach and wp.norm(co) != wp.norm(coach)):
                continue
            rows.append({"key": r["key"], "term": r["term"], "date": r["date"], "name": r["name"], "amount": r["amount"],
                         "phone": "", "level": "", "status": st, "coach": co, "note": (p.note if p is not None else None) or "",
                         "paid": True, "registered": r.get("registered", "")})
    rows.sort(key=lambda x: (x["date"], x["name"]))
    unpaid = [x for x in rows if not x["paid"]]
    by_coach = {}
    for x in unpaid:
        k = x["coach"] or ("قرمز (بی‌کارشناس)" if x["status"] == wp.RED else "بدون کارشناس")
        c = by_coach.setdefault(k, {"coach": k, "count": 0, "amount": 0})
        c["count"] += 1
        c["amount"] += x["amount"]
    today = _today()
    return {
        "run_id": run.id if run else None, "items": rows,
        "totals": {
            "count": len(unpaid), "amount": sum(x["amount"] for x in unpaid),
            "normal": sum(x["amount"] for x in unpaid if x["status"] != wp.RED),
            "red": sum(x["amount"] for x in unpaid if x["status"] == wp.RED),
            "overdue_count": sum(1 for x in unpaid if x["date"] < today),
            "paid_count": sum(1 for x in rows if x["paid"]), "paid_amount": sum(x["amount"] for x in rows if x["paid"]),
            "people": len({x["key"] for x in unpaid}),
        },
        "by_coach": sorted(by_coach.values(), key=lambda c: -c["amount"]),
        "today": today, **_options(db, idx),
    }

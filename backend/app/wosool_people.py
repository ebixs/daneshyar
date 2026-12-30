"""
D-171: افراد در «وصول مطالبات» — جست‌وجو، بدهی، کارشناس، قرمز/نمایندگی و توضیح؛ بدون دست زدن به منطق موتور.

- حافظه‌ی هر نفر در جدول wosool_people (کلید: نام نرمال‌شده، دقیقاً مثل موتور). از هر اکسل ورودی و خروجی یاد گرفته می‌شود،
  پس وقتی همه‌ی اقساط کسی پاس شد و از اکسل رفت، کارشناسش فراموش نمی‌شود.
- تغییر از سامانه (pending) در main_sheet_ebi همان ردیف‌های نفر نوشته می‌شود و موتور یک بار دیگر روی همان فایل اجرا
  می‌شود تا شیت کارشناس‌ها/قرمزها/نمایندگی‌ها درست شوند (اجرای دوباره روی خروجی خودش چیزی را عوض نمی‌کند؛
  فقط شیت «اقساط جدید اضافه شده» خالی می‌شود که این‌جا برگردانده می‌شود).
- بعد از هر پردازش: قسط غیرقرمزِ بی‌کارشناس از حافظه کارشناس می‌گیرد؛ آن‌که هیچ سابقه‌ای ندارد در فهرست «بدون کارشناس».
- ستون «توضیحات» در شیت‌های فهرستی (main_sheet_ebi، کارشناس‌ها، قرمزها، نمایندگی‌ها، اقساط جدید) از حافظه نوشته می‌شود.
"""
from __future__ import annotations

import copy
import os
import re
import shutil
import tempfile
import threading
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.styles import PatternFill
from openpyxl.utils import get_column_letter

from . import models

RED = "قرمز"
REPRESENTATION_COACH = "مدیر"  # همان قانون موتور: نمایندگی ← مدیر
NOTE_COL = "توضیحات"
MAIN = "main_sheet_ebi"
AHMADI = "main_sheet_ahmadi"
NEW_SHEET = "اقساط جدید اضافه شده"
PAID_SHEET = "چک‌های پاس‌شده حذف‌شده"
ENGINE_LOCK = threading.RLock()  # موتور stdout را جمع می‌کند؛ دو اجرای همزمان نه
RED_FILL = "FFC7CE"
REP_FILL = "BDD7EE"


def norm(value) -> str:
    """عین normalize_name موتور."""
    s = "" if value is None or (isinstance(value, float) and value != value) else str(value)
    s = s.strip().replace("ي", "ی").replace("ك", "ک").replace("‌", "").replace("‍", "")
    return re.sub(r"\s+", "", s).casefold()


def clean(value) -> str:
    if value is None or (isinstance(value, float) and value != value):
        return ""
    return str(value).strip()


def norm_phone(v) -> str:
    """همراه ایران ← «09xxxxxxxxx»؛ هر چیز دیگر ← رقم‌ها همان‌طور."""
    if v is None or (isinstance(v, float) and v != v):
        return ""
    if isinstance(v, float):
        v = int(v)
    d = re.sub(r"\D", "", str(v).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")))
    return "0" + d if len(d) == 10 and d.startswith("9") else d


def phone_cell(phone: str):
    """قالب ستون telephone اکسل وصول: عدد بی‌صفرِ اول (مثل 9000000100)."""
    d = norm_phone(phone)
    return int(d[1:]) if len(d) == 11 and d.startswith("0") else (int(d) if d else None)


def effective(p) -> tuple[str, str]:
    """(status, coach) که در اکسل نوشته می‌شود — همان قانون موتور: قرمز بی‌کارشناس، نمایندگی با مدیر."""
    st = clean(p.status)
    if st == RED:
        return RED, ""
    if st:
        return st, REPRESENTATION_COACH
    return "", clean(p.coach)


# ---------------------------------------------------------------- خواندن شیت‌ها

def _header(ws):
    for r in range(1, min(5, ws.max_row) + 1):
        vals = [ws.cell(r, c).value for c in range(1, ws.max_column + 1)]
        names = {str(v).strip().lower(): i + 1 for i, v in enumerate(vals) if v is not None}
        if "term" in names:
            return r, names
    return None, {}


def _is_list_sheet(ws) -> bool:
    if ws.title in (AHMADI, PAID_SHEET):
        return False
    _, cols = _header(ws)
    return {"term", "name_family", "status", "coach"} <= set(cols)


def _rows(ws):
    """[(row_index, {header: value})] ردیف‌های داده (ردیف بی‌نام رد می‌شود)."""
    hr, cols = _header(ws)
    if hr is None:
        return []
    out = []
    for r in range(hr + 1, ws.max_row + 1):
        d = {h: ws.cell(r, c).value for h, c in cols.items()}
        if clean(d.get("name_family")):
            out.append((r, d))
    return out


def summarize(rows) -> dict:
    """کلید ← {name, status, coach, note} از ردیف‌های یک شیت (قرمز اولویت دارد؛ کارشناسِ ردیف‌های عادی)."""
    by = {}
    for _, d in rows:
        by.setdefault(norm(d["name_family"]), []).append(d)
    out = {}
    for key, ds in by.items():
        statuses = [clean(d.get("status")) for d in ds]
        status = RED if RED in statuses else next((s for s in statuses if s), "")
        coaches = Counter(clean(d.get("coach")) for d in ds if not clean(d.get("status")) and clean(d.get("coach")))
        notes = [clean(d.get(NOTE_COL.lower())) for d in ds if clean(d.get(NOTE_COL.lower()))]
        out[key] = {"name": clean(ds[0]["name_family"]), "status": status,
                    "coach": coaches.most_common(1)[0][0] if coaches else "", "note": notes[0] if notes else ""}
    return out


# ---------------------------------------------------------------- حافظه

def registry(db) -> dict:
    return {p.name_key: p for p in db.query(models.WosoolPerson).all()}


def learn_from_file(db, path: str) -> int:
    """حافظه از main_sheet_ebi یک فایل (جز نفرهایی که تغییرِ سامانه‌ایِ مصرف‌نشده دارند). کارشناس هرگز پاک نمی‌شود."""
    wb = load_workbook(path, read_only=False)
    try:
        if MAIN not in wb.sheetnames:
            return 0
        ws = wb[MAIN]
        _, cols = _header(ws)
        has_note = NOTE_COL.lower() in cols
        info = summarize(_rows(ws))
    finally:
        wb.close()
    reg = registry(db)
    n = 0
    excel_notes = []
    for key, i in info.items():
        if not key:
            continue
        p = reg.get(key)
        if p is None:
            p = models.WosoolPerson(name_key=key, display_name=i["name"], pending=False)
            db.add(p)
            reg[key] = p
        if p.pending:
            continue
        p.display_name = i["name"] or p.display_name
        p.status = i["status"]
        if not i["status"] and i["coach"]:
            p.coach = i["coach"]
        if has_note and clean(i["note"]) and clean(i["note"]) != clean(p.note):
            # D-212: اکسل تاریخچه را پاک/بازنویسی نمی‌کند؛ توضیحِ تازه‌ی اکسل یک ردیف تاریخچه می‌شود
            p.note = clean(i["note"])
            excel_notes.append(p)
        n += 1
    db.flush()
    for p in excel_notes:
        db.add(models.WosoolNote(person_id=p.id, text=p.note, source="excel",
                                 created_at=datetime.now(timezone.utc).replace(tzinfo=None)))
    db.flush()
    return n


# ---------------------------------------------------------------- D-212: تاریخچه‌ی توضیح‌ها

NOTE_TAGS = ("تماس گرفته شد", "قول پرداخت داد", "جواب نداد", "شماره اشتباهه", "سایر")
PROMISE_TAG = "قول پرداخت داد"


def note_line(n, when: str) -> str:
    """متنِ ستون «توضیحات» اکسل از یک ردیف تاریخچه: «۱۴۰۵/۰۹/۳۰ ۱۰:۲۰ — قول پرداخت داد (تا ۱۴۰۵/۱۰/۰۵): متن»."""
    if n.source == "legacy":
        return clean(n.text)
    head = n.tag or ""
    if n.tag == PROMISE_TAG and n.promise_date:
        head += f" (تا {n.promise_date})"
    body = f"{head}: {clean(n.text)}" if head and clean(n.text) else head or clean(n.text)
    return f"{when} — {body}" if when else body


def active_notes(db, person_id: int) -> list:
    return (db.query(models.WosoolNote).filter_by(person_id=person_id, deleted=False)
            .order_by(models.WosoolNote.created_at.desc(), models.WosoolNote.id.desc()).all())


def migrate_notes(db) -> int:
    """D-212: توضیحِ فعلیِ هر نفر ← اولین ردیف تاریخچه («قبل از تاریخچه»)؛ فقط برای کسانی که هنوز تاریخچه ندارند."""
    have = {pid for (pid,) in db.query(models.WosoolNote.person_id).distinct()}
    n = 0
    for p in db.query(models.WosoolPerson).filter(models.WosoolPerson.note.isnot(None)).all():
        if p.id in have or not clean(p.note):
            continue
        db.add(models.WosoolNote(person_id=p.id, text=clean(p.note), source="legacy",
                                 created_by=p.updated_by, created_at=p.updated_at))
        n += 1
    if n:
        db.commit()
    return n


def ensure_seeded(db) -> None:
    """بار اول: حافظه از همه‌ی پردازش‌های قبلی (قدیم به جدید)."""
    if db.query(models.WosoolPerson.id).first():
        return
    for r in db.query(models.WosoolRun).filter_by(status="OK").order_by(models.WosoolRun.id):
        for p in (r.input_path, r.output_path):
            if p and Path(p).is_file():
                try:
                    learn_from_file(db, p)
                except Exception:  # فایل قدیمیِ ناقص؛ از بقیه یاد گرفته می‌شود
                    pass
    db.commit()


# ---------------------------------------------------------------- نوشتن در اکسل

def _apply_registry(wb, reg) -> int:
    """تغییرهای سامانه (pending) روی همه‌ی ردیف‌های نفر؛ قسط عادیِ بی‌کارشناس ← از حافظه. فقط status و coach."""
    changed = 0
    for name in (MAIN, NEW_SHEET):
        if name not in wb.sheetnames:
            continue
        ws = wb[name]
        _, cols = _header(ws)
        if not {"status", "coach"} <= set(cols):
            continue
        for r, d in _rows(ws):
            p = reg.get(norm(d["name_family"]))
            if p is None:
                continue
            st, co = clean(d.get("status")), clean(d.get("coach"))
            if clean(p.phone) and "telephone" in cols and norm_phone(d.get("telephone")) != norm_phone(p.phone):
                ws.cell(r, cols["telephone"]).value = phone_cell(p.phone)
                if name == MAIN:
                    changed += 1
            if p.pending or (not st and not co and (clean(p.status) or clean(p.coach))):
                target = effective(p)
            else:
                continue
            if (st, co) != target:
                ws.cell(r, cols["status"]).value = target[0] or None
                ws.cell(r, cols["coach"]).value = target[1] or None
                if name == MAIN:
                    changed += 1
    return changed


def _copy_style(src, dst):
    dst.font = copy.copy(src.font)
    dst.alignment = copy.copy(src.alignment)
    dst.border = copy.copy(src.border)
    dst.number_format = src.number_format


def _fix_table(ws, hr):
    last = ws.max_row
    while last > hr and all(ws.cell(last, c).value is None for c in range(1, ws.max_column + 1)):
        last -= 1
    for t in ws.tables.values():
        t.ref = f"A{hr}:{get_column_letter(ws.max_column)}{max(last, hr + 1)}"


def _write_notes_and_fills(wb, reg):
    for ws in wb.worksheets:
        if not _is_list_sheet(ws):
            continue
        hr, cols = _header(ws)
        c = cols.get(NOTE_COL.lower())
        if c is None:
            c = ws.max_column + 1
            ws.cell(hr, c).value = NOTE_COL
            _copy_style(ws.cell(hr, c - 1), ws.cell(hr, c))
            ws.cell(hr, c).fill = copy.copy(ws.cell(hr, c - 1).fill)
            if hr > 1 and ws.cell(hr - 1, 1).value is not None:  # سطر عنوانِ merge‌شده تا ستون تازه
                for mr in list(ws.merged_cells.ranges):
                    if mr.min_row == hr - 1 == mr.max_row:
                        ws.unmerge_cells(str(mr))
                        ws.merge_cells(start_row=hr - 1, start_column=1, end_row=hr - 1, end_column=c)
            ws.column_dimensions[get_column_letter(c)].width = 40
        status_c = cols.get("status")
        for r, d in _rows(ws):
            p = reg.get(norm(d["name_family"]))
            cell = ws.cell(r, c)
            cell.value = (clean(p.note) or None) if p is not None else None
            _copy_style(ws.cell(r, c - 1 if c > 1 else 1), cell)
            st = clean(ws.cell(r, status_c).value) if status_c else ""
            want = RED_FILL if st == RED else REP_FILL if st else None
            for k in range(1, ws.max_column + 1):
                x = ws.cell(r, k)
                cur = (x.fill.fgColor.rgb or "")[-6:] if x.fill is not None and x.fill.fill_type else ""
                if want and cur != want:
                    x.fill = PatternFill("solid", fgColor=want)
                elif not want and cur in (RED_FILL, REP_FILL):  # برجستگیِ کهنه‌ی کسی که دیگر قرمز/نمایندگی نیست
                    x.fill = PatternFill(fill_type=None)
        _fix_table(ws, hr)


def _sheet_records(wb, name):
    if name not in wb.sheetnames:
        return []
    return [d for _, d in _rows(wb[name])]


def _restore_sheet(wb, name, records):
    """شیت «اقساط جدید اضافه شده» که اجرای دوباره‌ی موتور خالی‌اش می‌کند، از ردیف‌های قبلی پر می‌شود."""
    if name not in wb.sheetnames or not records:
        return
    ws = wb[name]
    hr, cols = _header(ws)
    tmpl_ws = wb[MAIN]
    thr, tcols = _header(tmpl_ws)
    first = ws.max_row + 1 if ws.max_row > hr else hr + 1
    for i, d in enumerate(records):
        r = first + i
        for h, c in cols.items():
            cell = ws.cell(r, c)
            cell.value = d.get(h)
            src = tmpl_ws.cell(thr + 1, tcols.get(h, tcols.get("name_family", 1)))
            _copy_style(src, cell)


MISMATCH = "مغایرت بررسی دستی"


def _filter_phone_mismatches(wb, reg) -> int:
    """موتور تلفنِ اکسل ما را با لیست مدیر مقایسه می‌کند؛ تلفنی که در سامانه عمداً اصلاح شده هر بار «مغایرت» می‌شد.
    فقط همان مورد برداشته می‌شود (اگر مغایرت دیگری هم هست، ردیف می‌ماند و فقط «telephone» از فهرستش حذف می‌شود)."""
    if MISMATCH not in wb.sheetnames:
        return 0
    ws = wb[MISMATCH]
    hr, cols = _header(ws)
    if hr is None or not {"different_fields", "ebi_name_family"} <= set(cols):
        return 0
    drop = []
    for r in range(hr + 1, ws.max_row + 1):
        fields = clean(ws.cell(r, cols["different_fields"]).value)
        if "telephone" not in fields:
            continue
        p = reg.get(norm(ws.cell(r, cols["ebi_name_family"]).value))
        if p is None or not clean(p.phone):
            continue
        ebi_ph = ws.cell(r, cols["ebi_telephone"]).value if "ebi_telephone" in cols else p.phone
        if norm_phone(ebi_ph) != norm_phone(p.phone):
            continue
        rest = [f.strip() for f in fields.split("،") if f.strip() and f.strip() != "telephone"]
        if rest:
            ws.cell(r, cols["different_fields"]).value = "، ".join(rest)
        else:
            drop.append(r)
    for r in reversed(drop):
        ws.delete_rows(r)
    if drop:
        _fix_table(ws, hr)
    return len(drop)


def _mismatch_count(wb) -> int | None:
    if MISMATCH not in wb.sheetnames:
        return None
    hr, cols = _header(wb[MISMATCH])
    if hr is None:
        return None
    ws = wb[MISMATCH]
    return sum(1 for r in range(hr + 1, ws.max_row + 1) if ws.cell(r, 1).value is not None)


def no_coach(wb) -> list[dict]:
    if MAIN not in wb.sheetnames:
        return []
    by = {}
    for _, d in _rows(wb[MAIN]):
        if not clean(d.get("status")) and not clean(d.get("coach")):
            k = norm(d["name_family"])
            x = by.setdefault(k, {"key": k, "name": clean(d["name_family"]), "count": 0, "amount": 0})
            x["count"] += 1
            x["amount"] += _amount(d.get("price_of_mounth"))
    return sorted(by.values(), key=lambda x: x["name"])


def _engine_again(path: str) -> tuple[str, str]:
    from .engines.wosool_engine import run_engine
    tmpdir = tempfile.mkdtemp(prefix="wosool_")
    src = Path(tmpdir) / Path(path).name
    shutil.copy2(path, src)
    with ENGINE_LOCK:
        res = run_engine(str(src))
    return res["output_file"], tmpdir


def finalize(db, out_path: str) -> dict:
    """حافظه و تغییرهای سامانه را روی یک خروجی می‌نویسد (همان فایل جایگزین می‌شود)."""
    with ENGINE_LOCK:
        reg = registry(db)
        wb = load_workbook(out_path)
        changed = _apply_registry(wb, reg)
        tmpdir = None
        if changed:
            new_records = _sheet_records(wb, NEW_SHEET)
            fd, mid = tempfile.mkstemp(suffix=".xlsx")
            os.close(fd)
            wb.save(mid)
            wb.close()
            again, tmpdir = _engine_again(mid)
            os.remove(mid)
            wb = load_workbook(again)
            _restore_sheet(wb, NEW_SHEET, new_records)
        _write_notes_and_fills(wb, reg)
        phone_fixed = _filter_phone_mismatches(wb, reg)
        mismatches = _mismatch_count(wb)
        missing = no_coach(wb)
        fd, tmp = tempfile.mkstemp(suffix=".xlsx", dir=str(Path(out_path).parent))
        os.close(fd)
        wb.save(tmp)
        wb.close()
        if tmpdir:
            shutil.rmtree(tmpdir, ignore_errors=True)
        for attempt in range(4):  # قفل کوتاهِ ویندوز (آنتی‌ویروس/پیش‌نمایش)؛ اکسلِ باز همچنان خطا
            try:
                os.replace(tmp, out_path)
                break
            except PermissionError:
                if attempt == 3:
                    os.remove(tmp)
                    raise
                time.sleep(1.5)
        _CACHE.clear()
        return {"changed_rows": changed, "no_coach": missing, "phone_mismatch_removed": phone_fixed, "mismatch_count": mismatches}


# ---------------------------------------------------------------- خواندن برای جست‌وجو (با کش)

_CACHE: dict = {}


def _amount(v) -> int:
    try:
        return int(float(str(v).replace(",", "")))
    except (TypeError, ValueError):
        return 0


def _date(v) -> str:
    """سررسید ← «۱۴۰۵/۰۷/۰۵» (D-177: همان خواننده‌ی گزارش سررسید D-114 — متن شمسی، عدد ۸ رقمی، تاریخ/سریال اکسل)."""
    from .routers.wosool import _jdate
    try:
        t = _jdate(v)
    except Exception:  # noqa: BLE001
        t = None
    if t:
        return f"{t[0]:04d}/{t[1]:02d}/{t[2]:02d}"
    return clean(v)


def load_index(path: str) -> dict:
    key = (path, os.path.getmtime(path))
    if key in _CACHE:
        return _CACHE[key]
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        def rows_of(name):
            if name not in wb.sheetnames:
                return []
            ws = wb[name]
            data = list(ws.iter_rows(values_only=True))
            hi = next((i for i, row in enumerate(data[:5]) if row and any(clean(v).lower() == "term" for v in row)), None)
            if hi is None:
                return []
            hdr = [clean(v).lower() for v in data[hi]]
            return [dict(zip(hdr, row)) for row in data[hi + 1:] if row and any(v is not None for v in row)]
        unpaid = [{"term": d.get("term"), "date": _date(d.get("date")), "amount": _amount(d.get("price_of_mounth")),
                   "level": clean(d.get("state")), "phone": norm_phone(d.get("telephone")), "status": clean(d.get("status")),
                   "coach": clean(d.get("coach")), "name": clean(d.get("name_family")), "key": norm(d.get("name_family"))}
                  for d in rows_of(MAIN) if clean(d.get("name_family"))]
        paid = [{"term": d.get("term"), "date": _date(d.get("date")), "amount": _amount(d.get("price_of_mounth")),
                 "registered": clean(d.get("تاریخ ثبت")), "name": clean(d.get("name_family")), "key": norm(d.get("name_family"))}
                for d in rows_of(PAID_SHEET) if clean(d.get("name_family"))]
    finally:
        wb.close()
    _CACHE.clear()
    _CACHE[key] = {"unpaid": unpaid, "paid": paid}
    return _CACHE[key]


# ---------------------------------------------------------------- به‌روزرسانی آخرین اکسل بعد از تغییر در سامانه (با تأخیر)

SYNC = {"state": "idle", "error": None, "at": None}
_timer: threading.Timer | None = None
_timer_lock = threading.Lock()


def latest_run(db):
    return (db.query(models.WosoolRun).filter(models.WosoolRun.status == "OK", models.WosoolRun.output_path.isnot(None))
            .order_by(models.WosoolRun.id.desc()).first())


def schedule_refresh(session_factory, delay: float = 3.0) -> None:
    """چند تغییر پشت سر هم ← یک بار نوشتن در اکسل (هر بار حدود ۱۰ ثانیه)."""
    global _timer
    with _timer_lock:
        if _timer is not None:
            _timer.cancel()
        SYNC["state"] = "waiting"
        _timer = threading.Timer(delay, _refresh, args=(session_factory,))
        _timer.daemon = True
        _timer.start()


def _refresh(session_factory):
    from . import services
    SYNC["state"] = "running"
    try:
        with session_factory() as db:
            run = latest_run(db)
            if run is None or not Path(run.output_path).is_file():
                SYNC.update(state="idle", error="هنوز پردازشی با خروجی نیست؛ تغییرها در پردازش بعدی اعمال می‌شوند")
                return
            res = finalize(db, run.output_path)
            run.stats = {**(run.stats or {}), "no_coach": len(res["no_coach"])}
            if res["mismatch_count"] is not None:
                run.stats["mismatch_count"] = res["mismatch_count"]
            db.commit()
        SYNC.update(state="idle", error=None, at=services.now_tehran().strftime("%H:%M"))
    except PermissionError:
        SYNC.update(state="error", error="آخرین اکسل وصول روی یکی از کامپیوترها باز است؛ ببندید و «دوباره» بزنید. "
                                         "تغییرها ثبت شده‌اند و در پردازش بعدی هم اعمال می‌شوند.")
    except Exception as e:  # noqa: BLE001
        SYNC.update(state="error", error=f"{type(e).__name__}: {e}")

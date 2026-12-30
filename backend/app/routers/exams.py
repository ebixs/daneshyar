"""
D-206: «سیستم امتحانات» — از سال ۱۴۰۵؛ هر سال دو ترم (مهر، بهمن). هر ترم فقط دانشجویان منتخب (از صفحه‌ی پرونده اضافه می‌شوند).
- دو حالت با یک کلید: آنلاین / حضوری. داده‌ی هر حالت جداست؛ با عوض کردن حالت چیزی پاک نمی‌شود.
- آنلاین: مسئول امتحان (فقط مدیر/دسترسی کل تعیین می‌کند)، مبلغ پرداختی (تومان) + تأیید/رد (مدیر، دسترسی کل، مالی)،
  دو فایل (برگه‌ی ورود به جلسه، برگه‌ی ریلاین)، نام کاربری/رمز ریلاین و هم‌آوا، دانشگاه فعلی، و امتحان‌ها به ترتیب تاریخ و ساعت.
  هر امتحان: مسئول/مدیر/دسترسی کل سبزش می‌کنند؛ اگر تاریخش گذشت و سبز نشد قرمز است و فقط دسترسی کل سبزش می‌کند.
- حضوری: همان ستون‌ها بدون ریز امتحان‌ها؛ فقط ✅ (انجام شد) / ❌ (انجام نشد). مسئول خودکار کارشناس ستادیِ پرونده است.
- نام کاربری و رمز را فقط مسئول، مدیر و دسترسی کل می‌بینند و می‌نویسند.
- D-207: روز هفته کنار هر امتحان؛ خروجی اکسل برای همه (یک‌جا، با شیت جدای هر مسئول) یا فقط یک مسئول.
"""
import io
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Literal, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.pagebreak import Break
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import auth, models, services
from ..database import get_db
from .files import _save, _send

router = APIRouter(prefix="/exams", tags=["exams"])
TERMS = ("مهر", "بهمن")
MODES = ("online", "inperson")
MODE_FA = {"online": "آنلاین", "inperson": "حضوری"}
FILE_KINDS = {"entry_card": ("entry_card_path", "برگه ورود به جلسه"), "schedule": ("schedule_path", "برگه ریلاین (چارت امتحانات)")}
ADMIN = ("مدیر", "دسترسی_کل")
FIRST_YEAR = 1405
LAST_YEAR = 1410  # D-208: انتخاب سال در همه‌ی سامانه تا ۱۴۱۰


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def is_admin(u) -> bool:
    return u.role in ADMIN


def sees_all(u) -> bool:
    return is_admin(u) or u.role == "مالی" or auth.is_readonly(u) or auth.can(u, "view_all")


def can_pay_decide(u) -> bool:
    return is_admin(u) or u.role == "مالی" or auth.can(u, "finance")


def is_resp(u, e: models.ExamEntry) -> bool:
    return e.responsible_id == u.id


def can_work(u, e) -> bool:
    """مسئول، مدیر، دسترسی کل: فایل، مبلغ، رمزها، امتحان‌ها."""
    return not auth.is_readonly(u) and (is_admin(u) or is_resp(u, e))


def _visible(u, e, case) -> bool:
    return sees_all(u) or is_resp(u, e) or u.id in (case.advisor_id, case.staff_officer_id)


def _staff_officer(db, case) -> Optional[int]:
    if case.staff_officer_id:
        return case.staff_officer_id
    ids = services.university_staff_ids(db, case)
    return ids[0] if ids else None


def _today() -> str:
    return services.today_jalali_str()


def _norm_date(v: str) -> str:
    nums = re.findall(r"\d+", str(v or "").translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")))
    if len(nums) < 3 or len(nums[0]) != 4:
        raise HTTPException(422, "تاریخ امتحان باید به شکل ۱۴۰۵/۱۰/۲۵ باشد")
    y, m, d = int(nums[0]), int(nums[1]), int(nums[2])
    if not (1 <= m <= 12 and 1 <= d <= 31):
        raise HTTPException(422, "تاریخ امتحان درست نیست")
    return f"{y:04d}/{m:02d}/{d:02d}"


def _norm_time(v) -> Optional[str]:
    nums = re.findall(r"\d+", str(v or "").translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")))
    if not nums:
        return None
    h, mi = int(nums[0]), int(nums[1]) if len(nums) > 1 else 0
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        raise HTTPException(422, "ساعت امتحان درست نیست")
    return f"{h:02d}:{mi:02d}"


WEEKDAYS = ("دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه", "شنبه", "یکشنبه")


def weekday_fa(jdate: str) -> str:
    try:
        return WEEKDAYS[date(*services.jalali_to_gregorian(*map(int, jdate.split("/")))).weekday()]
    except (ValueError, TypeError):
        return ""


def item_state(it: models.ExamItem, today: str) -> str:
    if it.done:
        return "done"
    return "overdue" if it.date < today else "pending"


def _term(db, year: int, term: str, create=True) -> models.ExamTerm:
    if term not in TERMS:
        raise HTTPException(422, "ترم یکی از «مهر» یا «بهمن» است")
    if year < FIRST_YEAR or year > 1500:
        raise HTTPException(422, f"سیستم امتحانات از سال {FIRST_YEAR} شروع می‌شود")
    t = db.query(models.ExamTerm).filter_by(year=year, term=term).first()
    if t is None and create:
        t = models.ExamTerm(year=year, term=term, mode="online")
        db.add(t)
        db.flush()
    return t


def _entry(db, entry_id: int, u) -> tuple[models.ExamEntry, models.Case]:
    e = db.get(models.ExamEntry, entry_id)
    case = db.get(models.Case, e.case_id) if e else None
    if not e or not case or not _visible(u, e, case):
        raise HTTPException(404, "ردیف امتحان پیدا نشد")
    return e, case


def _out(db, e: models.ExamEntry, case: models.Case, u, names: dict, today: str) -> dict:
    see_secret = can_work(u, e)
    p = case.person
    items = sorted(e.items, key=lambda i: (i.date, i.time or "99:99", i.id))
    return {
        "id": e.id, "mode": e.mode, "case_id": case.id, "full_name": f"{p.first_name} {p.last_name}",
        "code": case.institute_code or case.agency_code, "national_id": p.national_id, "level": case.level,
        "university": services.case_primary_university(db, case), "major": services.case_major(db, case),
        "responsible_id": e.responsible_id, "responsible": names.get(e.responsible_id),
        "paid_amount": e.paid_amount, "payment_status": e.payment_status, "payment_by": e.payment_by,
        "entry_card": bool(e.entry_card_path), "schedule": bool(e.schedule_path),
        "relyn_user": e.relyn_user if see_secret else None, "relyn_pass": e.relyn_pass if see_secret else None,
        "hamava_user": e.hamava_user if see_secret else None, "hamava_pass": e.hamava_pass if see_secret else None,
        "has_relyn": bool(e.relyn_user or e.relyn_pass), "has_hamava": bool(e.hamava_user or e.hamava_pass),
        "done": e.done, "done_by": e.done_by, "note": e.note,
        "items": [{"id": i.id, "title": i.title, "date": i.date, "weekday": weekday_fa(i.date), "time": i.time, "state": item_state(i, today),
                   "done_by": i.done_by} for i in items],
        "can": {"work": can_work(u, e), "secret": see_secret, "assign": is_admin(u) and not auth.is_readonly(u),
                "pay_decide": can_pay_decide(u) and not auth.is_readonly(u), "green_overdue": u.role == "دسترسی_کل",
                "remove": is_admin(u) and not auth.is_readonly(u)},
    }


# ---------------------------------------------------------------- ترم‌ها و لیست

@router.get("/terms")
def list_terms(u: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    y = int(_today()[:4])
    years = list(range(FIRST_YEAR, max(y, LAST_YEAR) + 1))
    known = {(t.year, t.term): t for t in db.query(models.ExamTerm)}
    years = sorted(set(years) | {yy for yy, _ in known})
    return {"years": years, "terms": TERMS, "today": _today(),
            "modes": {f"{yy}-{tt}": known[(yy, tt)].mode for (yy, tt) in known}}


def _rows(db, year: int, term: str, u) -> tuple[str, list[dict]]:
    """حالت فعلی ترم و ردیف‌هایی که این کاربر اجازه‌ی دیدنشان را دارد."""
    t = _term(db, year, term, create=False)
    mode = t.mode if t else "online"
    out = []
    if t:
        names = {x.id: x.full_name for x in db.query(models.User)}
        today = _today()
        for e in db.query(models.ExamEntry).filter_by(term_id=t.id, mode=mode).order_by(models.ExamEntry.id):
            case = db.get(models.Case, e.case_id)
            if case and _visible(u, e, case):
                out.append(_out(db, e, case, u, names, today))
    out.sort(key=lambda r: r["full_name"])
    return mode, out


@router.get("")
def list_entries(year: int, term: str, u: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    mode, out = _rows(db, year, term, u)
    return {"year": year, "term": term, "mode": mode, "today": _today(),
            "tomorrow": services.to_jalali_str(services.now_tehran() + timedelta(days=1)), "items": out,
            "can_toggle": is_admin(u) and not auth.is_readonly(u)}


# ---------------------------------------------------------------- D-207: خروجی اکسل

PAY_FA = {"APPROVED": "تأیید شد", "REJECTED": "رد شد", None: "منتظر تأیید"}
STATE_FA = {"done": "انجام شد", "overdue": "تاریخ گذشته، انجام نشده", "pending": "در انتظار"}
STATE_FILL = {"done": ("E7F5EE", "1E7F4F"), "overdue": ("FDECEC", "8F0F0F")}
NO_RESP = "بدون مسئول"


def _paint(cell, state: str) -> None:
    if state in STATE_FILL:
        bg, fg = STATE_FILL[state]
        cell.fill = PatternFill("solid", fgColor=bg)
        cell.font = Font(name=cell.font.name, size=cell.font.size, bold=True, color=fg)


def _fill_sheet(ws, header: list, rows: list) -> None:
    from .reports import style_sheet
    ws.append(header)
    for r in rows:
        ws.append(["" if v is None else v for v in r])
    for row in ws.iter_rows(min_row=2):
        for c in row:
            if c.data_type == "f":  # متنِ شروع‌شده با «=» فرمول نشود
                c.data_type = "s"
    style_sheet(ws, header)


def _students_sheet(ws, rows: list[dict], online: bool, secrets: bool) -> None:
    n = max([len(r["items"]) for r in rows] or [0]) if online else 0
    header = ["ردیف", "نام دانشجو", "کد", "کد ملی", "دانشگاه فعلی", "مسئول امتحان", "مبلغ پرداختی (تومان)", "وضعیت پرداخت",
              "برگه ورود به جلسه", "برگه ریلاین"]
    if secrets:
        header += ["نام کاربری ریلاین", "رمز ریلاین", "نام کاربری هم‌آوا", "رمز هم‌آوا"]
    first = len(header) + 1
    header += [f"امتحان {i + 1}" for i in range(n)] if online else ["نتیجه"]
    body = []
    for i, r in enumerate(rows, 1):
        v = [i, r["full_name"], r["code"], r["national_id"], r["university"], r["responsible"] or NO_RESP, r["paid_amount"],
             PAY_FA[r["payment_status"]] if r["paid_amount"] else "", "دارد" if r["entry_card"] else "ندارد", "دارد" if r["schedule"] else "ندارد"]
        if secrets:
            v += [r["relyn_user"], r["relyn_pass"], r["hamava_user"], r["hamava_pass"]]
        if online:
            v += [f"{x['title']}\n{x['weekday']} {x['date']}" + (f"\nساعت {x['time']}" if x["time"] else "") for x in r["items"]]
            v += [None] * (n - len(r["items"]))
        else:
            v.append({True: "انجام شد", False: "انجام نشد", None: ""}[r["done"]])
        body.append(v)
    _fill_sheet(ws, header, body)
    from openpyxl.utils import get_column_letter
    for i in range(n):
        ws.column_dimensions[get_column_letter(first + i)].width = 30
    for k, r in enumerate(rows, 2):
        if online:
            for j, x in enumerate(r["items"]):
                _paint(ws.cell(k, first + j), x["state"])
            if r["items"]:
                ws.row_dimensions[k].height = 66
        elif r["done"] is not None:
            _paint(ws.cell(k, first), "done" if r["done"] else "overdue")


def _plan_sheet(ws, rows: list[dict]) -> None:
    """هر امتحان یک ردیف، به ترتیب تاریخ و ساعت (برای پیگیری روزانه)."""
    plan = sorted(((x, r) for r in rows for x in r["items"]), key=lambda p: (p[0]["date"], p[0]["time"] or "99:99", p[1]["full_name"]))
    _fill_sheet(ws, ["ردیف", "تاریخ", "روز", "ساعت", "نام درس", "نام دانشجو", "دانشگاه فعلی", "مسئول امتحان", "وضعیت"],
                [[i, x["date"], x["weekday"], x["time"], x["title"], r["full_name"], r["university"], r["responsible"] or NO_RESP, STATE_FA[x["state"]]]
                 for i, (x, r) in enumerate(plan, 1)])
    for i, (x, _) in enumerate(plan, 2):
        _paint(ws.cell(i, 9), x["state"])


CAL_HEAD = ["ردیف", "نام دانشجو", "دانشگاه", "رشته", "نام کاربری ریلاین", "رمز ریلاین", "نام درس", "روز", "تاریخ", "ساعت", "وضعیت"]
CAL_WIDTH = [6, 21, 22, 22, 18, 16, 26, 11, 13, 9, 14]
CAL_STATE = {**STATE_FA, "overdue": "انجام نشده", "pending": ""}


def _calendar_sheet(ws, rows: list[dict], who: str, term: str) -> None:
    """D-209: برگه‌ی چاپی یک مسئول: دانشجوها با رمز ریلاین و امتحان‌هایشان، سپس همان امتحان‌ها به ترتیب تاریخ."""
    from .reports import FONT_NAME, HEAD_FILL, TITLE_FILL, TOTAL_FILL
    line = Side(style="thin", color="8A8A8A")
    border = Border(left=line, right=line, top=line, bottom=line)
    last = len(CAL_HEAD)

    def put(r, values, bold=False, color="000000", fill=None, size=12, height=24, span=1):
        for i, v in enumerate(values, 1):
            c = ws.cell(r, i)
            c.value = None if v in (None, "") else v
            if c.data_type == "f":  # متنِ شروع‌شده با «=» فرمول نشود
                c.data_type = "s"
            c.font = Font(name=FONT_NAME, size=size, bold=bold or i == 2, color=color)
            # جهت متن: نوارها راست‌به‌چپ؛ نام کاربری و رمز چپ‌به‌راست تا علامت‌های رمز جابه‌جا دیده نشوند
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True,
                                    readingOrder=2 if len(values) == 1 else 1 if i in (5, 6) else 0)
            c.border = border
            if fill:
                c.fill = fill
        # ارتفاع خودکار اکسل برای خانه‌ی ادغام‌شده کار نمی‌کند؛ از روی طول متن حساب می‌شود
        need = [-(-len(str(v)) // max(int(w * 0.95), 1)) / (span if i < 6 else 1) for i, (v, w) in enumerate(zip(values, CAL_WIDTH)) if v not in (None, "")]
        lines = max(need or [1])
        ws.row_dimensions[r].height = max(height, 20 * lines + 4) if len(values) == last else height

    def band(r, text, fill, color, size):
        put(r, [text], True, color, fill, size, 30)
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=last)

    def secret(r):
        hidden = "ثبت شده" if r["has_relyn"] and not r["can"]["secret"] else None
        return [r["relyn_user"] or hidden, r["relyn_pass"] or hidden]

    def exam(x):
        return [x["title"], x["weekday"], x["date"], x["time"], CAL_STATE[x["state"]]]

    n_items = sum(len(r["items"]) for r in rows)
    band(1, f"تقویم امتحانات آنلاین ترم {term} - مسئول: {who}", TITLE_FILL, "FFFFFF", 15)
    band(2, f"{len(rows)} دانشجو، {n_items} امتحان - تاریخ تهیه: {_today()}", TOTAL_FILL, "000000", 12)
    put(3, CAL_HEAD, True, "FFFFFF", HEAD_FILL, height=28)
    at = 4
    for i, r in enumerate(rows, 1):
        head, items = [i, r["full_name"], r["university"], r["major"], *secret(r)], r["items"]
        start = at
        for x in items or [None]:
            put(at, head + (exam(x) if x else ["امتحانی ثبت نشده", None, None, None, None]), span=max(len(items), 1))
            if x:
                _paint(ws.cell(at, last), x["state"])
            at += 1
        for col in range(1, len(head) + 1) if len(items) > 1 else ():
            ws.merge_cells(start_row=start, start_column=col, end_row=at - 1, end_column=col)
    if n_items:
        ws.row_breaks.append(Break(id=at - 1))  # برنامه‌ی روزبه‌روز در صفحه‌ی جدا؛ سرستون را print_title تکرار می‌کند
        band(at, "همان امتحان‌ها به ترتیب تاریخ و ساعت", TOTAL_FILL, "000000", 13)
        at += 1
        plan = sorted(((x, r) for r in rows for x in r["items"]), key=lambda p: (p[0]["date"], p[0]["time"] or "99:99", p[1]["full_name"]))
        for i, (x, r) in enumerate(plan, 1):
            put(at, [i, r["full_name"], r["university"], r["major"], *secret(r), *exam(x)])
            _paint(ws.cell(at, last), x["state"])
            at += 1
    from openpyxl.utils import get_column_letter
    for i, w in enumerate(CAL_WIDTH, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.sheet_view.rightToLeft = True
    ws.freeze_panes = "A4"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.print_title_rows = "1:3"
    ws.print_options.horizontalCentered = True
    ws.page_margins.left = ws.page_margins.right = 0.3
    ws.page_margins.top, ws.page_margins.bottom = 0.4, 0.5
    ws.oddFooter.center.text = "صفحه &P از &N"


def _sheet_name(wb, name: str) -> str:
    base = re.sub(r"[\[\]:*?/\\']", " ", name).strip()[:27] or "شیت"
    used, out, i = {t.lower() for t in wb.sheetnames}, base, 2
    while out.lower() in used:
        out, i = f"{base} {i}", i + 1
    return out


def _pick(rows: list[dict], responsible: str) -> tuple[list[dict], str]:
    """ردیف‌های «all»، «none» (بدون مسئول) یا یک مسئول، با نامش."""
    if responsible == "all":
        who = "همه"
    elif responsible == "none":
        rows, who = [r for r in rows if not r["responsible_id"]], NO_RESP
    else:
        rows = [r for r in rows if str(r["responsible_id"]) == responsible]
        who = (rows[0]["responsible"] if rows else None) or "مسئول"
    if not rows:
        raise HTTPException(404, "برای این انتخاب دانشجویی در امتحانات این ترم نیست")
    return rows, who


def _by_responsible(rows: list[dict]) -> list[tuple[str, list[dict]]]:
    groups: dict = {}
    for r in rows:
        groups.setdefault(r["responsible_id"], []).append(r)
    return [(rs[0]["responsible"] or NO_RESP, rs)
            for _, rs in sorted(groups.items(), key=lambda g: (g[0] is None, g[1][0]["responsible"] or ""))]


def _send_book(wb, name: str) -> StreamingResponse:
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


@router.get("/export.xlsx")
def export_xlsx(year: int, term: str, responsible: str = "all", secrets: bool = False,
                u: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    """responsible: all = همه (شیت همه + برنامه + یک شیت برای هر مسئول)، none = بدون مسئول، یا شناسه‌ی مسئول.
    فقط ردیف‌هایی که خود کاربر می‌بیند؛ نام کاربری/رمز فقط با secrets و فقط برای ردیف‌هایی که اجازه‌اش را دارد."""
    mode, rows = _rows(db, year, term, u)
    online = mode == "online"
    rows, who = _pick(rows, responsible)
    wb = Workbook()
    ws = wb.active
    ws.title = _sheet_name(Workbook(), who or "مسئول")
    _students_sheet(ws, rows, online, secrets)
    if online:
        _plan_sheet(wb.create_sheet(_sheet_name(wb, "برنامه امتحان‌ها")), rows)
    if responsible == "all":
        for name, rs in _by_responsible(rows):
            _students_sheet(wb.create_sheet(_sheet_name(wb, name)), rs, online, secrets)
    services.log_action(db, user_id=u.id, entity_type="exam_terms", entity_id=_term(db, year, term).id, action="EXAM_EXPORT",
                        detail={"term": f"{term} {year}", "responsible": who, "count": len(rows), "secrets": secrets})
    db.commit()
    return _send_book(wb, f"امتحانات {term} {year} {MODE_FA[mode]} - {who} {_today().replace('/', '-')}.xlsx")


@router.get("/calendar.xlsx")
def export_calendar(year: int, term: str, responsible: str = "all",
                    u: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    """D-209: تقویم چاپی امتحان‌ها (فقط آنلاین)؛ all = یک شیت برای هر مسئول. نام کاربری و رمز ریلاین همیشه هست،
    ولی فقط برای ردیف‌هایی که کاربر اجازه‌ی دیدن رمزشان را دارد (بقیه «ثبت شده»)."""
    mode, rows = _rows(db, year, term, u)
    if mode != "online":
        raise HTTPException(409, "تقویم امتحانی فقط برای بخش آنلاین است")
    rows, who = _pick(rows, responsible)
    wb = Workbook()
    wb.remove(wb.active)
    for name, rs in _by_responsible(rows):
        _calendar_sheet(wb.create_sheet(_sheet_name(wb, name)), rs, name, f"{term} {year}")
    services.log_action(db, user_id=u.id, entity_type="exam_terms", entity_id=_term(db, year, term).id, action="EXAM_EXPORT",
                        detail={"term": f"{term} {year}", "responsible": who, "count": len(rows), "calendar": True,
                                "secrets": any(r["can"]["secret"] for r in rows)})
    db.commit()
    return _send_book(wb, f"تقویم امتحانی {term} {year} - {who} {_today().replace('/', '-')}.xlsx")


class ModeIn(BaseModel):
    year: int
    term: str
    mode: Literal["online", "inperson"]


@router.put("/mode")
def set_mode(payload: ModeIn, u: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    """کلید آنلاین/حضوری؛ فقط نمایش عوض می‌شود، داده‌ی حالت دیگر سر جایش می‌ماند."""
    if not is_admin(u):
        raise HTTPException(403, "حالت آنلاین/حضوری را فقط مدیر و دسترسی کل عوض می‌کنند")
    t = _term(db, payload.year, payload.term)
    t.mode = payload.mode
    _ensure_rows(db, t)
    services.log_action(db, user_id=u.id, entity_type="exam_terms", entity_id=t.id, action="EXAM_MODE",
                        detail={"mode": MODE_FA[payload.mode], "term": f"{t.term} {t.year}"})
    db.commit()
    return {"ok": True, "mode": t.mode}


def _ensure_rows(db, t: models.ExamTerm) -> None:
    """هر دانشجوی منتخبِ ترم در هر دو حالت ردیف دارد (حالت تازه: خالی؛ حضوری: مسئول = کارشناس ستادی)."""
    rows = db.query(models.ExamEntry).filter_by(term_id=t.id).all()
    have = {(r.case_id, r.mode) for r in rows}
    for cid in {r.case_id for r in rows}:
        for m in MODES:
            if (cid, m) not in have:
                case = db.get(models.Case, cid)
                db.add(models.ExamEntry(term_id=t.id, mode=m, case_id=cid,
                                        responsible_id=_staff_officer(db, case) if m == "inperson" else None))
    db.flush()


# ---------------------------------------------------------------- افزودن از صفحه‌ی پرونده

class AddIn(BaseModel):
    case_id: int
    year: int
    term: str


@router.get("/case/{case_id}")
def case_terms(case_id: int, u: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    """ترم‌هایی که این پرونده در آن‌هاست (برای دکمه‌ی صفحه‌ی پرونده)."""
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    auth.assert_can_view(u, case)
    rows = (db.query(models.ExamTerm).join(models.ExamEntry, models.ExamEntry.term_id == models.ExamTerm.id)
            .filter(models.ExamEntry.case_id == case_id).distinct().all())
    return [{"year": t.year, "term": t.term} for t in sorted(rows, key=lambda t: (t.year, TERMS.index(t.term)))]


@router.post("")
def add_to_term(payload: AddIn, u: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    case = db.get(models.Case, payload.case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    if not (is_admin(u) or auth.can_edit_case(u, case)):
        raise HTTPException(403, "افزودن به امتحانات برای این پرونده برای شما فعال نیست")
    if case.status in ("CANCELLED",):
        raise HTTPException(409, "پرونده‌ی کنسلی را نمی‌شود به امتحانات اضافه کرد")
    t = _term(db, payload.year, payload.term)
    if db.query(models.ExamEntry).filter_by(term_id=t.id, case_id=case.id).first():
        raise HTTPException(409, f"این دانشجو از قبل در امتحانات {t.term} {t.year} هست")
    db.add(models.ExamEntry(term_id=t.id, mode="online", case_id=case.id, created_by=u.id))
    db.add(models.ExamEntry(term_id=t.id, mode="inperson", case_id=case.id, created_by=u.id,
                            responsible_id=_staff_officer(db, case)))
    services.log_action(db, user_id=u.id, entity_type="cases", entity_id=case.id, action="EXAM_ADDED",
                        detail={"term": f"{t.term} {t.year}"})
    db.commit()
    return {"ok": True}


@router.delete("/{entry_id}")
def remove_from_term(entry_id: int, u: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    """حذف دانشجو از ترم (هر دو حالت) — فقط مدیر و دسترسی کل."""
    e, case = _entry(db, entry_id, u)
    if not is_admin(u):
        raise HTTPException(403, "حذف از لیست امتحانات فقط با مدیر و دسترسی کل است")
    t = db.get(models.ExamTerm, e.term_id)
    for r in db.query(models.ExamEntry).filter_by(term_id=e.term_id, case_id=e.case_id):
        db.delete(r)
    services.log_action(db, user_id=u.id, entity_type="cases", entity_id=case.id, action="EXAM_REMOVED",
                        detail={"term": f"{t.term} {t.year}"})
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- ویرایش ردیف

class EntryPatch(BaseModel):
    responsible_id: Optional[int] = None
    paid_amount: Optional[int] = Field(None, ge=0)
    relyn_user: Optional[str] = Field(None, max_length=200)
    relyn_pass: Optional[str] = Field(None, max_length=200)
    hamava_user: Optional[str] = Field(None, max_length=200)
    hamava_pass: Optional[str] = Field(None, max_length=200)
    note: Optional[str] = Field(None, max_length=2000)


@router.patch("/{entry_id}")
def patch_entry(entry_id: int, payload: EntryPatch, u: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    e, case = _entry(db, entry_id, u)
    data = payload.model_dump(exclude_unset=True)
    changed = []
    if "responsible_id" in data:
        if not is_admin(u):
            raise HTTPException(403, "مسئول امتحان را فقط مدیر و دسترسی کل تعیین می‌کنند")
        rid = data.pop("responsible_id")
        if rid is not None:
            ru = db.get(models.User, rid)
            if not ru or not ru.active:
                raise HTTPException(422, "کاربر انتخاب‌شده پیدا نشد")
        e.responsible_id = rid
        changed.append("مسئول")
    if data and not can_work(u, e):
        raise HTTPException(403, "این ردیف را فقط مسئول امتحانِ دانشجو، مدیر و دسترسی کل تغییر می‌دهند")
    if "paid_amount" in data and data["paid_amount"] != e.paid_amount:
        e.paid_amount = data.pop("paid_amount")
        e.payment_status, e.payment_by, e.payment_at = None, None, None  # مبلغ تازه دوباره تأیید می‌خواهد
        changed.append("مبلغ")
    data.pop("paid_amount", None)
    for k, v in data.items():
        setattr(e, k, (v or "").strip() or None)
        changed.append(k)
    if changed:
        services.log_action(db, user_id=u.id, entity_type="cases", entity_id=case.id, action="EXAM_UPDATED",
                            detail={"entry": e.id, "fields": [c for c in changed if "pass" not in c] + (["رمز"] if any("pass" in c for c in changed) else [])})
    db.commit()
    return _out(db, e, case, u, {x.id: x.full_name for x in db.query(models.User)}, _today())


class PayIn(BaseModel):
    status: Optional[Literal["APPROVED", "REJECTED"]] = None


@router.put("/{entry_id}/payment")
def decide_payment(entry_id: int, payload: PayIn, u: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    e, case = _entry(db, entry_id, u)
    if not can_pay_decide(u):
        raise HTTPException(403, "تأیید/رد پرداخت فقط با مدیر، دسترسی کل و مالی است")
    if payload.status and not e.paid_amount:
        raise HTTPException(409, "هنوز مبلغی ثبت نشده")
    e.payment_status = payload.status
    e.payment_by = u.full_name if payload.status else None
    e.payment_at = _now() if payload.status else None
    services.log_action(db, user_id=u.id, entity_type="cases", entity_id=case.id, action="EXAM_PAYMENT",
                        detail={"entry": e.id, "status": payload.status, "amount_toman": e.paid_amount})
    db.commit()
    return {"ok": True}


class DoneIn(BaseModel):
    done: Optional[bool] = None


@router.put("/{entry_id}/done")
def set_done(entry_id: int, payload: DoneIn, u: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    """حضوری: ✅ کلاً انجام شد / ❌ انجام نشد / خالی."""
    e, case = _entry(db, entry_id, u)
    if not can_work(u, e):
        raise HTTPException(403, "فقط مسئول امتحانِ دانشجو، مدیر و دسترسی کل")
    e.done, e.done_by, e.done_at = payload.done, (u.full_name if payload.done is not None else None), _now()
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- فایل‌ها

def _exam_dir(db, case, e) -> Path:
    from .files import _folder
    t = db.get(models.ExamTerm, e.term_id)
    return _folder(case, db) / "امتحانات" / f"{t.year} {t.term} {MODE_FA[e.mode]}"


@router.post("/{entry_id}/files/{kind}")
async def upload_file(entry_id: int, kind: str, file: UploadFile = File(...), u: models.User = Depends(auth.require_user),
                      db: Session = Depends(get_db)):
    e, case = _entry(db, entry_id, u)
    if kind not in FILE_KINDS:
        raise HTTPException(404, "نوع فایل نامعتبر")
    if not can_work(u, e):
        raise HTTPException(403, "فقط مسئول امتحانِ دانشجو، مدیر و دسترسی کل")
    col, label = FILE_KINDS[kind]
    saved = await _save(file, _exam_dir(db, case, e) / label)
    setattr(e, col, str(saved))
    services.log_action(db, user_id=u.id, entity_type="cases", entity_id=case.id, action="DOCUMENT_UPLOADED",
                        detail={"file": saved.name, "exam": label})
    db.commit()
    return {"ok": True}


@router.get("/{entry_id}/files/{kind}")
def get_file(entry_id: int, kind: str, as_pdf: bool = False, u: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    e, case = _entry(db, entry_id, u)
    if kind not in FILE_KINDS:
        raise HTTPException(404, "نوع فایل نامعتبر")
    p = getattr(e, FILE_KINDS[kind][0])
    if not p or not Path(p).is_file():
        raise HTTPException(404, "فایل بارگذاری نشده")
    return _send(Path(p), as_pdf)


# ---------------------------------------------------------------- امتحان‌ها (آنلاین)

class ItemIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    date: str
    time: Optional[str] = None


@router.post("/{entry_id}/items")
def add_item(entry_id: int, payload: ItemIn, u: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    e, case = _entry(db, entry_id, u)
    if not can_work(u, e):
        raise HTTPException(403, "فقط مسئول امتحانِ دانشجو، مدیر و دسترسی کل")
    if e.mode != "online":
        raise HTTPException(409, "در حالت حضوری ریز امتحان‌ها ثبت نمی‌شود")
    db.add(models.ExamItem(entry_id=e.id, title=payload.title.strip(), date=_norm_date(payload.date), time=_norm_time(payload.time)))
    db.commit()
    return {"ok": True}


@router.put("/items/{item_id}")
def edit_item(item_id: int, payload: ItemIn, u: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    it = db.get(models.ExamItem, item_id)
    if not it:
        raise HTTPException(404, "امتحان پیدا نشد")
    e, _ = _entry(db, it.entry_id, u)
    if not can_work(u, e):
        raise HTTPException(403, "فقط مسئول امتحانِ دانشجو، مدیر و دسترسی کل")
    it.title, it.date, it.time = payload.title.strip(), _norm_date(payload.date), _norm_time(payload.time)
    db.commit()
    return {"ok": True}


@router.delete("/items/{item_id}")
def delete_item(item_id: int, u: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    it = db.get(models.ExamItem, item_id)
    if not it:
        raise HTTPException(404, "امتحان پیدا نشد")
    e, _ = _entry(db, it.entry_id, u)
    if not can_work(u, e):
        raise HTTPException(403, "فقط مسئول امتحانِ دانشجو، مدیر و دسترسی کل")
    db.delete(it)
    db.commit()
    return {"ok": True}


@router.put("/items/{item_id}/done")
def toggle_item(item_id: int, payload: DoneIn, u: models.User = Depends(auth.require_user), db: Session = Depends(get_db)):
    """سبز کردن (done=true) یا برگرداندن (null). امتحانِ تاریخ‌گذشته‌ی سبزنشده (قرمز) را فقط دسترسی کل سبز می‌کند."""
    it = db.get(models.ExamItem, item_id)
    if not it:
        raise HTTPException(404, "امتحان پیدا نشد")
    e, case = _entry(db, it.entry_id, u)
    if not can_work(u, e):
        raise HTTPException(403, "سبز کردن امتحان فقط با مسئول امتحانِ دانشجو، مدیر و دسترسی کل است")
    if it.date < _today() and u.role != "دسترسی_کل":
        raise HTTPException(403, "تاریخ این امتحان گذشته؛ تغییرش فقط با دسترسی کل است")
    it.done = True if payload.done else None
    it.done_by = u.full_name if it.done else None
    it.done_at = _now() if it.done else None
    services.log_action(db, user_id=u.id, entity_type="cases", entity_id=case.id, action="EXAM_ITEM_DONE",
                        detail={"exam": it.title, "date": it.date, "done": bool(it.done)})
    db.commit()
    return {"ok": True}

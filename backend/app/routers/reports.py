"""
گزارش‌ها و خروجی اکسل (D-51)، و ورود اکسل‌های فعلی موسسه (D-02).
همه‌ی خروجی‌ها راست‌به‌چپ، با سرستون فارسی و ستون‌های قابل فیلتر.
"""
import io
import shutil
import tempfile
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy.orm import Session, selectinload

from .. import auth, importer, models, services
from ..database import get_db
from ..engines import code_engine
from .cases import load_all_cases, to_list_item

router = APIRouter(prefix="/reports", tags=["reports"])

STATUS = {"SANJESH": "در سنجش", "ACTIVE": "فعال (خدمات)", "GRADUATED": "فارغ‌التحصیل", "CANCELLED": "کنسلی / انصراف", "DORMANT": "راکد"}
APPROVAL = {"PENDING": "در انتظار", "APPROVED": "تأیید", "REJECTED": "رد"}
DOC = {"MISSING": "ناقص", "UPLOADED": "بارگذاری‌شده", "VERIFIED": "تأییدشده", "REJECTED": "ردشده"}
HEAD_FILL = PatternFill("solid", fgColor="00679C")


# D-115: شکل همه‌ی خروجی‌های اکسل (طبق نمونه‌ی اصلاح‌شده‌ی موسسه): راست‌به‌چپ، همه‌ی خانه‌ها وسط‌چین،
# قلم B Nazanin، تلفن با قالب Special (Phone Number)، مبلغ با جداکننده‌ی هزارگان و بدون اعشار، عرض و ارتفاع مناسب.
FONT_NAME = "B Nazanin"
PHONE_FMT = r"[<=9999999]###\-####;\(###\)\ ###\-####"
MONEY_FMT = '_ * #,##0_-_ ;_ * #,##0\\-_ ;_ * "-"??_-_ ;_ @_ '
_PHONE_HEADS = ("تلفن", "شماره تماس", "موبایل", "همراه")
_MONEY_HEADS = ("مبلغ", "ریال", "تومان", "قسط", "پیش‌پرداخت", "مانده", "بدهی")


def _phone_value(v):
    """شماره تلفن ← عدد (بدون صفر اول) تا قالب Phone Number اکسل رویش بنشیند؛ اگر شماره نبود همان متن."""
    if v in (None, ""):
        return v
    d = "".join(ch for ch in str(v).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")) if ch.isdigit())
    if isinstance(v, float):
        d = str(int(v))
    return int(d) if 7 <= len(d.lstrip("0")) <= 11 else v


def _money_value(v):
    if v in (None, ""):
        return v
    if isinstance(v, (int, float)):
        return int(round(v))
    t = str(v).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٬٫", "0123456789,."))
    t = t.split(".")[0] if "." in t and len(t.split(".")[-1]) <= 2 else t  # «20,000,000.00» ← بدون اعشار
    d = "".join(ch for ch in t if ch.isdigit())
    return int(d) if d else v


def style_sheet(ws, header: list, widths: Optional[list] = None, bold_rows: Optional[set] = None) -> None:
    """قالب یکسان یک شیت (سرستون در ردیف ۱، داده از ردیف ۲)."""
    ws.sheet_view.rightToLeft = True
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    phone_cols = {i for i, h in enumerate(header, 1) if any(k in str(h) for k in _PHONE_HEADS)}
    money_cols = {i for i, h in enumerate(header, 1) if any(k in str(h) for k in _MONEY_HEADS)}
    bold_rows = bold_rows or set()
    for c in ws[1]:
        c.font = Font(name=FONT_NAME, size=11, bold=True, color="FFFFFF")
        c.fill = HEAD_FILL
        c.alignment = center
    longest = [len(str(h)) for h in header]
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
        for c in row:
            col = c.column
            if col in phone_cols:
                c.value = _phone_value(c.value)
                c.number_format = PHONE_FMT
            elif col in money_cols:
                c.value = _money_value(c.value)
                if isinstance(c.value, int):
                    c.number_format = MONEY_FMT
            c.font = Font(name=FONT_NAME, size=11, bold=c.row in bold_rows)
            c.alignment = center
            if c.value not in (None, "") and col <= len(longest):
                n = len(f"{c.value:,}") + 4 if col in money_cols and isinstance(c.value, int) else len(str(c.value))
                longest[col - 1] = max(longest[col - 1], min(n, 60))
    for i in range(1, len(header) + 1):
        auto = longest[i - 1] * 1.15 + 4
        ws.column_dimensions[get_column_letter(i)].width = round(max(widths[i - 1] if widths and i <= len(widths) else 0, auto, 9), 1)
    ws.row_dimensions[1].height = 30
    for r in range(2, ws.max_row + 1):
        ws.row_dimensions[r].height = 21
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    # چاپ: افقی، همه‌ی ستون‌ها در عرض یک صفحه، سرستون در همه‌ی صفحه‌ها
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.print_title_rows = "1:1"


def _xlsx(title: str, header: list, rows: list, widths: Optional[list] = None, bold_rows: Optional[set] = None) -> StreamingResponse:
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31]
    ws.append(header)
    for r in rows:
        ws.append(["" if v is None else v for v in r])
    style_sheet(ws, header, widths, bold_rows)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    name = f"{title} {services.today_jalali_str().replace('/', '-')}.xlsx"
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


def _see_all(me) -> bool:
    return auth.can(me, "view_all") or auth.can(me, "edit_all_cases")


@router.get("/cases.xlsx", dependencies=[Depends(auth.require_user)])
def cases_xlsx(status: Optional[str] = None, level: Optional[str] = None, year: Optional[int] = None, db: Session = Depends(get_db),
               me: models.User = Depends(auth.require_user)):
    """لیست خدمات (D-57): همه‌ی پرونده‌ها با هر سه وضعیت، یا فیلترشده. D-127: بدون «دیدن همه» فقط دانشجوهای خودش."""
    items = [to_list_item(c) for c in load_all_cases(db) if _see_all(me) or auth.in_scope(me, c)]
    if status:
        items = [i for i in items if i.status == status]
    if level:
        items = [i for i in items if i.level == level]
    if year:
        items = [i for i in items if i.entry_year == year]
    rows = [[i.full_name, i.national_id, i.birth_year or "", i.institute_code or i.agency_code or "", i.student_id or "", i.agency_name or "موسسه",
             code_engine.LEVELS.get(i.level, i.level), "" if i.education_system == "ندارد" else i.education_system, i.university or "",
             i.entry_year, i.entry_term, STATUS[i.status], i.advisor_name, i.staff_officer_name,
             i.docs_missing, APPROVAL[i.finance_approval], APPROVAL[i.manager_approval]] for i in items]
    return _xlsx("لیست خدمات", ["نام و نام خانوادگی", "کد ملی", "سال تولد", "کد موسسه", "شماره دانشجویی/دانش‌آموزی", "موسسه/نمایندگی", "مقطع", "نظام آموزشی", "دانشگاه", "سال ورودی",
                                "ورودی", "وضعیت", "کارشناس", "کارشناس ستادی", "مدارک ناقص", "تأیید مالی", "تأیید مدیر"], rows,
                 [24, 13, 9, 14, 18, 16, 18, 14, 22, 10, 8, 16, 18, 18, 10, 11, 11])


@router.get("/sanjesh/{period_id}.xlsx", dependencies=[Depends(auth.require_user)])
def sanjesh_xlsx(period_id: int, code: str = "all", db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """D-176: code = all | without (کد موسسه ندارد = هنوز قرارداد نبسته) | with. period_id = 0 ← همه‌ی لیست‌های سنجش
    (هر نفر یک بار، از تازه‌ترین لیستش؛ ستون «لیست سنجش» اضافه می‌شود)."""
    if code not in ("all", "without", "with"):
        raise HTTPException(422, "فیلتر کد موسسه: all، without یا with")
    if period_id == 0:
        periods = db.query(models.SanjeshPeriod).order_by(models.SanjeshPeriod.id.desc()).all()
        title = "همه‌ی لیست‌های سنجش"
    else:
        period = db.get(models.SanjeshPeriod, period_id)
        if not period:
            raise HTTPException(404, "دوره‌ی سنجش پیدا نشد")
        periods, title = [period], period.title
    users = {u.id: u.full_name for u in db.query(models.User).all()}
    entry_code = lambda e: (e.case.institute_code or e.case.agency_code) if e.case else None
    picked, seen = [], set()
    for period in periods:  # تازه‌ترین لیست اول؛ در «همه‌ی لیست‌ها» هر کد ملی یک بار
        for e in sorted((e for e in period.active_entries if _see_all(me) or auth.can_view_entry(me, e)), key=lambda e: e.id):
            if period_id == 0:  # اول یکتا (تازه‌ترین لیست)، بعد فیلتر کد ← وضعیت هر نفر از تازه‌ترین لیستش
                key = e.person_id or e.national_id
                if key in seen:
                    continue
                seen.add(key)
            has = bool(entry_code(e))
            if (code == "without" and has) or (code == "with" and not has):
                continue
            picked.append((period, e))
    if period_id == 0:
        picked.sort(key=lambda pe: (pe[0].id, pe[1].id))
    rows = []
    from .sanjesh import _to_entry_out
    for i, (period, e) in enumerate(picked, start=1):
        code_v = entry_code(e)
        o = _to_entry_out(e, period)  # D-118: شناسنامه و سال تولد (از ردیف یا شخص)
        rows.append([i, *([period.title] if period_id == 0 else []), e.full_name, code_v or "کد موسسه ندارد", e.national_id, o.id_number or "", o.birth_year or "", e.phone, e.file_no, e.tracking_no,
                     code_engine.LEVELS.get(e.level, "") if e.level else "", "، ".join(e.majors or []),
                     "" if e.education_system == "ندارد" else e.education_system, users.get(e.advisor_id, ""),
                     e.registration_status.replace("_", " "), e.result or "", getattr(e, "result2", None) or "", e.accepted_university or "",
                     "کامل" if services.sanjesh_entry_is_complete(e, period) else "ناقص",
                     # D-143: نظام «هردو»: ثبت‌نام علمی‌کاربردی (ستون‌های بالا = غیرانتفاعی)
                     e.file_no_ak or "", e.tracking_no_ak or "", "، ".join(e.majors_ak or []),
                     e.result_ak or "", e.result2_ak or "", e.accepted_university_ak or "",  # D-144
                     e.file_no_pv or "", e.tracking_no_pv or "", e.result_pv or "", e.result2_pv or "", e.accepted_university_pv or ""])  # D-149
    if code == "without":
        title = f"{title} - بدون کد موسسه"
    elif code == "with":
        title = f"{title} - با کد موسسه"
    head = ["ردیف", *(["لیست سنجش"] if period_id == 0 else []), "نام و نام خانوادگی", "کد موسسه", "کد ملی", "شماره شناسنامه", "سال تولد", "شماره تماس", "شماره پرونده سنجش",
                                "شماره پیگیری سنجش", "مقطع", "رشته", "نظام آموزشی", "کارشناس", "ثبت نام", "نتیجه دوره اول",
                                "نتیجه دوره دوم", "دانشگاه", "وضعیت ردیف",
                                "شماره پرونده سنجش (علمی‌کاربردی)", "شماره پیگیری سنجش (علمی‌کاربردی)", "رشته (علمی‌کاربردی)",
                                "نتیجه دوره اول (علمی‌کاربردی)", "نتیجه دوره دوم (علمی‌کاربردی)", "دانشگاه (علمی‌کاربردی)",
                                "شماره پرونده سنجش (پیوسته)", "شماره پیگیری سنجش (پیوسته)", "نتیجه دوره اول (پیوسته)",
                                "نتیجه دوره دوم (پیوسته)", "دانشگاه (پیوسته)"]
    widths = [6, *([20] if period_id == 0 else []), 22, 14, 12, 12, 9, 13, 14, 14, 16, 20, 14, 16, 11, 11, 11, 20, 10, 16, 16, 20, 12, 12, 20, 16, 16, 12, 12, 20]
    return _xlsx(title, head, rows, widths)


@router.get("/installments.xlsx", dependencies=[Depends(auth.require_user)])
def installments_xlsx(date_from: Optional[str] = None, date_to: Optional[str] = None, db: Session = Depends(get_db),
                      me: models.User = Depends(auth.require_user)):
    """سررسید اقساط همه‌ی قراردادها در یک بازه (برای پیگیری وصول)."""
    q = (db.query(models.PaymentPlanRow).join(models.Contract)
         .options(selectinload(models.PaymentPlanRow.contract).selectinload(models.Contract.case).selectinload(models.Case.person)))
    if date_from:
        q = q.filter(models.PaymentPlanRow.due_date >= date_from)
    if date_to:
        q = q.filter(models.PaymentPlanRow.due_date <= date_to)
    rows = []
    for r in q.order_by(models.PaymentPlanRow.due_date, models.PaymentPlanRow.id).all():
        c = r.contract.case
        if c.status in ("CANCELLED", "DORMANT"):  # D-111: راکد = اقساط متوقف تا برگشت
            continue
        if not (_see_all(me) or auth.can(me, "finance") or auth.in_scope(me, c)):
            continue
        rows.append([r.due_date, c.person.first_name + " " + c.person.last_name, c.person.phone_mobile,
                     c.institute_code or c.agency_code, r.contract.contract_no, (r.title or "پیش‌پرداخت") if r.kind == "prepay" else f"قسط {r.seq}",
                     r.amount, r.contract.payment_ref, "بله" if r.is_exception else ""])
    return _xlsx("سررسید اقساط", ["سررسید", "نام", "تلفن", "کد موسسه", "شماره قرارداد", "نوع", "مبلغ (ریال)", "شناسه پرداخت", "استثنا"],
                 rows, [12, 22, 13, 14, 16, 12, 16, 12, 8])


@router.get("/missing-docs.xlsx", dependencies=[Depends(auth.require_user)])
def missing_docs_xlsx(db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """فهرست پیگیری کسری مدارک (D-17)."""
    rows = []
    q = (db.query(models.Document).filter(models.Document.status.in_(["MISSING", "REJECTED"]))
         .options(selectinload(models.Document.case).selectinload(models.Case.person), selectinload(models.Document.case).selectinload(models.Case.advisor)))
    for d in q.all():
        c = d.case
        if c.status != "ACTIVE" or not (_see_all(me) or auth.in_scope(me, c)):
            continue
        rows.append([c.person.first_name + " " + c.person.last_name, c.person.phone_mobile, c.institute_code or c.agency_code,
                     code_engine.LEVELS.get(c.level, c.level), d.doc_type, DOC[d.status], c.advisor.full_name if c.advisor else ""])
    rows.sort(key=lambda r: (r[0], r[4]))
    return _xlsx("کسری مدارک", ["نام", "تلفن", "کد موسسه", "مقطع", "مدرک", "وضعیت", "کارشناس"], rows, [22, 13, 14, 16, 22, 12, 18])


# ---------------------------------------------------------------- ورود اکسل (فقط دسترسی کل)

@router.post("/import", dependencies=[Depends(auth.require_roles("دسترسی_کل"))])
async def import_excel(apply: bool = Form(False), update: bool = Form(False), files: list[UploadFile] = File(...), db: Session = Depends(get_db)):
    """اول با apply=false پیش‌نمایش بگیرید؛ چیزی ذخیره نمی‌شود. بعد همان فایل‌ها با apply=true."""
    tmp = Path(tempfile.mkdtemp(prefix="import_"))
    try:
        paths = []
        for f in files:
            if not (f.filename or "").lower().endswith((".xlsx", ".xlsm")):
                raise HTTPException(422, f"فقط فایل اکسل xlsx پذیرفته می‌شود: {f.filename}")
            p = tmp / Path(f.filename).name
            p.write_bytes(await f.read())
            paths.append(p)
        try:
            return importer.run_import(db, paths, apply, update)
        except Exception as e:  # فایل خراب/ساختار ناشناخته — پیام روشن، نه ۵۰۰ خام
            db.rollback()
            raise HTTPException(422, f"خواندن اکسل ممکن نشد: {type(e).__name__}: {e}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@router.get("/withdrawals.xlsx", dependencies=[Depends(auth.require_user)])
def withdrawals_xlsx(space: str = "cancel", db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """D-112: خروجی اکسل کنسلی / انصرافی یا راکد، با دلیل، تاریخ، ثبت‌کننده و تأییدکننده."""
    from .withdrawals import list_withdrawals
    if space not in ("cancel", "dormant"):
        raise HTTPException(422, "space باید cancel یا dormant باشد")
    st_label = {"PENDING": "در انتظار تأیید", "APPROVED": "راکد" if space == "dormant" else "در کنسلی‌ها",
                "REJECTED": "رد شد", "RESTORED": "برگشت داده شد"}
    rows = []
    for i, r in enumerate(list_withdrawals(space=space, db=db, me=me), 1):
        t = r.get("restore_target") or {}
        dest = ("سنجش · " + str(t.get("sanjesh_period") or "")) if t.get("target") == "sanjesh" else ("خدمات" if t else "")
        lvl = (code_engine.LEVELS.get(r["level"], "") if r.get("level") else "") or r.get("level_text") or ""
        rows.append([i, r["full_name"], r["code"] or "", r["national_id"] or "", r.get("birth_year") or "", r.get("prev_service") or "",
                     r.get("major") or "", r["phone"] or "", r.get("file_no") or "", r.get("id_number") or "", r.get("from_list") or "",
                     lvl, r["kind"], r["reason"] or "", r["withdraw_date"] or "", r.get("advisor") or "",
                     r["requested_by"] or ("ورود از اکسل" if r.get("imported") else ""), r["decided_by"] or "",
                     r["status_label"] if r.get("legacy") else st_label.get(r["status"], r["status"]),
                     r["restore_reason"] or "", dest, r["restored_by"] or ""])
    title = "راکد" if space == "dormant" else "کنسلی و انصرافی"
    # D-119: همان ستون‌های شیت‌های اکسل موسسه + ستون‌های سامانه
    return _xlsx(title, ["ردیف", "نام و نام خانوادگی", "کد موسسه", "کد ملی", "سال تولد", "خدمت قبلی", "رشته", "شماره تماس",
                         "شماره پرونده", "شماره شناسنامه", "از لیست", "مقطع", "دلیل راکد" if space == "dormant" else "نوع", "توضیح",
                         "تاریخ ثبت", "کارشناس", "ثبت‌کننده", "تأییدکننده", "وضعیت", "دلیل برگشت", "برگشت به", "برگشت‌دهنده"], rows,
                 [6, 22, 14, 12, 9, 12, 18, 13, 12, 12, 22, 12, 12, 40, 11, 16, 16, 16, 14, 30, 22, 16])


# ---------------------------------------------------------------- D-150: خروجی فیلترشده (سنجش / در حال خدمت)

F_SEP = "|"  # جداکننده‌ی چند مقدار در پارامترهای فیلتر
F_HEADER = ["نام و نام خانوادگی", "شماره ملی", "شماره دانشجویی", "شماره تماس", "دانشگاه", "رشته", "مقطع", "سال و نیم‌سال ورود"]  # D-196: دانشگاه
F_KEYS = ("levels", "systems", "universities", "majors", "terms", "years", "results")
TITLE_FILL = PatternFill("solid", fgColor="1F4E79")
TOTAL_FILL = PatternFill("solid", fgColor="DDEBF7")


def _period_year(title: str) -> Optional[int]:
    import re
    t = (title or "").translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
    m = re.search(r"14\d\d", t)
    if m:
        return int(m.group(0))
    m = re.search(r"(?:^|\D)(4\d\d)(?:\D|$)", t)
    return 1000 + int(m.group(1)) if m else None


def _result_label(r1, r2) -> str:
    if services._side_passed(r1, r2):
        return "قبول"
    if services._side_failed(r1, r2):
        return "مردود"
    return "بدون نتیجه"


def _level_name(lv) -> str:
    return code_engine.LEVELS.get(lv, lv or "") if lv else ""


def _service_rows(db: Session, me) -> list[dict]:
    """پرونده‌های در حال خدمت (فعال): یک ردیف برای هر پرونده از آخرین دوره‌ی خدمت."""
    out = []
    for c in load_all_cases(db):
        if c.status != "ACTIVE" or not (_see_all(me) or auth.in_scope(me, c)):
            continue
        it = to_list_item(c)
        sp = max(c.service_periods, key=lambda s: s.id) if c.service_periods else None
        level = sp.level if sp else c.level
        system = "" if it.education_system in (None, "ندارد") else it.education_system
        out.append({"name": it.full_name, "nid": it.national_id, "student_id": it.student_id or "", "phone": it.phone or "",
                    "year": it.entry_year, "term": it.entry_term or "",
                    "sides": [{"level": _level_name(level), "system": system, "university": it.university or "",
                               "majors": [m for m in [(sp.major if sp else None)] if m], "result": None}]})
    return out


def _sanjesh_rows(db: Session, me, period) -> list[dict]:
    """ردیف‌های یک دوره‌ی سنجش (بدون کنسل‌کرده‌ها). «هردو» و پیوسته = چند ثبت‌نام؛ هر کدام جدا فیلتر می‌شود."""
    year = _period_year(period.title)
    term = period.season if period.season in ("مهر", "بهمن") else ("بهمن" if "بهمن" in (period.title or "") else "مهر")
    out = []
    for e in sorted(period.active_entries, key=lambda e: e.id):
        if e.registration_status == "کنسل_کرده" or not (_see_all(me) or auth.can_view_entry(me, e)):
            continue
        sid = ""
        if e.case and e.case.service_periods:
            sid = max(e.case.service_periods, key=lambda s: s.id).university_student_id or ""
        sides = []
        ids = {"ak": (e.file_no_ak, e.tracking_no_ak), "pv": (e.file_no_pv, e.tracking_no_pv)}  # D-180
        for s in services.sanjesh_sides(e):
            system = s["system"] if s["system"] not in (None, "ندارد", "همین ثبت‌نام") else ""
            fno, tno = ids.get(s["side"], (e.file_no, e.tracking_no))
            sides.append({"level": _level_name(s["level"] or e.level) or ("کارشناسی ارشد" if period.season == "سالانه_ارشد" else ""),
                          "system": system, "university": s["accepted_university"] or e.university or "",
                          "majors": list(s["majors"] or []), "result": _result_label(s["result"], s["result2"]),
                          "file_no": (fno or "").strip(), "tracking_no": (tno or "").strip()})
        out.append({"name": e.full_name, "nid": e.national_id, "student_id": sid, "phone": e.phone or "",
                    "year": year, "term": term, "sides": sides})
    return out


def _filter_source(db: Session, me, source: str, period_id: Optional[int]) -> tuple[list[dict], Optional[models.SanjeshPeriod]]:
    if source == "sanjesh":
        period = db.get(models.SanjeshPeriod, period_id) if period_id else None
        if not period:
            raise HTTPException(404, "دوره‌ی سنجش را انتخاب کنید")
        return _sanjesh_rows(db, me, period), period
    if source != "services":
        raise HTTPException(400, "منبع گزارش نامعتبر است")
    return _service_rows(db, me), None


def _parse_filters(**kw) -> dict:
    return {k: {x.strip() for x in (kw.get(k) or "").split(F_SEP) if x.strip()} for k in F_KEYS}


def _side_ok(s: dict, f: dict) -> bool:
    return ((not f["levels"] or s["level"] in f["levels"])
            and (not f["systems"] or s["system"] in f["systems"])
            and (not f["universities"] or s["university"] in f["universities"])
            and (not f["majors"] or bool(f["majors"] & set(s["majors"])))
            and (not f["results"] or (s["result"] or "") in f["results"]))


def _apply_filters(rows: list[dict], f: dict) -> list[dict]:
    """یک ردیف وقتی می‌آید که سال و ورودی‌اش بخورد و دست‌کم یکی از ثبت‌نام‌هایش همه‌ی فیلترهای دیگر را داشته باشد."""
    out = []
    for r in rows:
        if f["years"] and str(r["year"] or "") not in f["years"]:
            continue
        if f["terms"] and r["term"] not in f["terms"]:
            continue
        hit = [s for s in r["sides"] if _side_ok(s, f)]
        if hit:
            out.append({**r, "hit": hit})
    return out


def _options(rows: list[dict]) -> dict:
    from collections import Counter
    cnt = {k: Counter() for k in F_KEYS}
    for r in rows:
        cnt["years"][str(r["year"])] += 1 if r["year"] else 0
        cnt["terms"][r["term"]] += 1 if r["term"] else 0
        for key, vals in (("levels", {s["level"] for s in r["sides"]}), ("systems", {s["system"] for s in r["sides"]}),
                          ("universities", {s["university"] for s in r["sides"]}), ("majors", {m for s in r["sides"] for m in s["majors"]}),
                          ("results", {s["result"] for s in r["sides"]})):
            for v in vals:
                if v:
                    cnt[key][v] += 1
    order = {"results": ["قبول", "مردود", "بدون نتیجه"], "terms": ["مهر", "بهمن"]}
    res = {}
    for k, c in cnt.items():
        keys = [v for v in c if c[v]]
        if k in order:
            keys.sort(key=lambda v: order[k].index(v) if v in order[k] else 9)
        elif k == "years":
            keys.sort(reverse=True)
        else:
            keys.sort(key=lambda v: (-c[v], v))
        res[k] = [{"value": v, "count": c[v]} for v in keys]
    return res


def _filtered_book(title: str, rows: list[dict], sanjesh_ids: bool = False) -> Workbook:
    """D-180: sanjesh_ids ← دو ستون «شماره پرونده سنجش» و «شماره پیگیری سنجش» (فقط منبع لیست سنجش)."""
    header = F_HEADER + (["شماره پرونده سنجش", "شماره پیگیری سنجش"] if sanjesh_ids else [])
    wb = Workbook()
    ws = wb.active
    ws.title = "".join(ch for ch in title if ch not in '[]:*?/\\')[:31] or "گزارش"
    ws.sheet_view.rightToLeft = True
    n = len(header)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.append([title] + [None] * (n - 1))
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=n)
    t = ws.cell(row=1, column=1)
    t.font = Font(name=FONT_NAME, size=18, bold=True, color="FFFFFF")
    t.fill = TITLE_FILL
    t.alignment = center
    ws.row_dimensions[1].height = 42
    ws.append(header)
    for c in ws[2]:
        c.font = Font(name=FONT_NAME, size=12, bold=True, color="FFFFFF")
        c.fill = HEAD_FILL
        c.alignment = center
    ws.row_dimensions[2].height = 28
    longest = [len(h) for h in header]
    for r in rows:
        majors = []
        for s in r["hit"]:
            majors += [m for m in s["majors"] if m not in majors]
        levels = []
        for s in r["hit"]:
            if s["level"] and s["level"] not in levels:
                levels.append(s["level"])
        entry = " ".join(str(x) for x in (r["term"], r["year"]) if x)
        # D-196: دانشگاهِ ثبت‌نام(های)ی که با فیلتر خورده — سنجش: دانشگاه قبولی (اگر هنوز نتیجه نیامده، انتخابی)
        unis = "، ".join(dict.fromkeys(s["university"] for s in r["hit"] if s.get("university")))
        vals = [r["name"], r["nid"], r["student_id"], _phone_value(r["phone"]), unis, "، ".join(majors), "، ".join(levels), entry]
        if sanjesh_ids:  # ثبت‌نام(های)ی که با فیلتر خورده؛ «هردو»/پیوسته: هر کدام شماره‌ی خودش
            uniq = lambda k: "، ".join(dict.fromkeys(s.get(k, "") for s in r["hit"] if s.get(k, "")))
            vals += [uniq("file_no"), uniq("tracking_no")]
        ws.append(["" if v is None else v for v in vals])
        i = ws.max_row
        for col, c in enumerate(ws[i], 1):
            c.font = Font(name=FONT_NAME, size=12)
            c.alignment = center
            if col == 4:
                c.number_format = PHONE_FMT
            if col == 2 or col > len(F_HEADER):  # کد ملی و شماره‌های سنجش متن (صفر اول نیفتد)
                c.number_format = "@"
            longest[col - 1] = max(longest[col - 1], min(len(str(c.value or "")), 50))
        ws.row_dimensions[i].height = 22
    ws.append([f"جمع دانشجویان: {len(rows)} نفر"] + [None] * (n - 1))
    last = ws.max_row
    ws.merge_cells(start_row=last, start_column=1, end_row=last, end_column=n)
    tc = ws.cell(row=last, column=1)
    tc.font = Font(name=FONT_NAME, size=14, bold=True, color="1F4E79")
    tc.fill = TOTAL_FILL
    tc.alignment = center
    ws.row_dimensions[last].height = 30
    for i in range(1, n + 1):
        ws.column_dimensions[get_column_letter(i)].width = round(max(longest[i - 1] * 1.2 + 5, 12), 1)
    ws.freeze_panes = "A3"
    if rows:
        ws.auto_filter.ref = f"A2:{get_column_letter(n)}{last - 1}"
    ws.page_setup.orientation = "portrait"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.print_title_rows = "1:2"
    return wb


@router.get("/filtered/options", dependencies=[Depends(auth.require_user)])
def filtered_options(source: str = "services", period_id: Optional[int] = None, levels: str = "", systems: str = "", universities: str = "",
                     majors: str = "", terms: str = "", years: str = "", results: str = "",
                     db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """D-150: گزینه‌های فیلتر (با تعداد) و تعداد ردیف‌هایی که با فیلترهای فعلی در اکسل می‌آید."""
    rows, period = _filter_source(db, me, source, period_id)
    f = _parse_filters(levels=levels, systems=systems, universities=universities, majors=majors, terms=terms, years=years, results=results)
    return {"total": len(rows), "count": len(_apply_filters(rows, f)), "options": _options(rows),
            "period_title": period.title if period else None}


@router.get("/filtered.xlsx", dependencies=[Depends(auth.require_user)])
def filtered_xlsx(source: str = "services", period_id: Optional[int] = None, title: str = "", levels: str = "", systems: str = "",
                  universities: str = "", majors: str = "", terms: str = "", years: str = "", results: str = "",
                  sanjesh_ids: bool = False,
                  db: Session = Depends(get_db), me: models.User = Depends(auth.require_user)):
    """D-150: اکسل فیلترشده با هفت ستون، تیتر ادغام‌شده‌ی B Nazanin و ردیف جمع دانشجویان در انتها."""
    rows, period = _filter_source(db, me, source, period_id)
    f = _parse_filters(levels=levels, systems=systems, universities=universities, majors=majors, terms=terms, years=years, results=results)
    picked = sorted(_apply_filters(rows, f), key=lambda r: r["name"])
    title = (title or "").strip() or (f"لیست {period.title}" if period else "لیست دانشجویان در حال خدمت")
    buf = io.BytesIO()
    _filtered_book(title, picked, sanjesh_ids=sanjesh_ids and source == "sanjesh").save(buf)
    buf.seek(0)
    name = f"{title} {services.today_jalali_str().replace('/', '-')}.xlsx"
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


# ---------------------------------------------------------------- D-158: کدهای حسابداری مبنا

@router.post("/accounting-codes")
async def accounting_codes(apply: bool = Form(False), files: list[UploadFile] = File(...), db: Session = Depends(get_db),
                           me: models.User = Depends(auth.require_roles("دسترسی_کل"))):
    """فایل کدهای حسابداری مبناست: پیش‌نمایش همه‌ی اصلاح‌ها (apply=false)، بعد اعمال (پشتیبان، اصلاح کدها و پوشه‌ها،
    و ساخت پرونده‌ی کدهای جاافتاده)."""
    from .. import code_master
    tmp = Path(tempfile.mkdtemp(prefix="acc_"))
    try:
        paths = []
        for f in files:
            if not (f.filename or "").lower().endswith((".xlsx", ".xlsm")):
                raise HTTPException(422, f"فقط فایل اکسل xlsx پذیرفته می‌شود: {f.filename}")
            p = tmp / Path(f.filename).name
            p.write_bytes(await f.read())
            paths.append(p)
        acc, problems = code_master.read_accounting(paths)
        if not acc:
            raise HTTPException(422, "در این فایل کد حسابداری پیدا نشد (ستون «نام حساب تفصیلی» با نام و کد)")
        pl = code_master.plan(db, acc)
        out = {"accounting_codes": len(acc), "changes": pl["changes"], "notes": pl["notes"], "problems": problems, "applied": False}
        if not apply:
            return out
        backup = None
        try:
            from .. import auto_backup
            backup = auto_backup.run_backup("پیش از اصلاح کدها با فایل حسابداری").get("folder")
        except Exception:
            backup = None
        n = code_master.apply_plan(db, pl["changes"], me.id)
        rep = importer.run_import(db, paths, True, False)  # D-157: کدهای جاافتاده ← پرونده
        out.update(applied=True, changed=n, backup=backup,
                   created=rep["counts"].get("پرونده‌ی جاافتاده از فایل حسابداری", 0),
                   attached=rep["counts"].get("کد حسابداری روی پرونده‌ی بی‌کد نشست", 0), import_diffs=rep.get("code_diffs", []))
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

"""
تولید اسناد Word: قرارداد (سه نوع، D-13)، فیش اقساط (D-28) و فرم ثبت‌نام (D-15، D-16).

دو راه:
  ۱) قالب داخلی: یک متن قرارداد عمومی که این‌جا نوشته شده و خانه‌های خالی از
     دیتابیس و «مشخصات موسسه» (تنظیمات) پر می‌شوند (پیش‌فرض؛ بدون نیاز به هیچ فایل).
  ۲) قالب Word خود موسسه: اگر در پوشه‌ی TEMPLATES_DIR فایلی با نام
     «قرارداد دانشگاهی.docx» / «قرارداد ارشد.docx» / «قرارداد دیپلم و مهارت.docx» /
     «فرم ثبت نام.docx» باشد، همان فایل باز می‌شود و جای‌نگهدارهای {{...}} آن
     (فهرست در PLACEHOLDERS) پر می‌شوند؛ شکل و قلم فایل اصلی دست نمی‌خورد.

همه‌ی مبالغ ریال (D-21)؛ تخفیف فقط اگر >0 باشد چاپ می‌شود (D-23b)؛ قسط‌های
استثنا در فیش بولد (D-26).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from docx import Document
from docx.enum.section import WD_ORIENT  # noqa: F401  (برای توسعه‌ی بعدی)
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

FONT = "B Nazanin"  # اگر نصب نباشد Word خودش قلم جایگزین فارسی می‌گذارد
FA = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")

from collections.abc import Mapping
import json

# مشخصات موسسه روی قرارداد/فرم/فیش — از «تنظیمات ← مشخصات موسسه» (فایل institute.json
# در SETTINGS_DIR). این‌ها فقط پیش‌فرض خالیِ نمونه‌اند؛ هر موسسه مال خودش را وارد می‌کند.
INSTITUTE_DEFAULTS = {
    "name": "موسسه نمونه",
    "reg_no": "00000",
    "address": "نشانی موسسه (از تنظیمات ← مشخصات موسسه وارد کنید)",
    "phone": "02100000000",
    "admin_phone": "09000000000",
}
INSTITUTE_KEYS = tuple(INSTITUTE_DEFAULTS)


def institute_path() -> Path:
    from ..config import SETTINGS_DIR
    return SETTINGS_DIR / "institute.json"


def load_institute() -> dict:
    out = dict(INSTITUTE_DEFAULTS)
    try:
        data = json.loads(institute_path().read_text(encoding="utf-8"))
        out.update({k: str(v).strip() for k, v in data.items() if k in INSTITUTE_DEFAULTS and v is not None and str(v).strip()})
    except (OSError, ValueError):
        pass
    return out


def save_institute(values: dict) -> dict:
    cur = load_institute()
    cur.update({k: str(v).strip() for k, v in values.items() if k in INSTITUTE_DEFAULTS and v is not None})
    p = institute_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
    return load_institute()


class _Institute(Mapping):
    """هر بار از فایل تنظیمات خوانده می‌شود تا تغییر بدون راه‌اندازی دوباره اعمال شود."""
    def __getitem__(self, k):
        return load_institute()[k]

    def __iter__(self):
        return iter(INSTITUTE_DEFAULTS)

    def __len__(self):
        return len(INSTITUTE_DEFAULTS)


INSTITUTE = _Institute()


def fa(v) -> str:
    return "" if v is None else str(v).translate(FA)


def rial(n: Optional[int]) -> str:
    return "" if n is None else fa(f"{int(n):,}".replace(",", "٬"))


def dmy(jdate: Optional[str]) -> str:
    """«1405/01/26» → «26/01/1405» (شکل نوشتاری قراردادهای موسسه)."""
    if not jdate:
        return ""
    parts = str(jdate).split("/")
    return "/".join(reversed(parts)) if len(parts) == 3 else str(jdate)


def money_w(n: Optional[int]) -> str:
    """400000000 → «000/000/400» (مثل قراردادهای Word موسسه)."""
    if not n:
        return "0"
    return "/".join(reversed(f"{int(n):,}".split(",")))


# ---------------------------------------------------------------- عدد به حروف

_ONES = ["", "یک", "دو", "سه", "چهار", "پنج", "شش", "هفت", "هشت", "نه", "ده", "یازده", "دوازده", "سیزده",
         "چهارده", "پانزده", "شانزده", "هفده", "هجده", "نوزده"]
_TENS = ["", "", "بیست", "سی", "چهل", "پنجاه", "شصت", "هفتاد", "هشتاد", "نود"]
_HUNDREDS = ["", "صد", "دویست", "سیصد", "چهارصد", "پانصد", "ششصد", "هفتصد", "هشتصد", "نهصد"]
_SCALES = ["", "هزار", "میلیون", "میلیارد", "هزار میلیارد"]


def _three(n: int) -> str:
    parts = []
    if n >= 100:
        parts.append(_HUNDREDS[n // 100])
        n %= 100
    if n >= 20:
        parts.append(_TENS[n // 10])
        n %= 10
    if n:
        parts.append(_ONES[n])
    return " و ".join(parts)


def num_to_words(n: int) -> str:
    """۴۵۰۰۰۰۰۰ → «چهل و پنج میلیون»."""
    if n == 0:
        return "صفر"
    groups, i = [], 0
    while n:
        n, r = divmod(n, 1000)
        if r:
            groups.append(f"{_three(r)} {_SCALES[i]}".strip())
        i += 1
    return " و ".join(reversed(groups))


def toman_words(rial_amount: int) -> str:
    return f"{num_to_words(int(rial_amount) // 10)} تومان"


# ---------------------------------------------------------------- داده

ORDINALS = ("اول", "دوم", "سوم", "چهارم", "پنجم", "ششم", "هفتم", "هشتم", "نهم", "دهم", "یازدهم")  # D-189


@dataclass
class ContractData:
    contract_type: str  # دانشگاهی | ارشد | دیپلم_و_مهارت
    contract_no: str
    contract_date: str
    advisor_name: str
    title: str  # آقای / خانم
    full_name: str
    father_name: str = ""
    national_id: str = ""
    phone: str = ""
    issued_from: str = ""
    major: str = ""
    goal: str = ""  # «کاردانی، کارشناسی» / «کارشناسی ارشد» / «مهارت / دیپلم»
    address: str = ""
    postal_code: str = ""
    total_amount: int = 0
    discount: int = 0
    prepay_amount: int = 0
    prepay_date: str = ""
    payment_ref: str = ""
    normal_installment: int = 0
    rows: list = field(default_factory=list)  # [{seq, kind, due_date, amount, is_exception, reasons}]
    institute_code: str = ""  # D-102: کد موسسه پرونده در سربرگ قرارداد
    separate_fees: list = field(default_factory=list)  # D-119: [{title, amount, date}] هزینه سنجش، جدا از مبلغ قرارداد
    plan_note: str = ""  # D-175: «یک ماه در میان» / تنفس ارشد — کنار استثناها چاپ می‌شود
    prepays: list = field(default_factory=list)  # D-189: [{amount, date, ref}] به ترتیب تاریخ — وقتی بیش از یکی است

    @property
    def installments(self):
        return [r for r in self.rows if r["kind"] == "installment"]

    def values(self) -> dict:
        inst = self.installments
        exc = [r for r in inst if r["is_exception"]]
        exc_text = "، ".join(f"{fa(r['due_date'])} مبلغ {rial(r['amount'])} ریال" for r in exc) or "ندارد"
        if self.plan_note:
            exc_text = f"{exc_text} — {fa(self.plan_note)}" if exc else fa(self.plan_note)
        return {
            "شماره_قرارداد": fa(self.contract_no), "تاریخ_قرارداد": fa(self.contract_date),
            "کارشناس": self.advisor_name, "عنوان": self.title, "نام_کامل": self.full_name,
            "نام_پدر": self.father_name, "کد_ملی": fa(self.national_id), "تلفن": fa(self.phone),
            "صادره_از": self.issued_from, "رشته": self.major, "مقطع_قرارداد": self.goal,
            "آدرس": fa(self.address), "کد_پستی": fa(self.postal_code),
            "مبلغ_کل": rial(self.total_amount), "مبلغ_کل_حروف": toman_words(self.total_amount),
            "تخفیف": rial(self.discount) if self.discount else "",
            "پیش_پرداخت": rial(self.prepay_amount) if self.prepay_amount else "ندارد",
            "تاریخ_پیش_پرداخت": fa(self.prepay_date), "شناسه": fa(self.payment_ref),
            "تعداد_اقساط": fa(len(inst)), "مبلغ_قسط": rial(self.normal_installment),
            "جمع_اقساط": rial(sum(r["amount"] for r in inst)),
            "اقساط_از": fa(inst[0]["due_date"]) if inst else "", "اقساط_تا": fa(inst[-1]["due_date"]) if inst else "",
            "استثنا": exc_text,
            "پیش_پرداخت_جزئیات": self.prepay_detail_text(),
            "نام_موسسه": INSTITUTE["name"], "شماره_ثبت": fa(INSTITUTE["reg_no"]),
            **self.word_values(),
        }

    def prepay_parts(self) -> list:
        """D-189: [(«پیش پرداخت اول», مبلغ, تاریخ, شناسه), …] — فقط وقتی بیش از یک پیش‌پرداخت هست."""
        ps = [p for p in (self.prepays or []) if p.get("amount")]
        if len(ps) < 2:
            return []
        return [(f"پیش پرداخت {ORDINALS[i] if i < len(ORDINALS) else fa(i + 1)}", rial(p["amount"]), fa(p.get("date") or ""),
                 fa(p.get("ref") or "")) for i, p in enumerate(ps)]

    def prepay_detail_text(self) -> str:
        parts = self.prepay_parts()
        return "؛ ".join(f"{t} به مبلغ {a} ریال در تاریخ {d or '—'}" + (f" با شناسه {r}" if r else "") for t, a, d, r in parts)

    def word_values(self) -> dict:
        """
        D-100: شکل نوشتاری قراردادهای Word خود موسسه (برای قالبی که موسسه در backend/templates بگذارد):
        رقم لاتین، تاریخ «روز/ماه/سال» (مثل 26/01/1405) و مبلغ با گروه‌های وارونه (مثل 000/000/400)
        که Word در متن راست‌به‌چپ همان‌طور که موسسه می‌نویسد نشان می‌دهد.
        """
        inst = self.installments
        exc = [r for r in inst if r["is_exception"]]
        return {
            "تاریخ_قرارداد_dmy": dmy(self.contract_date), "شماره_قرارداد_l": self.contract_no,
            "تلفن_l": self.phone, "کد_ملی_l": self.national_id, "کد_پستی_l": self.postal_code, "شناسه_l": self.payment_ref,
            "مبلغ_کل_ق": money_w(self.total_amount), "تخفیف_ق": f"{money_w(self.discount)} ریال" if self.discount else "",
            "تخفیف_متن": f"   تخفیف ویژه مدیریت: {money_w(self.discount)} ریال" if self.discount else "",
            "پیش_پرداخت_ق": money_w(self.prepay_amount) if self.prepay_amount else "ندارد",
            "تاریخ_پیش_پرداخت_dmy": dmy(self.prepay_date), "تعداد_اقساط_l": str(len(inst)),
            "مبلغ_قسط_ق": money_w(self.normal_installment), "جمع_اقساط_ق": money_w(sum(r["amount"] for r in inst)),
            "اقساط_از_dmy": dmy(inst[0]["due_date"]) if inst else "", "اقساط_تا_dmy": dmy(inst[-1]["due_date"]) if inst else "",
            "استثنا_ق": (" و ".join(f"تاریخ: {dmy(r['due_date'])} مبلغ: {money_w(r['amount'])} ریال" for r in exc) or "ندارد")
            + (f" — {self.plan_note}" if self.plan_note else ""),
        }


PLACEHOLDERS = list(ContractData("", "", "", "", "", "").values().keys())


# ---------------------------------------------------------------- طراحی (D-89)

DEFAULT_LOGO = Path(__file__).resolve().parents[1] / "assets" / "logo.png"


def logo_path() -> Path:
    """لوگوی خود موسسه (تنظیمات ← مشخصات موسسه) اگر بارگذاری شده باشد، وگرنه لوگوی عمومی."""
    from ..config import SETTINGS_DIR
    own = SETTINGS_DIR / "logo.png"
    return own if own.is_file() else DEFAULT_LOGO


class _Logo:
    def is_file(self) -> bool:
        return logo_path().is_file()

    def __str__(self) -> str:
        return str(logo_path())

    def __fspath__(self) -> str:
        return str(logo_path())


LOGO = _Logo()
BLUE, BLUE_LIGHT, LINE, YELLOW, GRAY = "00679C", "E8F3F9", "9FC3D6", "FFF4CC", "F4F6F8"


def _rpr_fonts(rPr, size, bold, rtl=True):
    fonts = rPr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rPr.insert(0, fonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        fonts.set(qn(attr), FONT)
    # عدد: بدون w:rtl ولی با قالب complex script (همان قلم و اندازه‌ی B Nazanin)
    rPr.append(OxmlElement("w:cs") if not rtl else OxmlElement("w:rtl"))
    if bold:
        rPr.append(OxmlElement("w:bCs"))
    szcs = OxmlElement("w:szCs")
    szcs.set(qn("w:val"), str(int(size * 2)))
    rPr.append(szcs)
    _order_rpr(rPr)


_RPR_ORDER = ["rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps", "strike", "dstrike", "outline", "shadow", "emboss",
              "imprint", "noProof", "snapToGrid", "vanish", "webHidden", "color", "spacing", "w", "kern", "position", "sz", "szCs",
              "highlight", "u", "effect", "bdr", "shd", "fitText", "vertAlign", "rtl", "cs", "em", "lang", "eastAsianLayout", "specVanish", "oMath"]


def _order_rpr(rPr):
    """ترتیب استاندارد عناصر rPr تا Word سخت‌گیر هم فایل را بی‌خطا باز کند."""
    rank = {f"{{{qn('w:b').split('}')[0][1:]}}}{n}": i for i, n in enumerate(_RPR_ORDER)}
    kids = list(rPr)
    kids.sort(key=lambda e: rank.get(e.tag, 99))
    for e in kids:
        rPr.append(e)


def _rtl_paragraph(p, align=WD_ALIGN_PARAGRAPH.JUSTIFY, after=3, line=1.2):
    pPr = p._p.get_or_add_pPr()
    if pPr.find(qn("w:bidi")) is None:
        pPr.append(OxmlElement("w:bidi"))
    p.alignment = align
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.line_spacing = line


# D-103: عددها (تاریخ، مبلغ، تلفن، شماره‌ی بند) در run چپ‌به‌راست جدا؛ Word عددِ داخل run راست‌به‌چپ
# را با «/» و «٬» وارونه نشان می‌دهد (۱۴۰۵/۰۲/۰۶ ← ۰۶/۰۲/۱۴۰۵).
_NUM = re.compile(r"[0-9۰-۹](?:[0-9۰-۹/٬,.:\-]*[0-9۰-۹])?")


def _run(p, text, bold=False, size=11, color=None):
    pieces = [(m.start(), m.end()) for m in _NUM.finditer(text or "")]
    if not pieces:
        return _run1(p, text, bold, size, color, rtl=True)
    pos, r = 0, None
    for a, b in pieces:
        if a > pos:
            r = _run1(p, text[pos:a], bold, size, color, rtl=True)
        r = _run1(p, text[a:b], bold, size, color, rtl=False)
        pos = b
    if pos < len(text):
        r = _run1(p, text[pos:], bold, size, color, rtl=True)
    return r


def _run1(p, text, bold=False, size=11, color=None, rtl=True):
    r = p.add_run(text)
    r.bold = bold
    r.font.size = Pt(size)
    r.font.name = FONT
    _rpr_fonts(r._r.get_or_add_rPr(), size, bold, rtl)
    if color:
        r.font.color.rgb = RGBColor.from_string(color)
    return r


def _para(container, parts, align=WD_ALIGN_PARAGRAPH.JUSTIFY, size=11, after=3, color=None, line=1.2):
    """parts: رشته یا [(متن، بولد؟)]."""
    p = container.add_paragraph()
    _rtl_paragraph(p, align, after, line)
    if isinstance(parts, str):
        parts = [(parts, False)]
    for text, bold in parts:
        _run(p, text, bold=bold, size=size, color=color)
    return p


def _cell_para(cell, parts, align=WD_ALIGN_PARAGRAPH.RIGHT, size=10.5, color=None, first=True):
    p = cell.paragraphs[0] if first and not cell.paragraphs[0].runs else cell.add_paragraph()
    _rtl_paragraph(p, align, after=0, line=1.1)
    if isinstance(parts, str):
        parts = [(parts, False)]
    for text, bold in parts:
        _run(p, text, bold=bold, size=size, color=color)
    return p


def _shade(cell, fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    tcPr.append(shd)


def _borders(table, color=LINE, size=6, inside=True, outer=True):
    tblPr = table._tbl.tblPr
    b = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        on = inside if edge.startswith("inside") else outer
        el.set(qn("w:val"), "single" if on else "nil")
        el.set(qn("w:sz"), str(size))
        el.set(qn("w:color"), color)
        b.append(el)
    tblPr.append(b)


def _cell_borders(cell, **edges):
    """edges: top="00679C:12" ..."""
    tcPr = cell._tc.get_or_add_tcPr()
    b = OxmlElement("w:tcBorders")
    for edge, spec in edges.items():
        color, sz = spec.split(":")
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single" if sz != "0" else "nil")
        el.set(qn("w:sz"), sz)
        el.set(qn("w:color"), color)
        b.append(el)
    tcPr.append(b)


def _rtl_table(table, widths_cm=None):
    """جدول راست‌به‌چپ با عرض ستون ثابت (Word و LibreOffice هر دو همین را رعایت می‌کنند)."""
    tbl = table._tbl
    tblPr = tbl.tblPr
    tblPr.append(OxmlElement("w:bidiVisual"))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    if not widths_cm:
        return
    tw = int(sum(widths_cm) * 567)
    for tag in ("w:tblW", "w:tblLayout"):
        old = tblPr.find(qn(tag))
        if old is not None:
            tblPr.remove(old)
    w = OxmlElement("w:tblW")
    w.set(qn("w:w"), str(tw))
    w.set(qn("w:type"), "dxa")
    tblPr.append(w)
    lay = OxmlElement("w:tblLayout")
    lay.set(qn("w:type"), "fixed")
    tblPr.append(lay)
    grid = tbl.tblGrid
    for gc in list(grid):
        grid.remove(gc)
    for wcm in widths_cm:
        gc = OxmlElement("w:gridCol")
        gc.set(qn("w:w"), str(int(wcm * 567)))
        grid.append(gc)
    for row in table.rows:
        for i, wcm in enumerate(widths_cm):
            if i < len(row.cells):
                row.cells[i].width = Cm(wcm)


def _widths_new_row(table, widths_cm):
    for i, wcm in enumerate(widths_cm):
        table.rows[-1].cells[i].width = Cm(wcm)


def _valign(cell, how="center"):
    tcPr = cell._tc.get_or_add_tcPr()
    v = OxmlElement("w:vAlign")
    v.set(qn("w:val"), how)
    tcPr.append(v)


def _row_height(row, cm):
    trPr = row._tr.get_or_add_trPr()
    h = OxmlElement("w:trHeight")
    h.set(qn("w:val"), str(int(cm * 567)))
    h.set(qn("w:hRule"), "atLeast")
    trPr.append(h)


def _field(p, code, size=8.5):
    r = _run(p, "", size=size)
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), code)
    inner = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.text = "1"
    inner.append(t)
    fld.append(inner)
    r._r.addnext(fld)


def _new_doc(top=3.4, bottom=3.6) -> Document:
    doc = Document()
    sec = doc.sections[0]
    sec.page_height, sec.page_width = Cm(29.7), Cm(21)
    sec.left_margin = sec.right_margin = Cm(1.7)
    sec.top_margin, sec.bottom_margin = Cm(top), Cm(bottom)
    sec.header_distance = Cm(0.8)
    sec.footer_distance = Cm(0.7)
    sectPr = sec._sectPr
    if sectPr.find(qn("w:bidi")) is None:
        sectPr.append(OxmlElement("w:bidi"))
    st = doc.styles["Normal"]
    st.font.name = FONT
    st.font.size = Pt(11)
    rpr = st.element.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.append(fonts)
    fonts.set(qn("w:cs"), FONT)
    return doc


def _header(section, title: str, meta: list):
    """سربرگ هر صفحه: لوگو + نام موسسه + عنوان سند + خلاصه (شماره، تاریخ، ...)."""
    hdr = section.header
    hdr.is_linked_to_previous = False
    for p in hdr.paragraphs:
        p.text = ""
    t = hdr.add_table(rows=1, cols=3, width=Cm(17.6))
    _rtl_table(t, [2.4, 10.4, 4.8])
    _borders(t, inside=False, outer=False)
    c_logo, c_mid, c_meta = t.rows[0].cells
    if LOGO.is_file():
        p = c_logo.paragraphs[0]
        _rtl_paragraph(p, WD_ALIGN_PARAGRAPH.CENTER, after=0)
        p.add_run().add_picture(str(LOGO), width=Cm(2.15))
    _valign(c_mid)
    _cell_para(c_mid, [(INSTITUTE["name"], True)], WD_ALIGN_PARAGRAPH.CENTER, size=13, color=BLUE)
    _cell_para(c_mid, [(title, True)], WD_ALIGN_PARAGRAPH.CENTER, size=11.5, first=False)
    _cell_para(c_mid, f"شماره‌ی ثبت {fa(INSTITUTE['reg_no'])}", WD_ALIGN_PARAGRAPH.CENTER, size=8.5, color="5F6B76", first=False)
    _valign(c_meta)
    first = True
    for label, value in meta:
        _cell_para(c_meta, [(f"{label}: ", True), (value or "—", False)], WD_ALIGN_PARAGRAPH.RIGHT, size=9.5, first=first)
        first = False
    line = hdr.add_paragraph()
    _rtl_paragraph(line, after=0)
    pPr = line._p.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "12")
    bottom.set(qn("w:color"), BLUE)
    bdr.append(bottom)
    pPr.append(bdr)


def _footer_signatures(section, boxes: list, stamp: Optional[Path] = None, note: str = "", info: bool = True):
    """پاورقی هر صفحه: جای امضا/مهر (و مهر اسکن‌شده‌ی موسسه اگر خودکار باشد) + نشانی و شماره‌ی صفحه."""
    ftr = section.footer
    ftr.is_linked_to_previous = False
    for p in ftr.paragraphs:
        p.text = ""
    t = ftr.add_table(rows=1, cols=len(boxes), width=Cm(17.6))
    _rtl_table(t, [17.6 / len(boxes)] * len(boxes))
    _borders(t, color=LINE, inside=True, outer=True)
    for cell, (label, kind) in zip(t.rows[0].cells, boxes):
        _shade(cell, "FFFFFF")
        _cell_para(cell, [(label, True)], WD_ALIGN_PARAGRAPH.CENTER, size=9.5, color=BLUE)
        if kind == "institute" and stamp is not None and stamp.is_file():
            p = cell.add_paragraph()
            _rtl_paragraph(p, WD_ALIGN_PARAGRAPH.CENTER, after=0)
            p.add_run().add_picture(str(stamp), height=Cm(1.75))
        if not (kind == "institute" and stamp is not None and stamp.is_file()):
            for _ in range(3):
                _cell_para(cell, " ", WD_ALIGN_PARAGRAPH.CENTER, size=9, first=False)
    _row_height(t.rows[0], 2.35)
    if not info:  # D-102: بعد از امضا هیچ نوشته‌ای نباشد
        return
    p = ftr.add_paragraph()
    _rtl_paragraph(p, WD_ALIGN_PARAGRAPH.CENTER, after=0)
    _run(p, f"{note + ' · ' if note else ''}{INSTITUTE['address']} · تلفن {fa(INSTITUTE['phone'])} · صفحه‌ی ", size=7.5, color="5F6B76")
    _field(p, "PAGE", 7.5)
    _run(p, " از ", size=7.5, color="5F6B76")
    _field(p, "SECTIONPAGES", 7.5)


def _page_break(doc):
    p = doc.add_paragraph()
    _rtl_paragraph(p, after=0)
    p.add_run().add_break(WD_BREAK.PAGE)


def _heading(doc, text, size=12, new_page=False):
    p = _para(doc, [(text, True)], WD_ALIGN_PARAGRAPH.RIGHT, size=size, after=4, color=BLUE)
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.page_break_before = new_page  # بدون پاراگراف خالی → صفحه‌ی سفید اضافه ساخته نمی‌شود
    p.paragraph_format.keep_with_next = True
    pPr = p._p.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "6")
    bottom.set(qn("w:color"), LINE)
    bdr.append(bottom)
    pPr.append(bdr)
    return p


def _kv_table(doc, pairs: list, cols=2, label_w=3.0, fill=BLUE_LIGHT, size=10.5):
    """جدول «عنوان: مقدار» چندستونه؛ pairs = [(عنوان، مقدار، بولد؟)]."""
    rows = (len(pairs) + cols - 1) // cols
    t = doc.add_table(rows=rows, cols=cols * 2)
    total = 17.6
    val_w = total / cols - label_w
    _rtl_table(t, [label_w, val_w] * cols)
    _borders(t, color=LINE)
    for i, item in enumerate(pairs):
        label, value = item[0], item[1]
        bold = item[2] if len(item) > 2 else False
        r, c = divmod(i, cols)
        lc, vc = t.rows[r].cells[c * 2], t.rows[r].cells[c * 2 + 1]
        _shade(lc, fill)
        _cell_para(lc, [(label, True)], WD_ALIGN_PARAGRAPH.RIGHT, size=size - 0.5, color=BLUE)
        _cell_para(vc, [(value or "", bold)], WD_ALIGN_PARAGRAPH.RIGHT, size=size)
        _valign(lc)
        _valign(vc)
    for i, row in enumerate(t.rows):
        _row_height(row, 0.6)
        trPr = row._tr.get_or_add_trPr()
        trPr.append(OxmlElement("w:cantSplit"))
        if i < len(t.rows) - 1:  # کل جدول در یک صفحه بماند (D-101)
            for cell in row.cells:
                for p in cell.paragraphs:
                    p.paragraph_format.keep_with_next = True
    return t


def _gap(doc, pts=4):
    p = doc.add_paragraph()
    _rtl_paragraph(p, after=0)
    p.paragraph_format.space_after = Pt(pts)
    r = p.add_run("")
    r.font.size = Pt(2)


# ---------------------------------------------------------------- متن قراردادها (D-101)
# متن هر سه نوع، همان متن قراردادهای Word خود موسسه است (فقط فاصله‌گذاری، نیم‌فاصله و غلط‌های
# تایپی آشکار مرتب شده)؛ شکل: سربرگ و پاورقیِ همان فیش اقساط، تا کل قرارداد یکدست و رسمی باشد.

_UNI_OBLIGATIONS = [
    ("۴-۱", "مشاور (وکیل) موظف است بنا به تاریخ‌های اعلام‌شده‌ی سازمان سنجش (www.sanjesh.org) داوطلب را مطابق قوانین هر دانشگاه (سراسری، آزاد، علمی‌کاربردی، غیرانتفاعی، پیام نور و غیره) پیش‌ثبت‌نام نماید."),
    ("تبصره:", "پس از تأیید و قبولی سازمان سنجش نسبت به پیش‌ثبت‌نام داوطلب (موکل)، مشاور (وکیل) موظف به انجام تعهدات خود می‌باشد. در غیر این صورت ثبت‌نام داوطلب موکول به اولین ورودی دانشگاه پس از آن می‌گردد."),
    ("۴-۲", "مشاور (وکیل) موظف به ارسال مدارک دریافتی داوطلب به دانشگاه می‌باشد."),
    ("۴-۳", "مشاور (وکیل) موظف است تا بررسی مدارک از طریق سازمان سنجش (در حدود ۳ هفته)، داوطلب (موکل) را تا شروع ثبت‌نام نهایی و دریافت کد دانشجویی همراهی نماید."),
    ("تبصره:", "ملاک زمان اعلام‌شده، آخرین روز تمدید ثبت‌نام سایت سازمان سنجش می‌باشد."),
    ("۴-۴", "مشاور (وکیل) موظف است پس از دریافت کد ورود و رمز صفحه‌ی دانشجویی (حدود ۳ هفته)، داوطلب (موکل) را مطلع نماید."),
    ("۴-۵", "پس از دریافت صفحه‌ی شخصی، داوطلب (موکل) را برای دریافت کارت دانشجویی همراهی نماید."),
    ("۴-۶", "مشاور (وکیل) موظف است تمامی اطلاعات مربوط به کلاس، امتحانات، میزان شهریه و موارد مرتبط به ادامه‌ی تحصیل را در کانال تلگرامی واحد دانشگاهی، به داوطلب (موکل) اطلاع‌رسانی نماید."),
    ("۴-۷", "پس از اتمام مراحل ثبت‌نام، مشاور (وکیل) موظف به ارسال منابع کپسوله (خلاصه) می‌باشد."),
    ("۴-۸", "در طول هر ترم، مشاور (وکیل) موظف به خدمات پشتیبانی آنلاین جهت رفع مشکلات تحصیلی به داوطلب (موکل) می‌باشد."),
    ("۴-۹", "قبل از اتمام ترم و شروع امتحانات، بسته‌ی احتمالی هر درس ارسال می‌گردد."),
    ("۴-۱۰", "مشاور (وکیل) موظف است بنا به ثبت‌نام داوطلب (موکل) در هر ترم و دریافت ۱۲ تا ۲۴ واحد دانشگاهی، متناسب با قوانین دریافت معدل، داوطلب (موکل) را تا فارغ‌التحصیلی همراهی نماید."),
]
_UNI_DUTIES = [
    ("۵-۱", "داوطلب (موکل) موظف به مطالعه‌ی دقیق بندهای مندرج قرارداد می‌باشد."),
    ("۵-۲", "داوطلب (موکل) موظف به ارائه‌ی اصل یا کپی برابر اصل (ریز نمرات و سوابق تحصیلی، اصل دیپلم یا فوق‌دیپلم یا پیش‌دانشگاهی، کارت ملی، شناسنامه، پایان خدمت و ۶ قطعه عکس ۳×۴) می‌باشد."),
    ("تبصره:", "صحت مدارک به عهده‌ی داوطلب (موکل) می‌باشد."),
    ("۵-۳", "داوطلب (موکل) موظف است در صورت تغییر آدرس یا تلفن‌های تماس، مشاور (وکیل) را کتباً مطلع نماید."),
    ("۵-۴", "داوطلب (موکل) موظف به پرداخت شهریه‌ی ثبت‌نام هر ترم، مطابق قوانین وزارت علوم و تحقیقات می‌باشد."),
    ("۵-۵", "داوطلب (موکل) موظف است پس از دریافت کد دانشجویی، جهت کسب اطلاع از برنامه‌ی کلاسی و امتحانات به صفحه‌ی شخصی و کانال مرتبط مراجعه نماید."),
    ("۵-۶", "داوطلب (موکل) جهت حضور در کلاس دانشگاه، روز پنجشنبه ☐  یا  جمعه ☐  را انتخاب نماید."),
    ("۵-۷", "داوطلب (موکل) متعهد گردید مبلغ قرارداد را مطابق شرایط مذکور در ماده‌ی سوم، بدون تأخیر و به‌طور کامل پرداخت نماید."),
    ("۵-۸", "داوطلب (موکل) موظف است با هدف افزایش معدل و اتمام واحدهای دریافتی در هر ترم، گروه پشتیبانی مشاور را همراهی نماید."),
    ("۵-۹", "داوطلب (موکل) از بدو ثبت‌نام تا پایان فارغ‌التحصیلی تابع قوانین وزارت علوم و دانشگاه می‌باشد."),
    ("۵-۱۰", "هزینه‌ی ایاب و ذهاب، رفت و آمد و اسکان در دوره‌ی دانشجویی بر عهده‌ی داوطلب می‌باشد."),
    ("۵-۱۱", "داوطلب (موکل) موظف است تا قبل از زمان تعیین‌شده در سایت سازمان سنجش، اصل مدارک یا کپی برابر اصل را تحویل مشاور نماید و در صورت اهمال یا قصور در انجام تعهد، مراتب ثبت‌نام به ترم بعد موکول شده و کلیه‌ی خسارات احتمالی به عهده‌ی متقاضی می‌باشد."),
    ("۵-۱۲", "حضور در امتحانات الزامی است."),
]
_UNI_CANCEL = [
    ("۶-۱", "به دلیل محدودیت در ظرفیت دانشگاهی و تعداد تعیین‌شده‌ی ثبت‌نام در هر ترم از طریق سازمان سنجش و قرارداد فی‌مابین مشاور (وکیل) و دانشگاه‌ها، در صورتی که متقاضی درخواست فسخ داشته باشد، مشمول یکی از بندهای ذیل می‌باشد:"),
    ("الف)", "پس از امضای قرارداد، ۳۰ درصد کل مبلغ قرارداد کسر و مابقی مسترد می‌گردد."),
    ("ب)", "پس از تحویل مدارک، ۵۰ درصد کل مبلغ قرارداد کسر و مابقی مسترد می‌گردد."),
    ("پ)", "پس از پیش‌ثبت‌نام در دانشگاه، امکان فسخ وجود نداشته و مبلغی مسترد نمی‌گردد."),
    ("ج)", "چنانچه داوطلب (موکل) نسبت به تعهدات مالی و پرداخت اقساط خود پس از یک ماه کوتاهی یا سهل‌انگاری نماید، مشاور (وکیل) نسبت به فسخ قرارداد به صورت یک‌طرفه اقدام می‌نماید و منجر به اخراج از دانشگاه محل تحصیل می‌گردد."),
]
_RESIDENCE = ("اقامتگاه قانونی طرفین قرارداد همان است که ابتدای این قرارداد ذکر گردیده است. هرگاه یکی از طرفین نشانی خود را در مدت "
              "قرارداد تغییر دهد، باید موضوع را به صورت کتبی حداکثر ظرف یک هفته به طرف مقابل اطلاع دهد. تا وقتی که نشانی جدید به طرف "
              "ابلاغ نشده باشد، کلیه‌ی نامه‌ها، اوراق و اظهارنامه‌ها به نشانی موجود در قرارداد سفارشی ارسال و یا با اخذ رسید حضوراً تحویل "
              "می‌گردد و تمامی آن‌ها ابلاغ‌شده تلقی خواهد شد.")
_SCHOOL_NOTES = [
    ("۴-۱", "موکل متعهد می‌گردد تمامی برنامه‌های مشاور را به نحو احسن طبق برنامه اجرا نماید."),
    ("۴-۲", "موکل متعهد می‌گردد بعد از بستن قرارداد و تحویل مدارک به مشاور جهت ثبت‌نام در مدرسه، با حضور خود جهت پیشبرد برنامه‌ی تحصیلی با مشاور همکاری لازم را انجام دهد."),
    ("۴-۳", "در صورت عدم پرداخت، در خصوص وصول بدهی باقی‌مانده از مراجع قانونی اقدام خواهد شد."),
    ("۴-۴", "بعد از تحویل مدارک، در صورت انصراف مبلغ ۵۰٪ کسر و الباقی عودت داده می‌شود."),
    ("۴-۵", "بعد از ثبت‌نام در سامانه‌ی آموزش و پرورش (سیدا)، سامانه‌ی فنی و حرفه‌ای و وزارت ارشاد، در صورت انصراف هیچ مبلغی عودت داده نمی‌شود."),
    ("۴-۶", _RESIDENCE),
    ("۴-۷", "حضور در امتحانات عمومی و مهارت الزامی است."),
    ("ضمناً:", "چنانچه داوطلب (موکل) نسبت به تعهدات مالی و پرداخت اقساط خود پس از یک ماه کوتاهی یا سهل‌انگاری نماید، مشاور (وکیل) نسبت به فسخ قرارداد به صورت یک‌طرفه اقدام می‌نماید و منجر به جلوگیری از ادامه‌ی تحصیل وی می‌گردد."),
]

CONTRACT_TITLES = {"دانشگاهی": "قرارداد خدمات مشاوره و کمک‌آموزشی (دانشگاهی)",
                   "ارشد": "قرارداد خدمات مشاوره و کمک‌آموزشی (کارشناسی ارشد)",
                   "دیپلم_و_مهارت": "قرارداد خدمات مشاوره و کمک‌آموزشی (دیپلم و مهارت)"}


C_SIZE = 12  # متن قرارداد (مثل نمونه‌ی موسسه)


def _cp(doc, parts, align=WD_ALIGN_PARAGRAPH.JUSTIFY, size=C_SIZE, after=2, line=1.1, before=0):
    """پاراگراف قرارداد: همه با B Nazanin و رنگ مشکی."""
    p = _para(doc, parts, align, size=size, after=after, line=line)
    p.paragraph_format.space_before = Pt(before)
    return p


def _clauses(doc, items, size=C_SIZE):
    """هر بند: شماره‌ی پررنگ و متن معمولی."""
    for num, text in items:
        _cp(doc, [(f"{num} ", True), (text, False)], size=size)


def _blank(doc, new_page=False):
    """D-106: یک «Enter» واقعی (پاراگراف خالی به اندازه‌ی یک خط متن)."""
    p = _cp(doc, [(" ", False)], size=10, after=0)
    p.paragraph_format.page_break_before = new_page
    return p


def _article(doc, text, new_page=False):
    """عنوان هر ماده: پررنگ، بدون رنگ و خط (مثل نمونه‌ی موسسه)؛ قبلش یک خط خالی (D-106)."""
    _blank(doc, new_page=new_page).paragraph_format.keep_with_next = True
    new_page = False  # شکست صفحه روی همان خط خالی است تا خط خالی بالای صفحه‌ی تازه بیاید
    # D-103: «تراز دوطرفه» = سمت راست در پاراگراف راست‌به‌چپ؛ RIGHT را Word در متن فارسی سمت چپ می‌برد
    p = _cp(doc, [(text, True)], WD_ALIGN_PARAGRAPH.JUSTIFY, size=14, after=2, before=0)
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.page_break_before = new_page
    return p


def _page_border(section):
    """قاب دورخط صفحه، دقیقاً همان قاب قراردادهای Word خود موسسه."""
    sectPr = section._sectPr
    old = sectPr.find(qn("w:pgBorders"))
    if old is not None:
        sectPr.remove(old)
    b = OxmlElement("w:pgBorders")
    b.set(qn("w:offsetFrom"), "page")
    for side, val in (("top", "thinThickSmallGap"), ("left", "thinThickSmallGap"), ("bottom", "thickThinSmallGap"), ("right", "thickThinSmallGap")):
        e = OxmlElement(f"w:{side}")
        e.set(qn("w:val"), val)
        e.set(qn("w:sz"), "24")
        e.set(qn("w:space"), "24")
        e.set(qn("w:color"), "auto")
        b.append(e)
    pgmar = sectPr.find(qn("w:pgMar"))
    (pgmar.addnext(b) if pgmar is not None else sectPr.append(b))


def _contract_header(section, meta: list):
    """سربرگ هر صفحه: لوگو وسط، زیرش «نام کارشناس / تاریخ / کد موسسه» در یک خط (بدون جدول)."""
    hdr = section.header
    hdr.is_linked_to_previous = False
    for p in hdr.paragraphs[1:]:
        p._p.getparent().remove(p._p)
    p = hdr.paragraphs[0]
    p.text = ""
    _rtl_paragraph(p, WD_ALIGN_PARAGRAPH.CENTER, after=2)
    if LOGO.is_file():
        p.add_run().add_picture(str(LOGO), width=Cm(2.0))
    p = hdr.add_paragraph()
    _rtl_paragraph(p, WD_ALIGN_PARAGRAPH.CENTER, after=0)
    for i, (label, value) in enumerate(meta):
        if i:
            _run(p, "          ", bold=True, size=11.5)
        _run(p, f"{label}: ", bold=True, size=11.5)
        _run(p, value or "—", bold=True, size=11.5)


def _float_stamp(run, path: Path, height_cm: float):
    """
    D-106: مهر شناور درست چسبیده به «مهر و امضا موسسه :» (سمت چپ همان عنوان، هم‌تراز با خطش)؛
    شناور است تا ارتفاع پاورقی و جای متن صفحه عوض نشود.
    """
    from lxml import etree
    inline = run.add_picture(str(path), height=Cm(height_cm))._inline
    ext = inline.find(qn("wp:extent"))
    cx, cy = int(ext.get("cx")), int(ext.get("cy"))
    docpr = inline.find(qn("wp:docPr"))
    docpr.set("name", "STAMP")
    WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
    a = etree.Element(f"{{{WP}}}anchor", {"distT": "0", "distB": "0", "distL": "0", "distR": "0", "simplePos": "0",
                                          "relativeHeight": "251659264", "behindDoc": "0", "locked": "0",
                                          "layoutInCell": "1", "allowOverlap": "1"})
    etree.SubElement(a, f"{{{WP}}}simplePos", {"x": "0", "y": "0"})
    ph = etree.SubElement(a, f"{{{WP}}}positionH", {"relativeFrom": "character"})
    etree.SubElement(ph, f"{{{WP}}}posOffset").text = str(-cx - int(Cm(0.1)))
    pv = etree.SubElement(a, f"{{{WP}}}positionV", {"relativeFrom": "line"})
    etree.SubElement(pv, f"{{{WP}}}posOffset").text = str(-cy // 2 - int(Cm(0.15)))
    etree.SubElement(a, f"{{{WP}}}extent", {"cx": str(cx), "cy": str(cy)})
    etree.SubElement(a, f"{{{WP}}}effectExtent", {"l": "0", "t": "0", "r": "0", "b": "0"})
    etree.SubElement(a, f"{{{WP}}}wrapNone")
    a.append(docpr)
    etree.SubElement(a, f"{{{WP}}}cNvGraphicFramePr")
    a.append(inline.find(qn("a:graphic")))
    inline.addprevious(a)
    inline.getparent().remove(inline)


def _contract_footer(section, stamp: Optional[Path] = None):
    """
    پایین هر صفحه فقط جای امضا، وسط‌چین: «مهر و امضا موسسه : [مهر]      امضا متقاضی :»؛ بعد از آن هیچ نوشته‌ای نیست.
    مهر دیجیتال (قرارداد غیرحضوری) درست چسبیده به «مهر و امضا موسسه :» می‌نشیند.
    """
    ftr = section.footer
    ftr.is_linked_to_previous = False
    for p in ftr.paragraphs[1:]:
        p._p.getparent().remove(p._p)
    for t in ftr.tables:
        t._tbl.getparent().remove(t._tbl)
    p = ftr.paragraphs[0]
    p.text = ""
    _rtl_paragraph(p, WD_ALIGN_PARAGRAPH.CENTER, after=0)
    p.paragraph_format.space_after = Pt(0)  # D-104: فاصله از لبه را footer_distance می‌دهد
    _run(p, "مهر و امضا موسسه : ", bold=True, size=C_SIZE)
    if stamp is not None and Path(stamp).is_file():
        _float_stamp(p.add_run(), Path(stamp), 1.9)
    _run(p, " " * 50, size=C_SIZE)
    _run(p, "امضا متقاضی :", bold=True, size=C_SIZE)


def _money_lines(doc, d: ContractData, v: dict):
    _article(doc, "ماده سوم – مبلغ قرارداد")
    B = True
    _cp(doc, [("مبلغ کل قرارداد: ", B), (f"{v['مبلغ_کل']} ریال", B), (f"  (معادل {v['مبلغ_کل_حروف']})", False)])
    if d.discount:  # D-23b
        _cp(doc, [("تخفیف ویژه مدیریت: ", B), (f"{v['تخفیف']} ریال", B),
                  ("     مبلغ پس از تخفیف: ", B), (f"{rial(d.total_amount - d.discount)} ریال", B)])
    parts = d.prepay_parts()
    if parts:  # D-189: پیش‌پرداخت در چند مرحله — جمع و جزئیات هر مرحله (مثل جدول برگه‌ی آخر)
        _cp(doc, [("مبلغ پیش پرداخت: ", B), (f"در مجموع {v['پیش_پرداخت']} ریال", B)])
        for t, a, dt, ref in parts:
            _cp(doc, [(f"{t}: ", B), ("به مبلغ ", False), (f"{a} ریال", B), ("     در تاریخ ", False), (dt or "—", B)]
                + ([("     با شناسه ", False), (ref, B)] if ref else []))
    else:
        _cp(doc, [("مبلغ پیش پرداخت: ", B), (f"{v['پیش_پرداخت']} ریال" if d.prepay_amount else "ندارد", B),
                  ("     تاریخ پیش پرداخت: ", B), (v["تاریخ_پیش_پرداخت"] or "—", B),
                  ("     شناسه: ", B), (v["شناسه"] or "—", B)])
    if d.installments:
        _cp(doc, [("تعداد اقساط: ", B), (v["تعداد_اقساط"], B), ("     مبلغ اقساط: ", B), (f"{v['مبلغ_قسط']} ریال", B),
                  ("     جمع کل اقساط: ", B), (f"{v['جمع_اقساط']} ریال", B)])
        _cp(doc, [("تاریخ اقساط: ", B), (f"از {v['اقساط_از']} تا {v['اقساط_تا']}", B), ("     استثنا: ", B), (v["استثنا"], False)])
    else:
        _cp(doc, [("اقساط: ", B), ("ندارد", B)])


def _parties(doc, d: ContractData, v: dict, school: bool):
    """طرفین در متن پیوسته (بدون جدول)؛ اطلاعات هویتی داوطلب پررنگ."""
    partner = "مدارس مورد تأیید وزارت آموزش و پرورش" if school else "دانشگاه‌های مورد تأیید وزارت علوم و تحقیقات"
    _cp(doc, [
        ("قرارداد ذیل مستنداً به اصل حاکمیت اراده و اصالة‌اللزوم قراردادها با لحاظ ماده ۱۰ قانون مدنی فی‌مابین متعاقدین این قرارداد، فی‌مابین ", False),
        (INSTITUTE["name"], True),
        (f" به شماره ثبت {v['شماره_ثبت']} به آدرس: {INSTITUTE['address']}، شماره تماس {fa(INSTITUTE['phone'])} "
         f"که پیرو قرارداد خود با {partner} حق ثبت‌نام و ارائه خدمات کمک‌آموزشی را دارد، به عنوان وکیل، و", False),
    ], after=3)
    B = True
    parts = [(f"{v['عنوان']}: ", False), (v["نام_کامل"], B), ("  فرزند: ", False), (v["نام_پدر"] or "—", B),
             ("  کد ملی: ", False), (v["کد_ملی"], B), ("  شماره تماس: ", False), (v["تلفن"] or "—", B)]
    if not school:
        parts += [("  صادره از: ", False), (v["صادره_از"] or "—", B), ("  رشته: ", False), (v["رشته"] or "—", B)]
    parts += [("  مقطع: ", False), (v["مقطع_قرارداد"] or ("مهارت / دیپلم" if school else "—"), B),
              ("  آدرس: ", False), (v["آدرس"] or "—", B), ("  کد پستی: ", False), (v["کد_پستی"] or "—", B),
              ("  به عنوان داوطلب (موکل)، که من‌بعد در این قرارداد «موکل» نامیده می‌شود، منعقد می‌گردد.", False)]
    _cp(doc, parts, after=3, line=1.1)


def _autofit_pages(doc, sec, chars_per_line_12pt: float = 92.0, line_ratio: float = 1.70, footer_cm: float = 0.0):
    """
    D-105: فاصله‌ی خطوط هوشمند. متن قرارداد با «ماده از صفحه‌ی تازه» چند تکه‌ی صفحه‌ای دارد؛
    برای هر تکه ارتفاع متن تخمین زده می‌شود و فاصله‌ی خطوط (و در صورت لزوم فاصله‌ی پاراگراف‌ها)
    طوری انتخاب می‌شود که صفحه پر شود ولی به صفحه‌ی بعد سرریز نکند.
    تخمین محافظه‌کارانه است (قلم نسخ هم‌اندازه یا کمی پهن‌تر از B Nazanin) تا هیچ‌وقت صفحه‌ی اضافه ساخته نشود.
    """
    import math
    width_cm = (sec.page_width - sec.left_margin - sec.right_margin) / 360000
    bottom = max(sec.bottom_margin / 360000, footer_cm + 0.25)  # پاورقی بلند (با مهر) حاشیه را بیشتر می‌کند
    usable = (sec.page_height / 360000 - sec.top_margin / 360000 - bottom) * 28.35 - 14  # pt، یک خط ایمنی
    cpl = chars_per_line_12pt * width_cm / 17.0
    segments, cur = [], []
    for p in doc.paragraphs:
        if p.paragraph_format.page_break_before and cur:
            segments.append(cur)
            cur = []
        cur.append(p)
    if cur:
        segments.append(cur)
    for seg in segments:
        text_h, gaps, items = 0.0, 0.0, []
        for p in seg:
            size = max((r.font.size.pt for r in p.runs if r.font.size), default=12)
            chars = sum(len(r.text) * (1.06 if r.bold else 1.0) for r in p.runs)
            lines = max(1, math.ceil(chars * size / 12 / cpl)) if chars else 1
            h = lines * line_ratio * size
            g = (p.paragraph_format.space_before or Pt(0)).pt + (p.paragraph_format.space_after or Pt(0)).pt
            text_h += h
            gaps += g
            items.append(p)
        if text_h + gaps > usable * 1.25:  # این تکه بیش از یک صفحه است: فاصله‌ی معمول
            factor = 1.1
        else:  # پر کردن صفحه؛ اگر کمی بیشتر از صفحه است، فشرده‌تر تا در همان صفحه بماند
            factor = max(0.95, min(1.55, (usable - gaps) / text_h * 0.97))
        extra = usable - gaps - text_h * factor  # اگر فاصله‌ی خطوط به سقف رسید، باقی میان پاراگراف‌ها
        per_gap = max(0.0, min(10.0, extra / max(1, len(items) - 1))) if text_h + gaps < usable else 0.0
        for p in items:
            p.paragraph_format.line_spacing = round(factor, 2)
            if per_gap and p is not items[-1]:
                p.paragraph_format.space_after = Pt((p.paragraph_format.space_after or Pt(0)).pt + per_gap * 0.9)



def build_contract(d: ContractData, stamp: Optional[Path] = None) -> Document:
    """
    D-101/D-102: قرارداد هر سه نوع مثل نمونه‌ی اصلاح‌شده‌ی خود موسسه:
    همه‌ی متن B Nazanin؛ سربرگ = لوگو وسط و زیرش «نام کارشناس، تاریخ، کد موسسه»؛ متن پیوسته و بدون جدول
    (فقط فیش اقساط جدول دارد)؛ اطلاعات هویتی پررنگ؛ پایین هر صفحه فقط «مهر و امضا موسسه / امضا متقاضی»
    و بعد از آن هیچ نوشته‌ای نیست. مهر دیجیتال (غیرحضوری) خودکار روی جای امضای موسسه.
    """
    v = d.values()
    school = d.contract_type == "دیپلم_و_مهارت"
    doc = _new_doc(top=4.1, bottom=2.7)  # سربرگ/پاورقی بلندتر (مثلاً با مهر) را Word خودش جا می‌دهد
    sec = doc.sections[0]
    sec.left_margin = sec.right_margin = Cm(2.0)
    sec.header_distance = Cm(1.3)  # D-103: لوگو به سقف برگه نچسبد
    sec.footer_distance = Cm(1.5)  # D-104: امضاها کمی بالاتر از قاب پایین برگه
    _page_border(sec)
    _contract_header(sec, [("نام کارشناس", v["کارشناس"]), ("تاریخ", v["تاریخ_قرارداد"]), ("کد موسسه", fa(d.institute_code) or v["شماره_قرارداد"])])
    _contract_footer(sec, stamp)
    _blank(doc)  # D-106: یک خط خالی قبل و بعد از «بسم الله»
    _cp(doc, [("بسم الله الرحمن الرحیم", True)], WD_ALIGN_PARAGRAPH.CENTER, size=15, after=0)
    _blank(doc)
    _parties(doc, d, v, school)

    goal = v["مقطع_قرارداد"] or ("مهارت / دیپلم" if school else "")
    _article(doc, "ماده اول – موضوع قرارداد")
    if school:
        _cp(doc, [("ارائه مشاوره و راهنمایی‌های لازم از سوی مشاور (طرف اول) و کمک‌های پشتیبان آموزشی، برگزاری دوره‌های کوتاه‌مدت و "
                   "بلندمدت، جزوات و خدمات آموزشی آنلاین و حضوری مطابق با ماده ۵ این قرارداد به داوطلب (موکل) به منظور آمادگی جهت گرفتن: ", False),
                  (goal, True), (" مورد تأیید آموزش و پرورش، به نحو مطلوب هدایت و تا پایان آخرین ترم، داوطلب (موکل) را همراهی نماید.", False)])
        _article(doc, "ماده دوم – مدت قرارداد")
        _clauses(doc, [("۲-۱", "از تاریخ ورود و ثبت‌نام در مدرسه لغایت اتمام امتحانات در مدرسه، مورد تأیید وزارت آموزش و پرورش می‌باشد.")])
    else:
        _cp(doc, [("ارائه مشاوره و راهنمایی‌های لازم از سوی مشاور (طرف اول) و کمک‌های پشتیبان آموزشی، برگزاری دوره‌های کوتاه‌مدت و "
                   "بلندمدت، جزوات و خدمات آموزشی آنلاین مطابق با ماده ۵ این قرارداد به داوطلب (موکل) به منظور آمادگی، جهت گرفتن ", False),
                  (goal, True), (" طرف دوم برای ورود به دانشگاه مورد تأیید وزارت علوم و تحقیقات (سراسری، آزاد، علمی‌کاربردی، غیرانتفاعی، "
                                  "پیام نور، بین‌الملل و ...) در مقاطع، به نحو مطلوب هدایت و تا پایان آخرین ترم، داوطلب (موکل) را همراهی نماید.", False)])
        _article(doc, "ماده دوم – مدت قرارداد")
        _cp(doc, [("از تاریخ ", False), ("قبولی سنجش و ورود به دانشگاه", True), (" الی ", False), ("اتمام دوره تحصیلی", True),
                  (" مورد تأیید وزارت علوم و تحقیقات می‌باشد.", False)])

    _money_lines(doc, d, v)
    if school:
        _clauses(doc, [("تبصره:", "شهریه ثبت‌نام در مدرسه به عهده‌ی داوطلب بوده و مطابق قوانین و مصوبات وزارت آموزش و پرورش می‌باشد."),
                       ("تبصره:", "در صورت تغییر تعرفه در آموزش و پرورش، به مبلغ قرارداد اضافه می‌گردد.")])
        _article(doc, "ماده چهارم – تعهدات و شرایط", new_page=True)
        _clauses(doc, _SCHOOL_NOTES)
    else:
        _clauses(doc, [("تبصره:", "شهریه ثبت‌نام دانشگاه به عهده‌ی داوطلب (موکل) بوده و مطابق قوانین و مصوبات وزارت علوم و تحقیقات می‌باشد.")])
        _article(doc, "ماده چهارم – تعهدات مشاور (وکیل)", new_page=True)
        _clauses(doc, _UNI_OBLIGATIONS)
        _article(doc, "ماده پنجم – تعهدات داوطلب (موکل)", new_page=True)
        _clauses(doc, _UNI_DUTIES)
        _article(doc, "ماده ششم – شرایط فسخ", new_page=True)
        _clauses(doc, _UNI_CANCEL)
        if d.contract_type == "ارشد":
            _clauses(doc, [("تبصره ۱:", "اگر داوطلب در امتحان کنکور قبول نشد و درخواست فسخ داشت، ۲۰ درصد از مبلغ پرداختی کسر و الباقی مسترد می‌گردد."),
                           ("تبصره ۲:", "ملاک زمان فسخ، اطلاع کتبی داوطلب (موکل) به طرف اول می‌باشد.")])
        else:
            _clauses(doc, [("تبصره:", "ملاک زمان فسخ، اطلاع کتبی داوطلب (موکل) به طرف اول می‌باشد.")])
        _article(doc, "ماده هفتم – حل و فصل اختلافات")
        _clauses(doc, [("۷-۱", "در صورت بروز هرگونه اختلاف احتمالی ناشی از این قرارداد، مرجع حل اختلاف داور مرضی‌الطرفین می‌باشد که رأی این داور برای طرفین لازم‌الاجرا و لازم‌الاتباع می‌باشد.")])
        _article(doc, "ماده هشتم – اقامتگاه قانونی طرفین")
        _clauses(doc, [("۸-۱", _RESIDENCE)])
        _cp(doc, "این قرارداد در ۸ ماده و ۶ تبصره و ۲ نسخه تهیه و تنظیم و به امضای طرفین رسیده و بین آن‌ها مبادله گردیده است و کلیه نسخه‌های آن اعتبار واحد دارند.", before=4)
    _cp(doc, [("توضیحات: ", True), ("شماره موسسه جهت انجام امور اداری: ", False), (fa(INSTITUTE["admin_phone"]), True),
              ("، ایتا، تلگرام، سروش، واتساپ" if school else "، ایتا، تلگرام، واتساپ", False)])
    _autofit_pages(doc, sec, footer_cm=1.5 + 0.75)  # مهر شناور است و پاورقی را بلند نمی‌کند
    add_installment_slip(doc, d, stamp)
    return doc


def add_installment_slip(doc: Document, d: ContractData, stamp: Optional[Path] = None) -> None:
    """D-28، D-89: فیش اقساط به سبک فیش بانکی، در صفحه‌ی جدا با سربرگ و جای امضای خودش."""
    v = d.values()
    sec = doc.add_section(WD_SECTION.NEW_PAGE)
    # فیش همان اندازه‌ها و طراحی قبلی را دارد (مستقل از حاشیه‌های متن قرارداد)
    sec.top_margin, sec.bottom_margin = Cm(3.6), Cm(4.1)
    sec.left_margin = sec.right_margin = Cm(1.7)
    sec.header_distance, sec.footer_distance = Cm(0.8), Cm(0.7)
    _header(sec, "فیش اقساط قرارداد", [("شماره‌ی قرارداد", v["شماره_قرارداد"]), ("تاریخ قرارداد", v["تاریخ_قرارداد"]), ("شناسه‌ی پرداخت", v["شناسه"])])
    _footer_signatures(sec, [("امضای داوطلب (موکل)", "person"), ("مسئول مالی", "finance"), ("مهر و امضای موسسه", "institute")], stamp, info=False)
    _kv_table(doc, [("نام داوطلب", f"{v['عنوان']} {v['نام_کامل']}", True), ("کد ملی", v["کد_ملی"]),
                    ("مقطع", v["مقطع_قرارداد"]), ("تلفن", v["تلفن"])], cols=2, label_w=2.6)
    _gap(doc, 4)
    # نوار خلاصه‌ی مالی
    summary = [("مبلغ کل قرارداد", f"{v['مبلغ_کل']} ریال")]
    if d.discount:
        summary.append(("تخفیف مدیریت", f"{v['تخفیف']} ریال"))
    summary += [("پیش‌پرداخت", f"{rial(d.prepay_amount)} ریال" if d.prepay_amount else "ندارد"),
                ("جمع اقساط", f"{v['جمع_اقساط']} ریال"), ("تعداد اقساط", f"{v['تعداد_اقساط']} قسط")]
    t = doc.add_table(rows=2, cols=len(summary))
    _rtl_table(t, [17.6 / len(summary)] * len(summary))
    _borders(t, color=BLUE, size=8, inside=False)
    for i, (label, value) in enumerate(summary):
        top, bottom = t.rows[0].cells[i], t.rows[1].cells[i]
        _shade(top, BLUE)
        _shade(bottom, BLUE_LIGHT)
        _cell_para(top, [(label, True)], WD_ALIGN_PARAGRAPH.CENTER, size=9, color="FFFFFF")
        _cell_para(bottom, [(value, True)], WD_ALIGN_PARAGRAPH.CENTER, size=10.5, color="1E2A33")
        _valign(top)
        _valign(bottom)
    _row_height(t.rows[0], 0.6)
    _row_height(t.rows[1], 0.85)
    _gap(doc, 6)
    # جدول اقساط
    header = ["ردیف", "نوع", "تاریخ سررسید", "مبلغ (ریال)", "توضیح", "تاریخ پرداخت", "امضای دریافت"]
    widths = [1.2, 2.5, 2.5, 3.2, 3.4, 2.4, 2.4]
    t = doc.add_table(rows=1, cols=len(header))
    _rtl_table(t, widths)
    _borders(t, color=LINE)
    for i, h in enumerate(header):
        c = t.rows[0].cells[i]
        _shade(c, BLUE)
        _cell_para(c, [(h, True)], WD_ALIGN_PARAGRAPH.CENTER, size=9.5, color="FFFFFF")
        _valign(c)
    _row_height(t.rows[0], 0.75)
    for n, r in enumerate(d.rows):
        cells = t.add_row().cells
        exc = r["is_exception"]
        fill = YELLOW if exc else (GRAY if n % 2 else "FFFFFF")
        vals = ["—" if r["kind"] == "prepay" else fa(r["seq"]), (r.get("title") or "پیش‌پرداخت") if r["kind"] == "prepay" else "قسط",
                fa(r["due_date"]), rial(r["amount"]), "، ".join(r.get("labels") or []), "", ""]
        for i, val in enumerate(vals):
            _shade(cells[i], fill)
            _cell_para(cells[i], [(val, exc or r["kind"] == "prepay")], WD_ALIGN_PARAGRAPH.CENTER, size=9.5)
            _valign(cells[i])
        _row_height(t.rows[-1], 0.62)
    cells = t.add_row().cells
    total = sum(r["amount"] for r in d.rows)
    for i in range(len(header)):
        _shade(cells[i], BLUE_LIGHT)
    _cell_para(cells[1], [("جمع کل", True)], WD_ALIGN_PARAGRAPH.CENTER, size=10, color=BLUE)
    _cell_para(cells[3], [(rial(total), True)], WD_ALIGN_PARAGRAPH.CENTER, size=10, color=BLUE)
    _row_height(t.rows[-1], 0.7)
    for fee in d.separate_fees or []:  # D-119
        _para(doc, f"{fee.get('title') or 'هزینه سنجش'} (جدا از مبلغ قرارداد و اقساط): {rial(fee.get('amount') or 0)} ریال · تاریخ پرداخت {fa(fee.get('date') or '')}",
              WD_ALIGN_PARAGRAPH.RIGHT, size=9.5, color="1E2A33", after=0)
    _para(doc, "ردیف‌های زرد مبلغ یا تاریخ متفاوت با قسط عادی هستند. هر قسط تا روز سررسید پرداخت شود؛ تأخیر بیش از یک ماه طبق بند فسخ قرارداد است. لطفاً هنگام هر پرداخت، شناسه‌ی پرداخت را درج کنید.",
          WD_ALIGN_PARAGRAPH.RIGHT, size=8.5, color="5F6B76", after=0)


# ---------------------------------------------------------------- فرم ثبت‌نام (D-15، D-16، D-89)

QUOTAS = ["آزاد", "خانواده‌ی شهدا", "جانبازان ۲۵٪ و بالاتر", "فرزند جانباز ۲۵٪ و بالاتر", "همسر جانباز ۲۵٪ و بالاتر",
          "آزادگان", "فرزند آزاده", "همسر آزاده", "فرزند شهید و مفقودالاثر", "رزمنده‌ی داوطلب بسیجی",
          "رزمنده‌ی وزارت جهاد کشاورزی", "رزمنده‌ی ستاد کل نیروهای مسلح", "جانبازان کمتر از ۲۵٪",
          "فرزند جانبازان کمتر از ۲۵٪", "همسر جانبازان کمتر از ۲۵٪", "فرزند رزمنده‌ی داوطلب بسیجی",
          "فرزند رزمنده‌ی وزارت جهاد کشاورزی", "فرزند رزمنده‌ی ستاد کل", "همسر رزمنده‌ی داوطلب بسیجی",
          "همسر رزمنده‌ی وزارت جهاد کشاورزی", "همسر رزمنده‌ی ستاد کل"]
DIPLOMA_FIELDS = ["ریاضی فیزیک", "علوم تجربی", "علوم انسانی", "فنی و حرفه‌ای / کار و دانش", "علوم و معارف اسلامی"]
EDU_GROUPS = ["صنعت", "کشاورزی", "مدیریت و خدمات اجتماعی", "فرهنگ و هنر"]


def _opts(options, chosen) -> str:
    chosen = chosen or ""
    return "    ".join(f"{'●' if o == chosen else '○'} {o}" for o in options)


def _section_table(doc, title, rows, photo: Optional[Path] = None):
    """یک بخش فرم: نوار عنوان آبی + ردیف‌های «شماره. عنوان | مقدار»؛ rows = [[(label, value), ...], ...]."""
    cols = max(len(r) for r in rows)
    t = doc.add_table(rows=1, cols=cols * 2)
    total = 17.6
    lw = 3.0
    vw = total / cols - lw
    _rtl_table(t, [lw, vw] * cols)
    _borders(t, color=LINE)
    head = t.rows[0].cells[0].merge(t.rows[0].cells[-1])
    _shade(head, BLUE)
    _cell_para(head, [(title, True)], WD_ALIGN_PARAGRAPH.RIGHT, size=10.5, color="FFFFFF")
    _row_height(t.rows[0], 0.65)
    for row in rows:
        cells = t.add_row().cells
        if len(row) < cols:  # یک فیلد پهن در کل ردیف
            label, value = row[0]
            lc = cells[0]
            vc = cells[1].merge(cells[-1])
            _shade(lc, BLUE_LIGHT)
            _cell_para(lc, [(label, True)], size=9, color=BLUE)
            _cell_para(vc, value, size=9.5)
            _valign(lc)
            _valign(vc)
        else:
            for i, (label, value) in enumerate(row):
                lc, vc = cells[i * 2], cells[i * 2 + 1]
                _shade(lc, BLUE_LIGHT)
                _cell_para(lc, [(label, True)], size=9, color=BLUE)
                _cell_para(vc, value, size=9.5)
                _valign(lc)
                _valign(vc)
        _row_height(t.rows[-1], 0.55)
    _gap(doc, 3)
    return t


def build_registration_form(person: dict, case: dict, photo: Optional[Path] = None) -> Document:
    """فرم ثبت‌نام داوطلب، هم‌شکل «تقاضانامه»‌ی سنجش: بخش‌های شماره‌دار، گزینه‌های ○/●، جای عکس و امضا."""
    g = lambda k: fa(person.get(k)) if person.get(k) not in (None, "") else ""
    edu = person.get("education_info") or {}
    e = lambda k: fa(edu.get(k)) if edu.get(k) not in (None, "") else ""
    doc = _new_doc(top=3.5, bottom=3.4)
    sec = doc.sections[0]
    _header(sec, "فرم ثبت‌نام داوطلب", [("کد موسسه", fa(case.get("code") or "—")), ("تاریخ", fa(case.get("date", ""))), ("کارشناس", case.get("advisor_name", ""))])
    _footer_signatures(sec, [("امضا و اثر انگشت داوطلب", "person"), ("کارشناس ثبت‌نام", "advisor"), ("مهر و امضای موسسه", "institute")],
                       case.get("stamp"), note="بخش‌های خالی در ثبت‌نام رد شده‌اند (D-16)")

    # نوار بالا: مشخصات پرونده + جای عکس
    t = doc.add_table(rows=1, cols=2)
    _rtl_table(t, [14.4, 3.2])
    _borders(t, inside=False, outer=False)
    info, pic = t.rows[0].cells
    inner = info.add_table(rows=2, cols=4)
    _rtl_table(inner, [2.4, 4.6, 2.4, 4.6])
    _borders(inner, color=LINE)
    pairs = [("مقطع", case.get("level_label", "")), ("نظام", case.get("education_system") if case.get("education_system") not in (None, "ندارد") else "—"),
             ("ورودی", fa(case.get("entry", "")) or "—"), ("موسسه / نمایندگی", case.get("agency", "موسسه"))]
    for i, (label, value) in enumerate(pairs):
        r, c = divmod(i, 2)
        _shade(inner.rows[r].cells[c * 2], BLUE_LIGHT)
        _cell_para(inner.rows[r].cells[c * 2], [(label, True)], size=9.5, color=BLUE)
        _cell_para(inner.rows[r].cells[c * 2 + 1], [(value, True)], size=10.5)
        _row_height(inner.rows[r], 0.75)
    _cell_para(info, "", size=4, first=False)
    _cell_para(info, [("کد موسسه: ", True), (fa(case.get("code") or "—"), True)], WD_ALIGN_PARAGRAPH.RIGHT, size=13, color=BLUE, first=False)
    _cell_borders(pic, top=f"{LINE}:8", bottom=f"{LINE}:8", left=f"{LINE}:8", right=f"{LINE}:8")
    _valign(pic)
    placed = False
    if photo is not None and photo.is_file():
        p = pic.paragraphs[0]
        _rtl_paragraph(p, WD_ALIGN_PARAGRAPH.CENTER, after=0)
        try:
            p.add_run().add_picture(str(photo), width=Cm(2.8))
            placed = True
        except Exception:  # فایل عکس خراب/ناشناخته — جای خالی عکس بماند
            placed = False
    if not placed:
        _cell_para(pic, "محل الصاق", WD_ALIGN_PARAGRAPH.CENTER, size=9, color="5F6B76")
        _cell_para(pic, "عکس ۴×۳", WD_ALIGN_PARAGRAPH.CENTER, size=9, color="5F6B76", first=False)
    _row_height(t.rows[0], 3.3)
    _gap(doc, 3)

    series = g("id_series")
    _section_table(doc, "۱. مشخصات هویتی", [
        [("۱. نام", g("first_name")), ("۲. نام خانوادگی", g("last_name"))],
        [("۳. نام پدر", g("father_name")), ("۴. جنسیت", _opts(["مرد", "زن"], person.get("gender")))],
        [("۵. کد ملی", g("national_id")), ("۶. شماره شناسنامه", g("id_number"))],
        [("۷. سری و سریال", series), ("۸. صادره از", g("issued_from"))],
        [("۹. تاریخ تولد", g("birth_date")), ("۱۰. دین", _opts(["اسلام", "مسیحی", "کلیمی", "زرتشتی"], person.get("religion")))],
    ])
    _section_table(doc, "۲. سهمیه و نظام وظیفه", [
        [("۱۱. سهمیه", _opts(QUOTAS[:6], person.get("quota")) if person.get("quota") in QUOTAS[:6] or not person.get("quota") else f"● {person.get('quota')}")],
        [("۱۲. مدت حضور در جبهه (ماه)", g("quota_months")), ("۱۳. کد پیگیری سهمیه", g("quota_tracking_code"))],
        [("۱۴. کد نظام وظیفه", g("military_service_code")), ("۱۵. معلولیت", "، ".join(person.get("disabilities") or []) or "ندارد")],
        [("۱۶. تابعیت خارجی", g("foreign_nationality") or "ندارد"), ("۱۷. گذرنامه / کارت اقامت", g("passport_no") or g("residence_card_no"))],
    ])
    # D-204: سوابق تحصیلی = مدرک(های) لازم برای همین مقطع (دیپلم/مهارت ← سیکل، کاردانی ← دیپلم، …)
    from . import edu_engine as ee
    n = [17]

    def num(label):
        n[0] += 1
        return f"{fa(n[0])}. {label}"

    def dv(deg, f):
        x = ee.value(edu, deg, f)
        return fa(x) if x else ""

    rows = []
    for deg in case.get("degrees") or ["diploma"]:
        name = ee.DEGREES[deg][0]
        if deg == "diploma":
            rows += [[(num("رشته‌ی دیپلم"), _opts(DIPLOMA_FIELDS, edu.get("diploma_field")))],
                     [(num("تاریخ اخذ دیپلم"), e("diploma_date")), (num("معدل کل دیپلم"), e("gpa"))],
                     [(num("نظام آموزشی دیپلم"), _opts(["نظام جدید (۶-۳-۳)", "سایر نظام‌ها"], edu.get("diploma_system"))), (num("کد دیپلم"), e("diploma_code"))],
                     [(num("محل اخذ دیپلم"), dv(deg, "place"))]]
            continue
        if deg == "bsc":
            rows.append([(num("کارشناسی"), _opts(["پیوسته", "ناپیوسته"], ee.value(edu, "bsc", "type")))])
        if deg != "sikl":
            rows.append([(num(f"رشته‌ی {name}"), dv(deg, "major"))] + ([(num("کد و عنوان مدرک"), dv(deg, "code"))] if deg == "kardani" else []))
        rows += [[(num(f"تاریخ اخذ {name}"), dv(deg, "date")), (num(f"معدل {name}"), dv(deg, "gpa"))],
                 [(num(f"محل اخذ {name}"), dv(deg, "place"))]]
    rows += [
        [(num("وضعیت اشتغال"), _opts(["آزاد", "شاغل"], edu.get("employment"))), (num("کد اشتغال"), e("employment_code"))],
        [(num("گروه آموزشی"), _opts(EDU_GROUPS, edu.get("edu_group")))],
        [(num("رشته‌های انتخابی"), "   ".join(f"{fa(i)}) {x}" for i, x in enumerate(edu.get("priorities") or [], start=1) if x))],
    ]
    _section_table(doc, "۳. سوابق تحصیلی و انتخاب رشته", rows)
    _section_table(doc, "۴. تماس و نشانی", [
        [(num("تلفن همراه"), g("phone_mobile")), (num("تلفن ثابت"), g("phone_landline"))],
        [(num("استان"), g("province")), (num("شهر"), g("city"))],
        [(num("کد پستی"), g("postal_code")), (num("ایمیل"), g("email"))],
        [(num("نشانی کامل"), g("address"))],
    ])
    _para(doc, "اینجانب صحت تمامی اطلاعات بالا را تأیید می‌کنم و مسئولیت هرگونه مغایرت با مدارک ارائه‌شده به عهده‌ی اینجانب است.",
          WD_ALIGN_PARAGRAPH.RIGHT, size=10, after=0)
    return doc


COMMITMENT_DOCS = (
    "کپی مدارک شناسایی تمام صفحات (شناسنامه و کارت ملی)",
    "کپی کارت پایان خدمت یا معافیت تحصیلی",
    "یک عدد عکس ۴*۳ به همراه فایل دیجیتالی عکس ۴*۳",
    "آخرین مدرک تحصیلی (سیکل، یا، دیپلم، یا، کاردانی، یا، کارشناسی)",
    "ریزنمرات آخرین مدرک تحصیلی",
    "برای متقاضیان مقطع دیپلم ارائه (کپی و اسکن) کارت ملی و شناسنامه پدر و مادر متقاضی الزامی میباشد",
)


def _start_align(p):
    """تراز «شروع» (در پاراگراف راست‌به‌چپ = راست) — بدون jc؛ jc=left/right در Word راست‌به‌چپ برعکس دیده می‌شود."""
    pPr = p._p.get_or_add_pPr()
    jc = pPr.find(qn("w:jc"))
    if jc is not None:
        pPr.remove(jc)
    return p


def build_commitment(person: dict, info: dict) -> Document:
    """D-201: «تعهد نامه» مدارک — متن همان فرم موسسه، جاهای خالی از پرونده و تاریخ همان روز؛ خانه‌ی بی‌مقدار نقطه‌چین می‌ماند.
    چیدمان (تراز و فاصله‌ها) دقیقاً مثل نمونه‌ی اصلاح‌شده‌ی موسسه (۱۴۰۵/۰۹/۱۸)."""
    blank = "................"
    g = lambda k: fa(person.get(k)) if person.get(k) not in (None, "") else blank
    name = " ".join(x for x in (person.get("first_name"), person.get("last_name")) if x) or blank
    doc = _new_doc(top=3.5, bottom=3.4)
    sec = doc.sections[0]
    _header(sec, "تعهد نامه", [("کد موسسه", fa(info.get("code") or "—")), ("تاریخ تکمیل فرم", fa(info.get("date", "")))])
    _footer_signatures(sec, [("امضاء و اثر انگشت", "person")], info=False)
    _gap(doc, 6)
    _start_align(_para(doc, [("تاریخ تکمیل فرم: ", True), (fa(info.get("date", "")), False)], size=11, after=8))
    title = _para(doc, [("تعهد نامه", True)], WD_ALIGN_PARAGRAPH.CENTER, size=15, after=0, color=BLUE)
    title._p.pPr.find(qn("w:spacing")).attrib.pop(qn("w:after"), None)  # مثل نمونه: بدون فاصله‌ی بعد
    _para(doc, [("اینجانب ", False), (name, True), (" به شماره ملی ", False), (g("national_id"), True),
                (" و شماره شناسنامه ", False), (g("id_number"), True), (" فرزند ", False), (g("father_name"), True),
                (" محل صدور شناسنامه ", False), (g("issued_from"), True), (" متولد ", False), (g("birth_date"), True),
                (" متقاضی ثبت نام بر اساس سوابق تحصیلی در رشته ", False), (info.get("major") or blank, True),
                (" می باشم و بدین وسیله متعهد می گردم:", False)], size=12, after=8, line=1.6)
    _para(doc, "ثبت نام اینجانب تا زمان تأیید نهایی از سوی سازمان سنجش آموزش کشور به صورت موقت بوده و در صورت عدم تأیید "
               "توسط آن سازمان هیچگونه اعتراضی به موسسه دانشیار برای ثبت نام و ادامه تحصیل نداشته و تابع مقررات "
               "سنجش و وزارت علوم میباشم.", size=12, after=8, line=1.6)
    _start_align(_para(doc, [("ارائه مدارک به عهده اینجانب میباشد و موارد زیر در صورت عدم ارائه جز نقص پرونده میباشد :", True)],
                       size=12, after=6, line=1.5))
    _start_align(_para(doc, "", size=12, after=6, line=1.5))  # یک سطر خالی (مثل نمونه)
    _para(doc, [("!!!ارائه اسکن و ارائه کپی همه مدارک درج شده زیر به موسسه دانشیار الزامی میباشد!!!", True)],
          WD_ALIGN_PARAGRAPH.CENTER, size=12, after=8, color="C0392B", line=1.5)
    _para(doc, "", WD_ALIGN_PARAGRAPH.CENTER, size=12, after=8, line=1.5)  # یک سطر خالی (مثل نمونه)
    for i, item in enumerate(COMMITMENT_DOCS, start=1):
        _start_align(_para(doc, [(f"{fa(i)}. ", True), (item, False)], size=12, after=4, line=1.5))
    return doc


# ---------------------------------------------------------------- قالب Word خود موسسه

_PH = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")


def _fill_paragraph(p, values: dict) -> None:
    full = "".join(r.text for r in p.runs)
    if "{{" not in full:
        return
    new = _PH.sub(lambda m: str(values.get(m.group(1).replace(" ", "_"), m.group(0))), full)
    if new == full:
        return
    # متن جدید در اولین run (با همان قالب‌بندی) و بقیه خالی؛ چون Word جای‌نگهدار را
    # معمولاً بین چند run می‌شکند.
    # run های تصویر (مثل جای مهر) دست نمی‌خورند
    runs = [r for r in p.runs if next(r._r.iter(qn("w:drawing")), None) is None]
    runs[0].text = new
    for r in runs[1:]:
        r.text = ""


def fill_template(path: Path, values: dict, slip_for: Optional[ContractData] = None, stamp: Optional[Path] = None) -> Document:
    doc = Document(str(path))
    paras = list(doc.paragraphs)
    for t in doc.tables:
        for row in t.rows:
            for cell in row.cells:
                paras.extend(cell.paragraphs)
    for sec in doc.sections:
        paras.extend(sec.header.paragraphs)
        paras.extend(sec.footer.paragraphs)
    for p in paras:
        _fill_paragraph(p, values)
    _place_template_stamp(doc, stamp)
    if slip_for is not None:
        add_installment_slip(doc, slip_for, stamp)
    return doc


def _place_template_stamp(doc: Document, stamp: Optional[Path]) -> None:
    """
    D-100: جای مهر و امضای موسسه در قالب (تصویرهای «STAMP») — همان جا و اندازه‌ی نمونه‌ی خود موسسه.
    با مهر (قرارداد غیرحضوری / بعد از تأییدها): تصویر مهر از تنظیمات جایش می‌نشیند (نسبت طول و عرض حفظ می‌شود)؛
    بدون مهر: جای خالی برای امضای دستی می‌ماند.
    """
    drawings = [d for d in doc.element.iter(qn("w:drawing"))
                if any(dp.get("name") == "STAMP" for dp in d.iter(qn("wp:docPr")))]
    if not drawings:
        return
    if stamp is None or not Path(stamp).is_file():
        for d in drawings:
            d.getparent().remove(d)
        return
    data = Path(stamp).read_bytes()
    ratio = 1.29
    try:
        from PIL import Image
        import io as _io
        im = Image.open(_io.BytesIO(data))
        ratio = im.width / im.height
    except Exception:
        pass
    done = set()
    for d in drawings:
        for blip in d.iter(qn("a:blip")):
            rid = blip.get(qn("r:embed"))
            if rid not in done:
                doc.part.related_parts[rid]._blob = data
                done.add(rid)
        for tag in ("wp:extent", "a:ext"):
            for e in d.iter(qn(tag)):
                if e.get("cy"):
                    e.set("cx", str(int(int(e.get("cy")) * ratio)))


TEMPLATE_FILES = {
    "دانشگاهی": "قرارداد دانشگاهی.docx",
    "ارشد": "قرارداد ارشد.docx",
    "دیپلم_و_مهارت": "قرارداد دیپلم و مهارت.docx",
    "فرم": "فرم ثبت نام.docx",
}


# ---------------------------------------------------------------- خودآزمایی

def body_text(doc: Document) -> str:
    """متن بدنه + همه‌ی جدول‌ها (برای تست و جستجو)."""
    parts = []
    for block in doc.element.body.iter():
        if block.tag == qn("w:t") and block.text:
            parts.append(block.text)
        elif block.tag == qn("w:p"):
            parts.append("\n")
    return "".join(parts)


def header_text(doc: Document) -> str:
    paras = [p.text for s in doc.sections for p in s.header.paragraphs]
    return "\n".join(paras + [c.text for s in doc.sections for t in s.header.tables for r in t.rows for c in r.cells])


def _selftest() -> None:
    import tempfile

    assert num_to_words(45_000_000) == "چهل و پنج میلیون", num_to_words(45_000_000)
    assert num_to_words(750_000_000) == "هفتصد و پنجاه میلیون"
    assert num_to_words(1_250_500) == "یک میلیون و دویست و پنجاه هزار و پانصد"
    assert toman_words(450_000_000) == "چهل و پنج میلیون تومان"
    rows = [{"seq": 0, "kind": "prepay", "due_date": "1405/06/04", "amount": 50_000_000, "is_exception": False},
            *[{"seq": i, "kind": "installment", "due_date": f"1405/{6 + i:02d}/04", "amount": 50_000_000, "is_exception": False} for i in range(1, 4)],
            {"seq": 4, "kind": "installment", "due_date": "1405/10/04", "amount": 20_000_000, "is_exception": True, "labels": ["مبلغ کمتر"]}]
    stamp_dir = Path(tempfile.mkdtemp())
    stamp = stamp_dir / "stamp.png"
    from PIL import Image
    Image.new("RGBA", (120, 90), (0, 0, 200, 120)).save(stamp)
    for ct, goal in (("دانشگاهی", "کاردانی، کارشناسی"), ("ارشد", "کارشناسی ارشد"), ("دیپلم_و_مهارت", "مهارت / دیپلم")):
        d = ContractData(ct, "011/05/01/1405", "1405/06/03", "زهرا کارشناس", "آقای", "علی نمونه", "محمود", "0012345678",
                         "09120000000", "تهران", "برق", goal, "تهران، خیابان آزادی", "1234567890", 220_000_000, 0, 50_000_000,
                         "1405/06/04", "6298", 50_000_000, rows)
        doc = build_contract(d)
        text = body_text(doc)
        assert "علی نمونه" in text and "تخفیف" not in text.split("فیش")[0], ct  # D-23b
        assert "۰۱۱/۰۵/۰۱/۱۴۰۵" in header_text(doc) and "بیست و دو میلیون تومان" in text
        assert len(doc.sections) == 2 and LOGO.is_file(), "سربرگ قرارداد + بخش جدای فیش"
        slip = doc.tables[-1]
        assert "۲۰٬۰۰۰٬۰۰۰" in slip.rows[5].cells[3].text and "۲۲۰٬۰۰۰٬۰۰۰" in slip.rows[-1].cells[3].text
        foot = doc.sections[0].footer
        assert not doc.sections[0].footer.tables and not [t for t in doc.tables[:-3]], "D-102: جز فیش، جدولی نیست"
        assert "مهر و امضا موسسه" in foot.paragraphs[0].text and "امضا متقاضی" in foot.paragraphs[0].text and len(foot.paragraphs) == 1 and not foot._element.xpath(".//pic:pic")
        doc = build_contract(d, stamp=stamp)
        assert doc.sections[0].footer._element.xpath(".//pic:pic"), "مهر خودکار در پاورقی"
        doc.save(Path(tempfile.mkdtemp()) / "c.docx")
    d.discount = 10_000_000
    assert "تخفیف ویژه" in body_text(build_contract(d))

    # قالب خود موسسه با جای‌نگهدار شکسته بین چند run
    tpl = Document()
    p = tpl.add_paragraph()
    for part in ("نام: {{ نام", "_کامل }} شماره {{شماره_قرارداد}} {{نامعلوم}}"):
        p.add_run(part)
    path = Path(tempfile.mkdtemp()) / "t.docx"
    tpl.save(path)
    filled = fill_template(path, d.values())
    assert filled.paragraphs[0].text == "نام: علی نمونه شماره ۰۱۱/۰۵/۰۱/۱۴۰۵ {{نامعلوم}}", filled.paragraphs[0].text

    form = build_registration_form({"first_name": "علی", "last_name": "نمونه", "national_id": "0012345678", "disabilities": ["بینایی"],
                                    "gender": "مرد", "id_series": "32 د 123456", "education_info": {"diploma_field": "علوم تجربی", "gpa": "17.5"}},
                                   {"code": "14050105011", "level_label": "کاردانی، کارشناسی", "education_system": "علمی‌کاربردی"})
    cells = [c.text for t in form.tables for r in t.rows for c in r.cells]
    flat = "\n".join(cells)
    assert "۰۰۱۲۳۴۵۶۷۸" in cells and "بینایی" in cells and cells[cells.index("۳. نام پدر") + 1] == ""  # خالی می‌ماند (D-16)
    assert "● مرد" in flat and "● علوم تجربی" in flat and "۳۲ د ۱۲۳۴۵۶" in cells and "۱۷.۵" in cells
    form.save(Path(tempfile.mkdtemp()) / "f.docx")
    print("همه‌ی خودآزمایی‌های موتور اسناد موفق بود ✔")


if __name__ == "__main__":
    _selftest()

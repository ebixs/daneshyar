"""
D-107: فرم ثبت‌نام = همان «پیش‌نویس تقاضانامه»‌ی سنجش که موسسه استفاده می‌کند، پرشده با اطلاعات داوطلب.

قالب‌ها در app/assets/forms (خالی، بدون هیچ اطلاعات شخصی). هر کادرِ پرکردنی نام «FIELD:کلید» دارد؛
متن داخل کادر نوشته می‌شود. گزینه‌ها (⃝) با ● علامت می‌خورند و چند خانه‌ی بی‌کادر (کد نظام وظیفه، معدل دیپلم)
در فاصله‌ی خالی بعد از عنوانشان نوشته می‌شوند. ظاهر فرم هیچ تغییری نمی‌کند.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import qn

FORMS_DIR = Path(__file__).resolve().parents[1] / "assets" / "forms"
WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
WPS = "http://schemas.microsoft.com/office/word/2010/wordprocessingShape"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
FA = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
EN = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
MARK = "●\u200f"  # RLM: در متن راست‌به‌چپ کنار همان گزینه بماند
CIRCLE = "⃝"


def form_for(level: Optional[str], education_system: Optional[str]) -> Optional[Path]:
    """کدام تقاضانامه برای این مقطع/نظام؛ دیپلم و مهارت تقاضانامه‌ی سنجش ندارند (None)."""
    elmi = education_system == "علمی‌کاربردی"
    name = {"02": "کاردانی علمی‌کاربردی" if elmi else "کاردانی غیرانتفاعی",
            "05": "کاردانی علمی‌کاربردی" if elmi else "کاردانی غیرانتفاعی",
            "06": "کارشناسی پیوسته", "03": "کارشناسی ناپیوسته", "04": "کارشناسی ارشد"}.get(level or "")
    p = FORMS_DIR / f"تقاضانامه {name}.docx" if name else None
    return p if p and p.is_file() else None


# ---------------------------------------------------------------- متن پاراگراف (بدون کادرها)
def _texts(p):
    """w:t های خود پاراگراف (نه داخل کادرها)."""
    return [t for t in p.iter(qn("w:t")) if not any(a.tag == qn("w:txbxContent") for a in t.iterancestors())
            and next(t.iterancestors(qn("w:p"))) is p]


def _norm(s: str) -> str:
    return s.replace("ي", "ی").replace("ك", "ک").replace("ـ", " ")


def _edit(p, start: int, end: int, new: str) -> None:
    """متن [start, end) پاراگراف را با new عوض می‌کند (حتی اگر بین چند run شکسته باشد)."""
    pos = 0
    placed = False
    for t in _texts(p):
        s = t.text or ""
        a, b = pos, pos + len(s)
        pos = b
        if b <= start or a >= end:
            continue
        lo, hi = max(start, a) - a, min(end, b) - a
        t.text = s[:lo] + ("" if placed else new) + s[hi:]
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        placed = True


def _ptext(p) -> str:
    return "".join(t.text or "" for t in _texts(p))


def _top_paragraphs(doc):
    return [p for p in doc.element.body.iter(qn("w:p")) if not any(a.tag == qn("w:txbxContent") for a in p.iterancestors())]


def mark_option(paras, row: str, option: str) -> bool:
    """در پاراگراف(های) دارای row، دایره‌ی بعد از option را ● می‌کند."""
    for p in paras:
        txt = _norm(_ptext(p))
        if not re.search(row, txt):
            continue
        m = re.search(option + r"[^" + CIRCLE + r"]{0,40}?" + CIRCLE, txt)
        if m:
            _edit(p, m.end() - 1, m.end(), MARK)
            return True
    return False


def write_after(paras, label: str, value: str) -> bool:
    """مقدار را در فاصله‌ی خالیِ بعد از عنوان می‌نویسد (برای خانه‌های بی‌کادر)."""
    if not value:
        return False
    for p in paras:
        txt = _norm(_ptext(p))
        m = re.search(label + r"( {3,})", txt)
        if m:
            spaces = len(m.group(1))
            keep = max(2, spaces - (len(value) * 2 + 2))
            _edit(p, m.start(1), m.end(1), "  " + value + " " * keep)
            return True
    return False


# ---------------------------------------------------------------- کادرها
_NARROW = set("اآأإدذرزژولنبپتثیفقطظ.,،/-()«»")
LTR_TOKEN = re.compile(r"[A-Za-z0-9۰-۹]+(?:[/@._+\-][A-Za-z0-9۰-۹]+)+|[A-Za-z][A-Za-z0-9@._+\-]*")  # 12/3 ، ABC-12 ، ایمیل


def _text_width(text: str, size: float) -> float:
    """پهنای تقریبی متن (pt) با B Nazanin ضخیم؛ کمی دست‌بالا تا متن هیچ‌وقت نشکند."""
    if re.fullmatch(r"[\x20-\x7e]+", text):
        return len(text) * 0.56 * size
    return sum(0.26 if c == " " else 0.54 if c.isdigit() else 0.42 if c in _NARROW else 0.58 for c in text if c != "\u200c") * size


def _runs(text: str, sz: int) -> str:
    """متن کادر؛ تکه‌های «شماره با خط/ممیز» و لاتین run جدای چپ‌به‌راست می‌گیرند تا برعکس دیده نشوند."""
    def run(t, rtl):
        t = t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        return (f'<w:r><w:rPr><w:rFonts w:ascii="B Nazanin" w:hAnsi="B Nazanin" w:cs="B Nazanin"/><w:b/><w:bCs/>'
                f'<w:color w:val="000000"/><w:sz w:val="{sz}"/><w:szCs w:val="{sz}"/>{"<w:rtl/>" if rtl else ""}</w:rPr>'
                f'<w:t xml:space="preserve">{t}</w:t></w:r>')
    out, pos = "", 0
    for m in LTR_TOKEN.finditer(text):
        if m.start() > pos:
            out += run(text[pos:m.start()], True)
        out += run(m.group(0), False)
        pos = m.end()
    return out + (run(text[pos:], True) if pos < len(text) else "")


def _unflip(wsp) -> None:
    """بعضی کادرهای قالب وارونه رسم شده‌اند (flip/rot) و متنشان سر و ته چاپ می‌شد؛ مستطیل با و بی آن یکی است."""
    for x in wsp.iter(A + "xfrm"):
        for k in ("flipV", "flipH", "rot"):
            x.attrib.pop(k, None)


def _set_box(wsp, text: str, width_emu: int, height_emu: int) -> None:
    tb = wsp.find(f"{{{WPS}}}txbx")
    if tb is not None:
        wsp.remove(tb)
    _unflip(wsp)
    body = wsp.find(f"{{{WPS}}}bodyPr")
    for k in ("lIns", "rIns"):
        body.set(k, "18000")
    for k in ("tIns", "bIns"):
        body.set(k, "0")
    body.set("anchor", "ctr")
    w_pt, h_pt = width_emu / 12700 - 4, height_emu / 12700
    size = min(11.0, int(h_pt * 0.74 * 2) / 2)  # از بلندی کادر بیرون نزند
    while size > 5 and _text_width(text, size) > w_pt:  # و در یک سطر جا شود
        size -= 0.5
    line = int((h_pt - 1.5) * 20)
    ltr = bool(re.fullmatch(r"[A-Za-z0-9@._+\-]+", text))  # ایمیل و مانند آن
    xml = (f'<wps:txbx xmlns:wps="{WPS}" xmlns:w="{W}"><w:txbxContent><w:p><w:pPr>{"" if ltr else "<w:bidi/>"}'
           f'<w:spacing w:before="0" w:after="0" w:line="{line}" w:lineRule="exact"/><w:jc w:val="center"/></w:pPr>'
           f'{_runs(text, int(size * 2))}</w:p></w:txbxContent></wps:txbx>')
    body.addprevious(parse_xml(xml))


def fill_boxes(doc, values: dict) -> int:
    n = 0
    for a in doc.element.body.iter(WP + "anchor"):
        name = a.find(WP + "docPr").get("name") or ""
        if not name.startswith("FIELD:"):
            continue
        wsp = next(a.iter(f"{{{WPS}}}wsp"), None)
        val = values.get(name[6:])
        if wsp is None or val in (None, ""):
            continue
        _set_box(wsp, str(val), int(a.find(WP + "extent").get("cx")), int(a.find(WP + "extent").get("cy")))
        n += 1
    return n


# ---------------------------------------------------------------- گزینه‌ها
QUOTA_PATTERNS = {
    "آزاد": r"\d\s*-\s*آزاد\s*",
    "خانواده‌ی شهدا": r"خانواده\s*شهدا",
    "جانبازان ۲۵٪ و بالاتر": r"\d\s*-\s*جانبازان\s*25\s*%\s*و\s*بالاتر",
    "فرزند جانباز ۲۵٪ و بالاتر": r"فرزند\s*جانباز\s*25",
    "همسر جانباز ۲۵٪ و بالاتر": r"همسر\s*جانباز\s*25",
    "آزادگان": r"آزادگان",
    "فرزند آزاده": r"فرزند\s*آزاده",
    "همسر آزاده": r"همسر\s*آ\s*زاده",
    "فرزند شهید و مفقودالاثر": r"فرزند\s*شهید",
    "رزمنده‌ی داوطلب بسیجی": r"\d\s*-\s*رزمنده\s*داوطلب",
    "رزمنده‌ی وزارت جهاد کشاورزی": r"\d\s*-\s*رزمنده\s*وزارت",
    "رزمنده‌ی ستاد کل نیروهای مسلح": r"\d\s*-\s*رزمنده\s*ستاد",
    "جانبازان کمتر از ۲۵٪": r"\d\s*-\s*\S{0,3}انبازان\s*کمتر",
    "فرزند جانبازان کمتر از ۲۵٪": r"فرز[نت]د\s*جا[نت]بازان\s*کم",
    "همسر جانبازان کمتر از ۲۵٪": r"همسر\s*جانبازان\s*کمتر",
    "فرزند رزمنده‌ی داوطلب بسیجی": r"فرزند\s*رزمنده\s*داوطلب",
    "فرزند رزمنده‌ی وزارت جهاد کشاورزی": r"فرزند\s*رزمنده\s*وزارت",
    "فرزند رزمنده‌ی ستاد کل": r"فرزند\s*رزمنده\s*ستاد",
    "همسر رزمنده‌ی داوطلب بسیجی": r"همسر\s*رزمنده\s*داوطلب",
    "همسر رزمنده‌ی وزارت جهاد کشاورزی": r"همسر\s*رزمنده\s*وزارت",
    "همسر رزمنده‌ی ستاد کل": r"همسر\s*رزمنده\s*ستاد",
}
DISABILITY = {"بینایی": r"بینایی", "شنوایی": r"شنوایی", "جسمی": r"جسمی", "گفتار": r"گف[تن]ار", "اوتیسم": r"(?:اتیسم|اوتیسم)", "اعصاب": r"اعصاب"}
COUNTRIES = ["افغانستان", "پاکستان", "ترکیه", "عراق", "لبنان", "هند"]
DIPLOMA = {"ریاضی": r"ریا[ضص]ی", "تجربی": r"تجربی", "انسانی": r"انسانی", "فنی": r"مهارتی", "کار و دانش": r"مهارتی", "معارف": r"معارف"}
GROUPS = {"صنعت": r"صنعت", "کشاورزی": r"کشاورزی", "مدیریت": r"مدیریت", "هنر": r"هنر"}
# گروه آموزشی از روی رشته، وقتی در سوابق تحصیلی خالی است (به ترتیب: ویژه‌ترها اول)
GROUP_WORDS = (
    ("فرهنگ و هنر", ("هنر", "گرافیک", "عکاسی", "سینما", "موسیقی", "نقاشی", "تئاتر", "انیمیشن", "صنایع دستی",
                     "طراحی لباس", "معماری داخلی", "فیلم", "روزنامه", "خبرنگاری", "کتابداری")),
    ("کشاورزی", ("کشاورزی", "زراعت", "دام", "باغ", "گیاه", "آبیاری", "شیلات", "جنگل", "طیور", "صنایع غذایی")),
    ("مدیریت و خدمات اجتماعی", ("مدیریت", "حسابداری", "حسابرسی", "بازرگانی", "تجارت", "تجاری", "حقوق", "روانشناسی",
                                "روابط عمومی", "ورزش", "تربیت بدنی", "گردشگری", "هتلداری", "بانکداری", "بیمه", "مالی",
                                "اقتصاد", "مددکاری", "علوم اجتماعی", "کسب و کار", "امور", "آموزش", "مشاوره")),
    ("صنعت", ("مهندسی", "کامپیوتر", "رایانه", "نرم", "فناوری", "برق", "مکانیک", "عمران", "الکترونیک", "ایمنی", "hse",
              "خودرو", "ماشین", "معماری", "صنایع", "ساختمان", "شبکه", "جوش", "نقشه", "معدن", "شیمی", "نفت", "پزشکی",
              "مکاترونیک", "تاسیسات", "تأسیسات", "قدرت", "ابزار", "صنعتی")),
)


def guess_edu_group(*majors) -> str:
    """رشته (انتخابی/قبولی/اولویت) → گروه آموزشی علمی‌کاربردی؛ پیدا نشد → «»."""
    for m in majors:
        t = str(m or "").replace("ي", "ی").replace("ك", "ک").replace("\u200c", " ").lower()
        if not t.strip():
            continue
        for group, words in GROUP_WORDS:
            if any(w in t for w in words):
                return group
    return ""


def _year_month(v) -> tuple[str, str]:
    """«۱۴۰۰/۰۶»، «1400/06/15»، «1383/08.30» یا فقط «1403» → (سال، ماه بی‌صفر)؛ ماه نامعلوم → «»."""
    nums = re.findall(r"\d+", _en(v))
    y = nums[0] if nums and len(nums[0]) == 4 else ""
    m = (nums[1].lstrip("0") or nums[1]) if y and len(nums) > 1 and 1 <= int(nums[1]) <= 12 else ""
    return _fa(y), _fa(m)


def _split_gpa(v) -> tuple[str, str]:
    """«15.69» / «۱۵٫۶۹» / «15/69» → (صحیح، اعشار)."""
    g = _en(v).replace("٫", ".").replace("/", ".").replace(",", ".")
    whole, _, frac = g.partition(".")
    return _fa(whole.strip()), _fa(frac.strip())


def _en(v) -> str:
    return str(v or "").translate(EN).strip()


def _fa(v) -> str:
    s = str(v or "")
    return s if re.search(r"[A-Za-z]", s) else s.translate(FA)  # کدِ لاتین‌دار (ABC-12) همان‌طور که هست


def form_values(person: dict) -> dict:
    """اطلاعات شخص → مقدار هر کادر."""
    g = lambda k: (person.get(k) or "")  # noqa: E731
    edu = person.get("education_info") or {}
    v = {k: _fa(g(k)) for k in ("last_name", "first_name", "father_name", "id_number", "national_id", "quota_months",
                                 "quota_tracking_code", "military_service_code", "passport_no", "residence_card_no",
                                 "postal_code", "phone_mobile", "province", "city", "address")}
    v["email"] = _en(g("email"))
    m = re.fullmatch(r"(\d{1,2})\s*([آ-ی]{1,3})\s*(\d{1,6})", _en(g("id_series")))
    if m:
        v.update(id_series_no=_fa(m.group(1)), id_letter=m.group(2), id_serial=_fa(m.group(3)))
    dup = re.fullmatch(r"المثنی\s+([آ-ی][آ-ی ]*?)\s+(\d{6})", _en(g("id_series")).strip())  # D-199: شناسنامه‌ی المثنی
    if dup:
        v.update(id_series_no=dup.group(1), id_letter="المثنی", id_serial=_fa(dup.group(2)))
    b = _en(g("birth_date")).split("/")
    if len(b) == 3:
        v.update(birth_y=_fa(b[0]), birth_m=_fa(b[1]), birth_d=_fa(b[2]))
    land = re.sub(r"\D", "", _en(g("phone_landline")))
    if len(land) == 11 and land.startswith("0"):
        v.update(landline_code=_fa(land[:3]), landline=_fa(land[3:]))
    elif land:
        v["landline"] = _fa(land)
    dy, dm = _year_month(edu.get("diploma_date"))
    v.update(diploma_y=dy, diploma_m=dm)
    v["employment_code"] = _fa(edu.get("employment_code") or "")
    v["diploma_code"] = _fa(edu.get("diploma_code") or "")
    v["last_major"] = edu.get("last_major") or ""
    for i, x in enumerate((edu.get("priorities") or [])[:4], start=1):
        v[f"p{i}"] = x
    return v


def _write_in_line(paras, line: str, label: str, value: str) -> bool:
    """مثل write_after ولی فقط در پاراگرافی که «line» را دارد (چند «ماه/سال» در یک فرم). اگر بعد از عنوانِ آخرِ سطر
    جای خالی نیست (مثلاً «… سال  »)، مقدار به آخر همان سطر اضافه می‌شود."""
    ps = [p for p in paras if re.search(line, _norm(_ptext(p)))]
    if not value or not ps:
        return False
    if write_after(ps, label, value):
        return True
    p = ps[0]
    if re.search(label + r"\s*$", _norm(_ptext(p))):
        ts = _texts(p)
        if ts:
            ts[-1].text = (ts[-1].text or "").rstrip() + "  " + value + "  "
            ts[-1].set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            return True
    return False


def degree_values(edu: dict, stage: str) -> dict:
    """D-204/D-210: خانه‌های تحصیلیِ تقاضانامه‌ی ارشد و کارشناسی ناپیوسته (داخل مربع‌ها، نه زیرشان)."""
    from . import edu_engine as ee
    v = {}
    for deg in ("kardani", "bsc"):
        v[f"{deg}_y"], v[f"{deg}_m"] = _year_month(ee.value(edu, deg, "date"))
    # ۰۳: فرم «مقطع کارشناسی» نوشته ولی تاریخ و معدل همان دوره‌ی کاردانی است
    v["gpa_whole"], v["gpa_frac"] = _split_gpa(ee.value(edu, "bsc" if stage == "04" else "kardani", "gpa"))
    # «کد و عنوان مدرک کاردانی»: کد در خانه‌ی کوچک، عنوان در خانه‌ی بزرگ («۲۱۱ حسابداری» هم جدا می‌شود)
    raw = _en(ee.value(edu, "kardani", "code"))
    m = re.match(r"^(\d*)[\s\-–:]*(.*)$", raw)
    v["kardani_code"] = _fa(m.group(1))
    v["last_major"] = ee.value(edu, "kardani", "major") or _fa(m.group(2))
    return v


def build_sanjesh_form(template: Path, person: dict, term: str = "", year: str = "", education_system: str = "",
                       stage: str = "") -> Document:
    doc = Document(str(template))
    vals = form_values(person)
    if stage in ("03", "04"):
        vals.update(degree_values(person.get("education_info") or {}, stage))
    fill_boxes(doc, vals)
    paras = _top_paragraphs(doc)
    edu = person.get("education_info") or {}
    # جنسیت و دین
    if person.get("gender") in ("مرد", "زن"):
        mark_option(paras, r"جنسیت", person["gender"])
    rel = {"اسلام": "اسلام", "مسیحی": "مسیحی", "کلیمی": "کلیمی", "زرتشتی": r"زرتش\S*"}.get(person.get("religion") or "")
    if rel:
        mark_option(paras, r"دین", rel)
    # سهمیه (بین «استفاده از سهمیه» و «مدت حضور»)
    q = QUOTA_PATTERNS.get(person.get("quota") or "")
    if q:
        start = next((i for i, p in enumerate(paras) if "سهمیه" in _ptext(p) and "استفاده" in _ptext(p)), None)
        end = next((i for i, p in enumerate(paras) if "مدت حضور" in _ptext(p)), None)
        if start is not None and end is not None:
            mark_option(paras[start + 1:end], r".", q)
    for dis in person.get("disabilities") or []:
        key = next((pat for k, pat in DISABILITY.items() if k in dis), None)
        if key:
            mark_option(paras, r"معلولیت", key)
    nat = (person.get("foreign_nationality") or "").strip()
    if nat and nat != "ندارد":
        mark_option(paras, r"اتباع", next((c for c in COUNTRIES if c in nat), r"سایر\s*کشور\S*"))
    # تحصیلی
    df = edu.get("diploma_field") or ""
    key = next((pat for k, pat in DIPLOMA.items() if k in df), None)
    if key:
        start = next((i for i, p in enumerate(paras) if re.search(r"رشته\s*یا\s*شاخه", _ptext(p))), None)
        if start is not None:
            mark_option(paras[start + 1:start + 3], r".", key)
    if edu.get("employment") in ("آزاد", "شاغل"):
        mark_option(paras, r"وضعیت\s*اشتغال", edu["employment"])
    ds = edu.get("diploma_system") or ""
    if ds:
        mark_option(paras, r"نظام\s*آموزشی\s*،", r"نظام\s*جدید" if "جدید" in ds else r"سایر\s*نظام")
    grp = next((pat for k, pat in GROUPS.items() if k in (edu.get("edu_group") or "")), None)
    if grp:
        mark_option(paras, r"گروه\s*آموزشی\s*انتخابی", grp)
    # خانه‌های بی‌کادر
    write_after(paras, r"کد\s*نظام\s*وظیفه\s*:", _fa(person.get("military_service_code") or "")) if not _has_field(doc, "military_service_code") else None
    if edu.get("gpa") and not re.search(r"کارشناسی\s*:", "".join(_ptext(p) for p in paras if "معدل" in _ptext(p))):
        w, f = _split_gpa(edu["gpa"])  # «معدل کل دیپلم ، اعشار … صحیح …» دو خانه‌ی جدا دارد
        _write_in_line(paras, r"معدل\s*کل\s*دیپلم", r"اعشار", f)
        _write_in_line(paras, r"معدل\s*کل\s*دیپلم", r"صحیح", w)
    # عنوان: نظام آموزشی، نوبت و سال پذیرش
    _title(doc, term, year, education_system)
    cp = doc.core_properties
    cp.title = f"تقاضانامه {person.get('first_name', '')} {person.get('last_name', '')}".strip()
    return doc


def _has_field(doc, key: str) -> bool:
    return any((a.find(WP + "docPr").get("name") or "") == "FIELD:" + key for a in doc.element.body.iter(WP + "anchor"))


def _title(doc, term: str, year: str, system: str) -> None:
    for p in doc.element.body.iter(qn("w:p")):
        ts = [t for t in p.iter(qn("w:t")) if next(t.iterancestors(qn("w:p"))) is p]
        txt = "".join(t.text or "" for t in ts)
        if "ماه سال" not in txt:
            continue
        new = txt
        if term in ("مهر", "بهمن"):
            new = re.sub(r"(مهر|بهمن)(\s*ماه\s*سال)", term + r"\2", new)
        if year:
            new = re.sub(r"(ماه\s*سال\s*)[\d ]{4,8}", lambda m: m.group(1) + str(year), new)
        sysname = {"علمی‌کاربردی": "علمی کاربردی", "غیرانتفاعی": "غیرانتفاعی"}.get(system)
        if sysname:
            new = re.sub(r"(نظام\s*آموزشی\s*)(غیر\s*انتفاعی|علمی\s*کاربردی)", lambda m: m.group(1) + sysname, new)
        if new != txt and ts:
            ts[0].text = new
            ts[0].set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            for t in ts[1:]:
                t.text = ""

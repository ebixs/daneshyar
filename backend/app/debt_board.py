"""
D-213: «انتشار بدهی کل» — اکسل کلی حسابداری (همان شکل اکسل وصول: ردیف، بانک و شعبه، تاریخ سررسید، مبلغ، معین، تفصیلی).

کاملاً جدا از روند وصول مطالبات: فقط خوانده می‌شود تا بدهی بروزِ هر پرونده با جزئیات اقساط برای کارکنان دیده شود.
با هر آپلود، مرجع قبلی پاک و این فایل جایگزین می‌شود.

اتصال به پرونده: کد موسسه‌ی ۱۱ رقمی داخل «تفصیلی» ← کد فعلی پرونده، بعد کدهای قبلی؛ اگر کد نبود یا پیدا نشد،
نامِ قبل از کد اگر دقیقاً یک پرونده با همان نام بود. بقیه در فهرست «وصل‌نشده».
"""
from __future__ import annotations

import io
import re
from datetime import date, datetime

from openpyxl import load_workbook

from . import models

FA = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
CODE = re.compile(r"(?<!\d)(1[34]\d{9})(?!\d)")

# هر ستون: چند عنوان ممکن (نرمال‌شده)
HEADERS = {
    "term": ("ردیف", "term"),
    "phone": ("بانکوشعبه", "telephone", "تلفن", "تماس"),
    "date": ("تاریخسررسید", "سررسید", "date"),
    "amount": ("مبلغ", "price_of_mounth", "price"),
    "level": ("معین", "state", "مقطع"),
    "name": ("تفصیلی", "name_family", "نامونامخانوادگی"),
}
REQUIRED = ("date", "amount", "name")


def norm(value) -> str:
    s = "" if value is None else str(value)
    s = s.translate(FA).replace("ي", "ی").replace("ك", "ک").replace("ة", "ه").replace("‌", "").replace("‍", "")
    return re.sub(r"\s+", "", s).casefold()


def _clean(value) -> str:
    if value is None or (isinstance(value, float) and value != value):
        return ""
    return str(value).strip()


def parse_amount(value) -> int:
    if value is None:
        return 0
    if isinstance(value, (int, float)):
        return int(round(value))
    digits = re.sub(r"\D", "", str(value).translate(FA))
    return int(digits) if digits else 0


def parse_date(value) -> str:
    """تاریخ شمسی «YYYY/MM/DD»؛ نامعتبر ← ""."""
    if value is None:
        return ""
    if isinstance(value, (datetime, date)):
        from .services import gregorian_to_jalali
        y, m, d = gregorian_to_jalali(value.year, value.month, value.day)
        return f"{y:04d}/{m:02d}/{d:02d}"
    s = str(value).translate(FA).strip()
    if re.fullmatch(r"\d{8}(\.0)?", s):
        s = f"{s[:4]}/{s[4:6]}/{s[6:8]}"
    m = re.fullmatch(r"(1[34]\d\d)\s*[/\-.]\s*(\d{1,2})\s*[/\-.]\s*(\d{1,2})", s)
    if not m:
        return ""
    y, mo, d = (int(x) for x in m.groups())
    if not (1 <= mo <= 12 and 1 <= d <= 31):
        return ""
    return f"{y:04d}/{mo:02d}/{d:02d}"


def extract_code(raw_name: str) -> str:
    m = CODE.search(_clean(raw_name).translate(FA))
    return m.group(1) if m else ""


def name_part(raw_name: str) -> str:
    """نامِ قبل از کد/خط تیره/پرانتز (مثلاً «محمد فعله گري -14050103014مائده عيس» ← «محمد فعله گري»)."""
    s = _clean(raw_name).translate(FA)
    s = re.split(r"[\d\-–_(?؟]", s, maxsplit=1)[0]
    s = re.sub(r"^(خانم|آقای|اقای|آقا)\s+", "", s.strip())
    return s.strip()


def _header_map(row) -> dict:
    cols = {}
    for i, cell in enumerate(row):
        h = norm(cell)
        if not h:
            continue
        for key, names in HEADERS.items():
            if key not in cols and any(h == n or (len(n) > 3 and n in h) for n in names):
                cols[key] = i
                break
    return cols


def parse(data: bytes) -> dict:
    """اقساط مانده از اولین شیتی که سرستون‌های لازم را دارد."""
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            rows = ws.iter_rows(values_only=True)
            head, cols = None, {}
            for _ in range(15):
                try:
                    r = next(rows)
                except StopIteration:
                    break
                c = _header_map(r or ())
                if all(k in c for k in REQUIRED):
                    head, cols = r, c
                    break
            if head is None:
                continue
            items, bad = [], 0
            for r in rows:
                if not r:
                    continue
                get = lambda k: r[cols[k]] if k in cols and cols[k] < len(r) else None
                raw = _clean(get("name"))
                amount = parse_amount(get("amount"))
                if not raw and not amount:
                    continue
                due = parse_date(get("date"))
                if not raw or amount <= 0 or not due:
                    bad += 1
                    continue
                items.append({"term": _clean(get("term")), "due_date": due, "amount": amount,
                              "level": _clean(get("level")), "raw_name": raw, "code": extract_code(raw)})
            return {"sheet": ws.title, "items": items, "bad_rows": bad}
    finally:
        wb.close()
    raise ValueError("سرستون‌های «تاریخ سررسید»، «مبلغ» و «تفصیلی» در هیچ شیتی پیدا نشد")


def case_index(db) -> tuple[dict, dict, dict]:
    """کد فعلی ← پرونده، کد قبلی ← پرونده، نام نرمال‌شده ← [پرونده‌ها]."""
    by_code, by_prev, by_name = {}, {}, {}
    q = db.query(models.Case.id, models.Case.institute_code, models.Case.previous_codes, models.Case.status,
                 models.Person.first_name, models.Person.last_name).join(models.Person, models.Case.person_id == models.Person.id)
    for cid, code, prev, status, fn, ln in q:
        if code:
            by_code[code] = cid
        for p in prev or []:
            by_prev.setdefault(str(p), cid)
        key = norm(f"{fn or ''}{ln or ''}")
        if key:
            by_name.setdefault(key, []).append((cid, status))
    return by_code, by_prev, by_name


def match(item: dict, idx: tuple) -> tuple:
    by_code, by_prev, by_name = idx
    code = item["code"]
    if code and code in by_code:
        return by_code[code], "code"
    if code and code in by_prev:
        return by_prev[code], "previous_code"
    cands = by_name.get(norm(name_part(item["raw_name"])), [])
    live = [c for c, st in cands if st not in ("CANCELLED",)] or [c for c, _ in cands]
    if len(live) == 1:
        return live[0], "name"
    return None, None

"""
D-194: «فقط اکسل حسابداری را بده» — به‌جای این‌که کاربر دستی آخرین خروجی وصول را باز کند، جدول
main_sheet_ahmadi را خالی کند، اکسل حسابداری را در آن بچسباند و ذخیره کند، سامانه خودش:
  ۱) اکسل حسابداری را می‌خواند (سرستون‌های فارسی: ردیف، بانک و شعبه، تاریخ سررسید، مبلغ، معین، تفصیلی)،
  ۲) آخرین خروجی موفق وصول (یا پردازش انتخابی) را پایه می‌گیرد،
  ۳) همه‌ی ردیف‌های جدول main_sheet_ahmadi را پاک و ردیف‌های حسابداری را جایش می‌گذارد (status و coach خالی)،
  ۴) همان پردازش همیشگی را روی فایل ساخته‌شده اجرا می‌کند (موتور دست‌نخورده).
پیش‌نمایش (بدون پردازش) تعداد ردیف‌ها و — مهم‌تر — تعداد اقساطی را که از لیست فعلی «پاس‌شده» حذف می‌شوند نشان می‌دهد
تا اگر فایل اشتباه/ناقص داده شد، پیش از پردازش دیده شود.
"""
from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Optional

from fastapi import HTTPException
from openpyxl import load_workbook

AHMADI = "main_sheet_ahmadi"
EBI = "main_sheet_ebi"
COLS = ["term", "telephone", "date", "price_of_mounth", "state", "name_family", "status", "coach"]
# سرستون حسابداری ← ستون main_sheet_ahmadi
FA_HEADERS = {"ردیف": "term", "بانکوشعبه": "telephone", "تاریخسررسید": "date", "مبلغ": "price_of_mounth",
              "معین": "state", "تفصیلی": "name_family"}
NEEDED = ["term", "telephone", "date", "price_of_mounth", "state", "name_family"]
FA_LABEL = {"term": "ردیف", "telephone": "بانک و شعبه", "date": "تاریخ سررسید", "price_of_mounth": "مبلغ",
            "state": "معین", "name_family": "تفصیلی"}
_DIG = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
WARN_REMOVED_SHARE = 0.25  # اگر بیش از این سهم از اقساط لیست فعلی «پاس‌شده» حذف شوند، هشدار جدی


def _key(v) -> str:
    s = str(v or "").replace("ي", "ی").replace("ك", "ک").replace("‌", "")
    return re.sub(r"\s+", "", s).strip().lower()


def _map_header(cells) -> Optional[dict]:
    """ستون‌ها ← اندیس؛ اگر همه‌ی ستون‌های لازم پیدا شوند."""
    found = {}
    for i, v in enumerate(cells):
        k = _key(v)
        col = FA_HEADERS.get(k) or (k if k in COLS else None)
        if col and col not in found:
            found[col] = i
    return found if all(c in found for c in NEEDED) else None


def _term(v):
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, str):
        s = v.translate(_DIG).strip().replace(",", "").replace("٬", "")
        return int(s) if s.isdigit() else (v if v.strip() else None)
    return v


def _num(v):
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, str):
        s = v.translate(_DIG).replace(",", "").replace("٬", "").replace("ریال", "").replace("ريال", "").strip()
        return int(s) if s.isdigit() else (v if v.strip() else None)
    return v


def _text(v):
    """متن دقیقاً همان (مثل چسباندن دستی)؛ فقط خانه‌ی خالی ← None."""
    if isinstance(v, str):
        return v if v.strip() else None
    return v


def parse_accounting(data: bytes) -> dict:
    """اکسل حسابداری ← ردیف‌ها (مقدار + قالب نمایش هر خانه، مثل چسباندن در اکسل)."""
    try:
        wb = load_workbook(io.BytesIO(data))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(422, f"فایل اکسل خوانده نشد: {type(e).__name__}") from e
    try:
        if AHMADI in wb.sheetnames and EBI in wb.sheetnames:
            raise HTTPException(422, "این فایلِ کامل وصول است (main_sheet_ebi و main_sheet_ahmadi دارد)، نه اکسل حسابداری؛ "
                                     "برای آن از «فایل کامل وصول» استفاده کنید.")
        for ws in wb.worksheets:
            for r in range(1, min(ws.max_row, 15) + 1):
                cols = _map_header([c.value for c in ws[r]])
                if cols:
                    return _read_rows(ws, r, cols)
        raise HTTPException(422, "سرستون‌های اکسل حسابداری پیدا نشد؛ باید این ستون‌ها باشد: "
                                 + "، ".join(FA_LABEL[c] for c in NEEDED))
    finally:
        wb.close()


def _read_rows(ws, header_row: int, cols: dict) -> dict:
    rows, empty, no_term, terms, dup = [], 0, 0, set(), set()
    total, dates = 0, []
    for raw in ws.iter_rows(min_row=header_row + 1):
        cells = {c: (raw[i] if i < len(raw) else None) for c, i in cols.items()}
        vals = {c: (cell.value if cell is not None else None) for c, cell in cells.items()}
        if all(v is None or (isinstance(v, str) and not v.strip()) for v in vals.values()):
            empty += 1
            continue
        out = {"term": _term(vals.get("term")), "telephone": _num(vals.get("telephone")), "date": _text(vals.get("date")),
               "price_of_mounth": _num(vals.get("price_of_mounth")), "state": _text(vals.get("state")),
               "name_family": _text(vals.get("name_family")), "status": None, "coach": None}
        if isinstance(out["date"], str):
            out["date"] = out["date"].translate(_DIG)
        fmts = {c: cell.number_format for c, cell in cells.items() if cell is not None}
        rows.append((out, fmts))
        t = out["term"]
        if isinstance(t, int) and t > 0:
            (dup if t in terms else terms).add(t)
        else:
            no_term += 1
        if isinstance(out["price_of_mounth"], int):
            total += out["price_of_mounth"]
        if isinstance(out["date"], str) and re.match(r"^\d{4}/\d{1,2}/\d{1,2}$", out["date"]):
            dates.append(tuple(int(x) for x in out["date"].split("/")))
    if not rows:
        raise HTTPException(422, "اکسل حسابداری هیچ ردیفی ندارد")
    fmt = lambda d: f"{d[0]:04d}/{d[1]:02d}/{d[2]:02d}" if d else None  # noqa: E731
    return {"sheet": ws.title, "header_row": header_row, "rows": rows, "terms": terms,
            "summary": {"rows": len(rows), "terms": len(terms), "no_term": no_term, "duplicate_terms": len(dup),
                        "total_amount": total, "date_from": fmt(min(dates) if dates else None),
                        "date_to": fmt(max(dates) if dates else None)}}


def ebi_terms(path: str) -> set:
    """termهای لیست فعلی (main_sheet_ebi) در فایل پایه — سطر عنوان اختیاری."""
    wb = load_workbook(path, read_only=True)
    try:
        if EBI not in wb.sheetnames or AHMADI not in wb.sheetnames:
            raise HTTPException(422, "فایل پایه شیت‌های main_sheet_ebi و main_sheet_ahmadi را ندارد")
        ws = wb[EBI]
        rows = ws.iter_rows(values_only=True)
        idx, out = None, set()
        for n, row in enumerate(rows):
            if idx is None:
                keys = [_key(v) for v in row]
                if "term" in keys:
                    idx = keys.index("term")
                elif n >= 3:
                    raise HTTPException(422, "ستون term در main_sheet_ebi فایل پایه پیدا نشد")
                continue
            t = _term(row[idx] if idx < len(row) else None)
            if isinstance(t, int) and t > 0:
                out.add(t)
        return out
    finally:
        wb.close()


def compare(base_path: str, parsed: dict) -> dict:
    current = ebi_terms(base_path)
    new = parsed["terms"]
    removed = len(current - new)
    share = removed / len(current) if current else 0
    return {"current_terms": len(current), "new_terms": len(new - current), "kept_terms": len(new & current),
            "removed_as_paid": removed, "removed_share": round(share, 3), "warn": share > WARN_REMOVED_SHARE}


def build_input(base_path: str, parsed: dict) -> bytes:
    """فایل پایه + جدول main_sheet_ahmadi با ردیف‌های حسابداری (بقیه‌ی شیت‌ها دست‌نخورده)."""
    wb = load_workbook(base_path)
    try:
        ws = wb[AHMADI]
        for i, name in enumerate(COLS, start=1):  # سرستون همانی که موتور می‌خواند
            if ws.cell(1, i).value != name:
                ws.cell(1, i).value = name
        if ws.max_row > 1:
            ws.delete_rows(2, ws.max_row - 1)
        for r, (vals, fmts) in enumerate(parsed["rows"], start=2):
            for i, name in enumerate(COLS, start=1):
                cell = ws.cell(r, i, vals[name])
                if name in fmts and vals[name] is not None:
                    cell.number_format = fmts[name]
        last = len(parsed["rows"]) + 1
        for t in ws.tables.values():  # جدول اکسل همان اندازه‌ی ردیف‌های تازه
            t.ref = f"A1:H{last}"
            if t.autoFilter is not None:
                t.autoFilter.ref = t.ref
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()
    finally:
        wb.close()


def base_name(base_output_path: str) -> str:
    return Path(base_output_path).name

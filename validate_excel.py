"""
اعتبارسنجی اکسل «بایگانی و اختصاص کد داوطلب» با موتور کد.

استفاده:
    python validate_excel.py "بایگانی_و_اختصاص_کد_داوطلب.xlsx"

هر شیت باید نامش سال ۳ رقمی باشد (403، 404، 405). خروجی گزارش است؛ هیچ نامی چاپ نمی‌شود.
"""
import sys
from collections import Counter, defaultdict

from openpyxl import load_workbook

from code_engine import CodeError, level_code, next_counter, parse


def records(ws):
    """(شماره‌ی ردیف اکسل، متن مقطع، مقدار کد) را با پیدا کردن سرستون برمی‌گرداند."""
    rows = list(ws.iter_rows(values_only=True))
    hdr_i = next(i for i, r in enumerate(rows[:6]) if any(c and "کد داوطلب" in str(c) for c in r))
    hdr = rows[hdr_i]
    ci_code = next(i for i, c in enumerate(hdr) if c and "کد داوطلب" in str(c))
    ci_level = next(i for i, c in enumerate(hdr) if c and "مقطع" in str(c))
    for n, r in enumerate(rows[hdr_i + 1 :], start=hdr_i + 2):
        yield n, r[ci_level], r[ci_code]


def main(path):
    wb = load_workbook(path, read_only=True)
    all_codes, issues = [], []

    for ws in wb.worksheets:
        sheet_year = 1000 + int(ws.title)
        valid, no_code = [], 0
        for n, lvl_text, raw in records(ws):
            if raw in (None, ""):
                if lvl_text not in (None, ""):
                    no_code += 1
                    issues.append((ws.title, n, "ردیف دارای مقطع ولی بدون کد"))
                continue
            try:
                p = parse(raw)
            except CodeError as e:
                issues.append((ws.title, n, f"کد نامعتبر {raw}: {e}"))
                continue
            if p.year != sheet_year:
                issues.append((ws.title, n, f"سال کد ({p.year}) با شیت نمی‌خواند: {raw}"))
            if lvl_text not in (None, ""):
                try:
                    if level_code(lvl_text) != p.level:
                        issues.append((ws.title, n, f"مقطع متنی با کد نمی‌خواند: {raw}"))
                except CodeError as e:
                    issues.append((ws.title, n, str(e)))
            valid.append(p)
            all_codes.append(str(p))

        by_entry = Counter(getattr(p, "entry", "-") for p in valid)
        print(f"\n=== شیت {ws.title}: {len(valid)} کد معتبر | بدون کد: {no_code} | ورودی‌ها: {dict(by_entry)}")

        scopes = defaultdict(set)
        for p in valid:
            scopes[p.scope].add(p.counter)
        for scope in sorted(scopes):
            used = scopes[scope]
            gaps = [x for x in range(1, max(used) + 1) if x not in used]
            nxt = next_counter(all_codes, scope)
            print(f"  {scope}: تعداد {len(used)} | آخرین {max(used)} | شماره‌ی خالی {gaps or '-'} | بعدی {nxt}")

    dups = [c for c, k in Counter(all_codes).items() if k > 1]
    print(f"\nکد تکراری: {dups or 'ندارد'}")
    print(f"\nمشکلات ({len(issues)}):")
    for s, n, msg in issues:
        print(f"  شیت {s} ردیف {n}: {msg}")


if __name__ == "__main__":
    main(sys.argv[1])

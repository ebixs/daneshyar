"""
D-194: وصول مطالبات با «فقط اکسل حسابداری» — جدول main_sheet_ahmadi خروجی آخرین پردازش خالی و با اکسل حسابداری پر می‌شود.
داده‌ها ساختگی است.

    python -m tests.test_d194
"""
import io
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_194_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["EXCEL_WRITEBACK"] = "0"
os.environ["AUTO_BACKUP"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import Workbook, load_workbook  # noqa: E402

from app.main import app  # noqa: E402
from tests.test_wosool import sample  # noqa: E402

FAILED = []
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:600])
    if not cond:
        FAILED.append(name)


def accounting(rows, headers=("ردیف", "بانک و شعبه", "تاریخ سررسید", "مبلغ", "معين", "تفصيلي")) -> bytes:
    """مثل فایل حسابداری: دو سطر خالی، سرستون فارسی (با ي/ك عربی)، Sheet1."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append([])
    ws.append([])
    ws.append(list(headers))
    for r in rows:
        ws.append(r)
        ws.cell(ws.max_row, 4).number_format = '"ريال"\ #,##0'
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


ROWS = [["۱۰۰۳", 9120000003, "۱۴۰۵/۰۸/۰۱", 25000000, "کارداني ", "علي آزمايشي  14050101001"],
        [1004, 9120000002, "1405/08/05", 30000000, "کارشناسي", "مريم آزمايشي"],
        [1005, "مهر ", "1405/09/01", 20000000, "ديپلم", "رضا آزمايشي"],
        [None, None, None, None, None, None]]


def main():
    with TestClient(app) as c:
        s = c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()
        A = {"Authorization": "Bearer " + s["token"]}
        for u, role in (("k1", "کارشناس"), ("m1", "مالی")):
            c.post("/users", headers=A, json={"full_name": u, "username": u, "role": role, "password": "secret1"})
        K = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "k1", "password": "secret1"}).json()["token"]}
        M = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "m1", "password": "secret1"}).json()["token"]}
        acc = accounting(ROWS)
        f = lambda data, name="hesab.xlsx": {"file": (name, data, XLSX)}  # noqa: E731

        r = c.post("/wosool/accounting/preview", headers=M, files=f(acc))
        check("بدون پردازش قبلی: پیام روشن", r.status_code == 422 and "فایل کامل" in r.text, r.text)
        check("کارشناس دسترسی ندارد", c.post("/wosool/accounting/preview", headers=K, files=f(acc)).status_code == 403)

        base = c.post("/wosool/runs", headers=M, files=f(sample(), "wosool.xlsx")).json()
        check("پردازش پایه (روش قبلی) سالم", base["status"] == "OK", base)

        check("فایل کامل وصول به‌جای حسابداری رد می‌شود",
              c.post("/wosool/accounting/preview", headers=M, files=f(sample())).status_code == 422)
        bad = c.post("/wosool/accounting/preview", headers=M, files=f(accounting(ROWS, ("الف", "ب", "ج", "د", "ه", "و"))))
        check("سرستون اشتباه: پیام با نام ستون‌ها", bad.status_code == 422 and "تفصیلی" in bad.text, bad.text)

        p = c.post("/wosool/accounting/preview", headers=M, files=f(acc))
        pj = p.json()
        check("پیش‌نمایش", p.status_code == 200 and pj["rows"] == 3 and pj["terms"] == 3 and pj["base"]["id"] == base["id"], pj)
        check("پیش‌نمایش: جمع مبلغ و بازه‌ی تاریخ (ارقام فارسی هم)",
              pj["total_amount"] == 75000000 and pj["date_from"] == "1405/08/01" and pj["date_to"] == "1405/09/01", pj)
        check("پیش‌نمایش: پاس‌شده = لیست فعلی منهای فایل حسابداری",
              pj["removed_as_paid"] == pj["current_terms"] - pj["kept_terms"] and pj["new_terms"] + pj["kept_terms"] == 3, pj)
        n_runs = len(c.get("/wosool/runs", headers=M).json())
        check("پیش‌نمایش پردازشی نمی‌سازد", n_runs == 1, n_runs)

        warn = c.post("/wosool/accounting/preview", headers=M, files=f(accounting([[9999, 1, "1405/01/01", 1, "x", "y"]]))).json()
        check("فایل ناقص ← هشدار (بیشتر لیست فعلی پاس‌شده حذف می‌شود)", warn["warn"] is True and warn["removed_share"] > 0.25, warn)

        run = c.post("/wosool/runs/from-accounting", headers=M, files=f(acc)).json()
        check("پردازش با اکسل حسابداری", run.get("status") == "OK", run)
        check("ثبت نام فایل حسابداری در پردازش", (run.get("stats") or {}).get("accounting", {}).get("file") == "hesab.xlsx", run.get("stats"))

        inp = load_workbook(io.BytesIO(c.get(f"/wosool/runs/{run['id']}/input", headers=M).content))
        ws = inp["main_sheet_ahmadi"]
        got = [tuple(cell.value for cell in row[:8]) for row in ws.iter_rows(min_row=1, max_row=ws.max_row)]
        check("main_sheet_ahmadi: سرستون + فقط ردیف‌های حسابداری (قبلی‌ها پاک)", got == [
            ("term", "telephone", "date", "price_of_mounth", "state", "name_family", "status", "coach"),
            (1003, 9120000003, "1405/08/01", 25000000, "کارداني ", "علي آزمايشي  14050101001", None, None),
            (1004, 9120000002, "1405/08/05", 30000000, "کارشناسي", "مريم آزمايشي", None, None),
            (1005, "مهر ", "1405/09/01", 20000000, "ديپلم", "رضا آزمايشي", None, None)], got)
        check("قالب مبلغ مثل حسابداری", ws["D2"].number_format == '"ريال"\ #,##0', ws["D2"].number_format)
        check("بقیه‌ی شیت‌ها از خروجی پایه", "main_sheet_ebi" in inp.sheetnames)
        folder = next(p for p in (TMP / "Mossese" / "_وصول مطالبات").iterdir() if any(x.name.startswith("حسابداری - ") for x in p.iterdir()))
        check("اکسل حسابداری کنار ورودی نگه داشته شد", (folder / "حسابداری - hesab.xlsx").is_file())

    print()
    print("همه موفق ✔" if not FAILED else f"✘ {len(FAILED)} شکست")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

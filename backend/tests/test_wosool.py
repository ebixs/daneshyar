"""
D-113: وصول مطالبات داخل سامانه — فقط مالی/مدیر/دسترسی کل؛ پردازش اکسل، خروجی، تاریخچه‌ی داشبورد روی سرور.
داده‌ها ساختگی است.

    python -m tests.test_wosool
"""
import io
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_wo_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import Workbook, load_workbook  # noqa: E402
from openpyxl.worksheet.table import Table  # noqa: E402

from app.main import app  # noqa: E402

FAILED = []
COLS = ["term", "telephone", "date", "price_of_mounth", "state", "name_family", "status", "coach", "counter"]


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:600])
    if not cond:
        FAILED.append(name)


def sample() -> bytes:
    wb = Workbook()
    ebi = wb.active
    ebi.title = "main_sheet_ebi"
    ebi.append(COLS)
    ebi.append([1001, "9120000001", "1405/07/01", 40000000, "", "علی آزمایشی", "", "کارشناس الف", 1])
    ebi.append([1002, "9120000002", "1405/07/05", 30000000, "", "مریم آزمایشی", "قرمز", "", 2])
    ebi.add_table(Table(displayName="EbiTable", ref="A1:I3"))
    ah = wb.create_sheet("main_sheet_ahmadi")
    ah.append(COLS)
    ah.append([1001, "9120000001", "1405/07/01", 40000000, "", "علی آزمایشی", "", "", 1])
    ah.append([1003, "9120000003", "1405/08/01", 25000000, "", "علی آزمایشی", "", "", 3])
    ah.append([1004, "9120000002", "1405/08/05", 30000000, "", "مریم آزمایشی", "", "", 4])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def main():
    with TestClient(app) as c:
        s = c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()
        A = {"Authorization": "Bearer " + s["token"]}
        for u, role in (("k1", "کارشناس"), ("m1", "مالی")):
            c.post("/users", headers=A, json={"full_name": u, "username": u, "role": role, "password": "secret1"})
        K = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "k1", "password": "secret1"}).json()["token"]}
        M = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "m1", "password": "secret1"}).json()["token"]}

        check("کارشناس به وصول دسترسی ندارد", c.get("/wosool/runs", headers=K).status_code == 403
              and c.get("/wosool/dashboard", params={"token": K["Authorization"][7:]}).status_code == 403)
        r = c.post("/wosool/runs", headers=M, files={"file": ("wosool.xlsx", sample(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
        j = r.json()
        check("پردازش مالی انجام شد", r.status_code == 200 and j["status"] == "OK" and j["has_output"], j)
        check("آمار پردازش", j.get("stats", {}).get("new_count") == 2 and j["stats"].get("red_count") == 1, j.get("stats"))
        out = c.get(f"/wosool/runs/{j['id']}/output", headers=M)
        check("دانلود خروجی اکسل", out.status_code == 200 and out.content[:2] == b"PK")
        wb = load_workbook(io.BytesIO(out.content))
        check("خروجی شیت‌ها را دارد", "main_sheet_ebi" in wb.sheetnames and "main_sheet_ahmadi" in wb.sheetnames, wb.sheetnames)
        root = Path(os.environ["FILES_ROOT"]) / "_وصول مطالبات"
        check("ورودی و خروجی روی سرور ذخیره شد", any(root.rglob("wosool.xlsx")) and any((p.parent.name == "Excel") for p in root.rglob("*.xlsx")))
        bad = c.post("/wosool/runs", headers=M, files={"file": ("x.xlsx", b"PK\x03\x04garbage", "application/octet-stream")}).json()
        check("فایل خراب ← پیام خطا، نه از کار افتادن", bad.get("status") == "ERROR" and bad.get("error"), bad)
        check("فهرست پردازش‌ها", len(c.get("/wosool/runs", headers=M).json()) == 2)

        rep = c.post("/wosool/dues.xlsx", headers=M, data={"run_id": str(j["id"]), "date_from": "۱۴۰۵/۰۸/۰۱", "date_to": "1405/08/31"})
        ok = rep.status_code == 200 and rep.content[:2] == b"PK"
        names = []
        if ok:
            ws = load_workbook(io.BytesIO(rep.content)).active
            names = [r[2] for r in ws.iter_rows(min_row=2, values_only=True) if r and isinstance(r[0], int)]
        check("گزارش سررسید از خروجی وصول در بازه‌ی تاریخ", ok and len(names) == 2, (rep.status_code, rep.text[:200] if not ok else names))
        rep2 = c.post("/wosool/dues.xlsx", headers=M, data={"date_from": "1405/07/01", "date_to": "1405/07/03"},
                      files={"file": ("w.xlsx", sample(), "application/octet-stream")})
        ws2 = load_workbook(io.BytesIO(rep2.content)).active if rep2.status_code == 200 else None
        n2 = [r for r in ws2.iter_rows(min_row=2, values_only=True) if r and isinstance(r[0], int)] if ws2 else []
        check("گزارش سررسید از فایل بارگذاری‌شده", len(n2) == 1, rep2.text[:200] if rep2.status_code != 200 else n2)
        check("گزارش سررسید وصول برای کارشناس نیست", c.post("/wosool/dues.xlsx", headers=K, data={}).status_code == 403)

        dash = c.get("/wosool/dashboard", params={"token": M["Authorization"][7:], "run": j["id"]})
        check("داشبورد برای مالی باز می‌شود", dash.status_code == 200 and "RD.save" in dash.text and "static/chart.umd.min.js" in dash.text)
        check("کتابخانه‌های داشبورد از خود سامانه", c.get("/wosool/static/chart.umd.min.js").status_code == 200)
        c.post("/wosool/snapshots", headers=M, json={"ts": 1000, "run_id": j["id"], "data": {"ts": 1000, "totalAmount": 5}})
        c.post("/wosool/snapshots", headers=M, json={"ts": 2000, "run_id": j["id"], "data": {"ts": 2000, "totalAmount": 6}})
        snaps = c.get("/wosool/snapshots", headers=M).json()
        check("یک عکس‌فوری برای هر پردازش (تاریخ ثابت)", len(snaps) == 1 and snaps[0]["data"]["totalAmount"] == 6 and snaps[0]["data"]["ts"] == 1000, snaps)
        check("پاک کردن تاریخچه فقط مدیر", c.delete("/wosool/snapshots", headers=M).status_code == 403 and c.delete("/wosool/snapshots", headers=A).status_code == 200)

        log = c.get("/audit", headers=A, params={"action": "WOSOOL_RUN"}).json()
        check("در گزارش فعالیت: چه کسی پردازش کرد", log["total"] == 2 and log["items"][0]["user_name"] == "m1", log)
        check("حذف پردازش فقط مدیر", c.delete(f"/wosool/runs/{j['id']}", headers=M).status_code == 403
              and c.delete(f"/wosool/runs/{j['id']}", headers=A).status_code == 200)
        perms = c.get("/auth/permissions", headers=K).json()
        check("جدول دسترسی‌ها", perms["my_role"] == "کارشناس" and perms["groups"] and perms["roles"][0] == "کارشناس")
        x = c.get("/audit.xlsx", headers=A)
        check("اکسل گزارش فعالیت", x.status_code == 200 and x.content[:2] == b"PK", x.text[:200])
        check("فیلتر تاریخ گزارش فعالیت", c.get("/audit", headers=A, params={"date_from": "۱۴۰۰/۰۱/۰۱", "date_to": "1499/12/29"}).json()["total"] > 0)
    print()
    if FAILED:
        print("شکست:", FAILED)
        sys.exit(1)
    print("همه موفق ✔")


if __name__ == "__main__":
    main()

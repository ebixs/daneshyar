"""
تست ورود اکسل (با اکسل ساختگی هم‌شکل فایل‌های موسسه، نه داده‌ی واقعی) و خروجی‌های اکسل.

اجرا (از پوشه‌ی backend):
    python -m tests.test_reports
"""
import io
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_rep_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import openpyxl  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:400])
    if not cond:
        FAILED.append(name)


def fake_khadamat() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "تمامی ورودی ها"
    ws.append([None, "تمامی ورودی های موسسه"])
    ws.append([None, "نام ، نام خانوادگی", "اسم", "فامیل", "شماره دانشجویی", "کد ملی", "تاریخ تولد", "دانشگاه", "سال", "ورودی",
               "مقطع", "رشته", "شماره تلفن", "کارشناس", "کارشناس ستادی", "وضعیت", "انتخاب واحد ترم اول"])
    ws.append([None, "علی تستی", "علی", "تستی", 4031234, 12345678, 13800101, "برج آوران", 1403, "بهمن", "کاردانی", "حسابداری", 9120000001, "خانم الف تست", "خانم الف تست", "خدمات", "انجام"])
    ws.append([None, "مریم نمونه", "مریم", "نمونه", None, "0012345679", None, "صنایع", 1402, "مهر", "کاردانی و کارشناسی", "برق", 9120000002, "خانم ب تست", None, "فارق التحصیل", None])
    ws.append([None, "رضا بی‌کد", "رضا", "بی‌کد", None, None, None, None, 1404, "مهر", "کاردانی", None, None, "موسسه", None, "خدمات", None])
    ws.append([None, "سارا مقطع‌عجیب", "سارا", "مقطع‌عجیب", None, "0098765432", None, None, 1404, "مهر", "دکتری", None, None, "قم", None, "انصراف", None])
    s = wb.create_sheet("لیست سنجش مهر 1405")
    s.append(["لیست سنجش مهر 1405"])
    s.append(["ردیف", "نام و نام خانوادگی", "کد موسسه", "کد ملی", "شماره تماس", "شماره پرونده سنجش", "شماره پیگیری سنجش", "شماره شناسنامه", "مقطع", "رشته", "دانشگاه", "کارشناس", "ثبت نام"])
    s.append([1, "علی تستی", None, "0012345678", 9120000001, 111, 222, None, "کارشناسی", "حسابداری", "علمی کاربردی", "خانم الف تست", "انجام شد"])
    s.append([2, "کاوه تازه", "کد ندارد", "0011111111", 9120000003, None, None, None, "کاردانی", "برق", " غیر انتفاعی - علمی کاربردی", "خانم ب تست", "کنسل"])
    s.append([3, "کیان کددار", 14050102005, "0033333333", 9120000005, 7, 8, 4411, "کاردانی", "برق", "علمی کاربردی", "خانم ب تست", "انجام شد"])
    a = wb.create_sheet("لیست ثبت نامی های ارشد 405")
    a.append(["لیست سنجش های انجام شده ارشد 405"])
    a.append(["ردیف", "نام و نام خانوادگی", "رشته", "شماره تماس", "کد ملی", "شماره پرونده", "شماره شناسنامه", "نتیجه"])
    a.append([1, "نیما ارشدی", "معماری", 9120000004, "0022222222", 5600057, 1, "مجازشم"])
    buf = io.BytesIO(); wb.save(buf); return buf.getvalue()


def fake_codes() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "403"
    ws.append([None, "داوطلبان ستادی بایگانی ۱۴۰3"])
    ws.append([None, "ردیف", "مقطع", "نام ،نام خانوادگی", "کد داوطلب", "شناسنامه صفحه اول", "شناسنامه صفحه توضيحات", "كارت ملي", "پايان خدمت", " مدرك تحصيلي", "فرم ثبت نام"])
    ws.append([None, 1, "کاردانی", "علی تستی", "14030202001", "دارد", "دارد", "دارد", "ندارد", "دارد", "دارد"])
    ws.append([None, 2, "کارشناسی", "ناشناس محض", "14030103002", None, None, None, None, None, None])
    buf = io.BytesIO(); wb.save(buf); return buf.getvalue()


def main():
    with TestClient(app) as c:
        s = c.post("/auth/setup", json={"full_name": "مدیر سامانه", "username": "admin", "password": "secret1"}).json()
        c.headers["Authorization"] = "Bearer " + s["token"]
        files = [("files", ("خدمات.xlsx", fake_khadamat(), "application/octet-stream")),
                 ("files", ("بایگانی.xlsx", fake_codes(), "application/octet-stream"))]
        r = c.post("/reports/import", data={"apply": "false"}, files=files)
        check("پیش‌نمایش ورود", r.status_code == 200, r.text)
        rep = r.json()
        check("پیش‌نمایش چیزی ذخیره نکرد", c.get("/cases").json()["total"] == 0)
        check("پیش‌نمایش: ۵ شخص (D-153: بی‌کدملی و مقطع ناشناخته هم)، ۴ پرونده‌ی خدمات + ۱ «در سنجش» از کد لیست سنجش", rep["counts"].get("شخص جدید") == 5 and rep["counts"].get("پرونده‌ی جدید") == 4 and rep["counts"].get("پرونده‌ی «در سنجش» از لیست سنجش") == 1, rep["counts"])
        check("هشدار بی‌کدملی و مقطع ناشناخته", sum("کد ملی معتبر ندارد" in w["message"] for w in rep["warnings"]) == 1 and any("دکتری" in w["message"] for w in rep["warnings"]), rep["warnings"])
        check("کد بدون تطبیق گزارش شد", len(rep["unmatched_codes"]) == 1 and rep["unmatched_codes"][0]["code"] == "14030103002", rep["unmatched_codes"])

        r = c.post("/reports/import", data={"apply": "true"}, files=files)
        check("ورود واقعی", r.status_code == 200 and r.json()["applied"], r.text)
        lst = c.get("/cases", params={"status": "ACTIVE"}).json()
        ali = next((i for i in lst["items"] if i["full_name"] == "علی تستی"), None)
        check("کد ملی صفر اول درست شد + کد نشست", ali and ali["national_id"] == "0012345678" and ali["institute_code"] == "14030202001", ali)
        check("فارغ‌التحصیل‌ها", c.get("/cases", params={"status": "GRADUATED"}).json()["total"] == 1)
        docs = c.get(f"/cases/{ali['id']}/documents").json()
        check("مدارک بایگانی «دارد» → تأییدشده", {d["doc_type"]: d["status"] for d in docs}.get("کارت ملی") == "VERIFIED", docs)
        periods = c.get("/sanjesh/periods").json()
        check("دو دوره‌ی سنجش (عادی + ارشد)", len(periods) == 2 and any(p["season"] == "سالانه_ارشد" for p in periods), periods)
        ar = next(p for p in periods if p["season"] == "سالانه_ارشد")
        e = c.get(f"/sanjesh/periods/{ar['id']}/entries").json()
        check("نتیجه‌ی «مجازشم» آمد", e and e[0]["result"] == "مجازشم", e)
        normal = next(p for p in periods if p["season"] != "سالانه_ارشد")
        e = c.get(f"/sanjesh/periods/{normal['id']}/entries").json()
        kian = next(x for x in e if x["full_name"] == "کیان کددار")
        check("کد موسسه‌ی لیست سنجش → پرونده‌ی «در سنجش» با همان کد", kian["case_code"] == "14050102005" and kian["case_status"] == "SANJESH", kian)
        check("ردیف بی‌کد «کد موسسه ندارد» می‌ماند", next(x for x in e if x["full_name"] == "کاوه تازه")["case_id"] is None)
        check("کنسل + هردو نظام", any(x["registration_status"] == "کنسل_کرده" and x["education_system"] == "هردو" for x in e), e)
        r = c.post("/reports/import", data={"apply": "true"}, files=files)
        check("ورود دوباره تکراری نمی‌سازد", sum(c.get("/cases").json()["counts"].values()) == 5 and r.json()["counts"].get("شخص جدید") is None, r.json()["counts"])

        for path in ("/reports/cases.xlsx", f"/reports/sanjesh/{normal['id']}.xlsx", "/reports/installments.xlsx", "/reports/missing-docs.xlsx"):
            r = c.get(path)
            ok = r.status_code == 200 and r.content[:2] == b"PK"
            if ok:
                ws = openpyxl.load_workbook(io.BytesIO(r.content)).active
                ok = ws.sheet_view.rightToLeft and ws.max_row >= 1
            check(f"خروجی {path}", ok, r.text[:200])
        ws = openpyxl.load_workbook(io.BytesIO(c.get("/reports/cases.xlsx").content)).active
        check("لیست خدمات همه‌ی وضعیت‌ها", ws.max_row == 6, ws.max_row)

        z = c.post("/users", json={"full_name": "ک", "username": "kk", "role": "کارشناس", "password": "secret1"}).json()
        tok = c.post("/auth/login", json={"username": "kk", "password": "secret1"}).json()["token"]
        r = c.post("/reports/import", data={"apply": "false"}, files=files, headers={"Authorization": "Bearer " + tok})
        check("کارشناس ورود اکسل ندارد", r.status_code == 403)
        r = c.post("/reports/import", data={"apply": "false"}, files=[("files", ("x.csv", b"a,b", "text/csv"))])
        check("فقط xlsx", r.status_code == 422)

    print()
    if FAILED:
        print("شکست:", FAILED)
        sys.exit(1)
    print("همه‌ی تست‌های گزارش و ورود اکسل موفق بود ✔")


if __name__ == "__main__":
    main()

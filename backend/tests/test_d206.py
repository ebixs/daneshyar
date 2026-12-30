"""
D-206: سیستم امتحانات — افزودن از پرونده، دو حالت جدا (آنلاین/حضوری)، مسئول فقط با مدیر/دسترسی کل،
تأیید پرداخت، رمزها فقط برای مسئول/مدیر/دسترسی کل، سبز کردن امتحان و قرمزِ تاریخ‌گذشته فقط با دسترسی کل.
    python -m tests.test_d206
"""
import io
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_206_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["EXCEL_WRITEBACK"] = "0"
os.environ["AUTO_BACKUP"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import load_workbook  # noqa: E402

from app import models, services  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.routers import exams  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:400])
    if not cond:
        FAILED.append(name)


def main():
    with TestClient(app) as c:
        s = c.post("/auth/setup", json={"full_name": "کل", "username": "admin", "password": "secret1"}).json()
        H = {"Authorization": "Bearer " + s["token"]}
        me = s["user"]["id"]
        mk = lambda name, role, un: c.post("/users", headers=H, json={"full_name": name, "role": role, "username": un, "password": "secret1"}).json()["id"]  # noqa: E731
        k1, mgr, fin = mk("کارشناس یک", "کارشناس", "k1"), mk("مدیر", "مدیر", "m1"), mk("حسابدار", "مالی", "f1")
        tok = lambda un: {"Authorization": "Bearer " + c.post("/auth/login", json={"username": un, "password": "secret1"}).json()["token"]}  # noqa: E731
        K, M, F = tok("k1"), tok("m1"), tok("f1")

        p = c.post("/people", headers=H, json={"first_name": "علی", "last_name": "امتحانی", "national_id": "0012345678"}).json()
        cid = c.post("/cases", headers=H, json={"person_id": p["id"], "level": "06", "education_system": "غیرانتفاعی", "advisor_id": me}).json()["id"]

        r = c.post("/exams", headers=H, json={"case_id": cid, "year": 1405, "term": "مهر"})
        check("افزودن به مهر ۱۴۰۵", r.status_code == 200, r.text)
        check("تکراری ← ۴۰۹", c.post("/exams", headers=H, json={"case_id": cid, "year": 1405, "term": "مهر"}).status_code == 409)
        check("سال قبل از ۱۴۰۵ ← ۴۲۲", c.post("/exams", headers=H, json={"case_id": cid, "year": 1404, "term": "مهر"}).status_code == 422)
        check("ترم‌های پرونده", c.get(f"/exams/case/{cid}", headers=H).json() == [{"year": 1405, "term": "مهر"}])

        lst = c.get("/exams", headers=H, params={"year": 1405, "term": "مهر"}).json()
        check("فردا", lst["tomorrow"] > lst["today"] and len(lst["tomorrow"]) == 10, lst["tomorrow"])
        check("سال‌ها تا ۱۴۱۰", c.get("/exams/terms", headers=H).json()["years"][-1] >= 1410)
        check("حالت پیش‌فرض آنلاین", lst["mode"] == "online" and len(lst["items"]) == 1, lst)
        eid = lst["items"][0]["id"]

        check("کارشناس مسئول تعیین نمی‌کند", c.patch(f"/exams/{eid}", headers=K, json={"responsible_id": k1}).status_code in (403, 404))
        check("مدیر مسئول را تعیین می‌کند", c.patch(f"/exams/{eid}", headers=M, json={"responsible_id": k1}).status_code == 200)
        r = c.patch(f"/exams/{eid}", headers=K, json={"paid_amount": 2500000, "relyn_user": "u123", "relyn_pass": "p@ss", "hamava_user": "h1"})
        check("مسئول مبلغ و رمز را می‌نویسد", r.status_code == 200 and r.json()["relyn_pass"] == "p@ss", r.text)
        lf = c.get("/exams", headers=F, params={"year": 1405, "term": "مهر"}).json()["items"][0]
        check("مالی رمز را نمی‌بیند", lf["relyn_pass"] is None and lf["has_relyn"], lf)
        check("مالی نمی‌تواند رمز بنویسد", c.patch(f"/exams/{eid}", headers=F, json={"relyn_pass": "x"}).status_code == 403)
        check("کارشناس پرداخت را تأیید نمی‌کند", c.put(f"/exams/{eid}/payment", headers=K, json={"status": "APPROVED"}).status_code == 403)
        check("مالی پرداخت را تأیید می‌کند", c.put(f"/exams/{eid}/payment", headers=F, json={"status": "APPROVED"}).status_code == 200)
        c.patch(f"/exams/{eid}", headers=K, json={"paid_amount": 3000000})
        lst = c.get("/exams", headers=H, params={"year": 1405, "term": "مهر"}).json()
        check("مبلغ تازه ← دوباره منتظر تأیید", lst["items"][0]["payment_status"] is None)

        today = services.today_jalali_str()
        y = int(today[:4])
        c.post(f"/exams/{eid}/items", headers=K, json={"title": "ریاضی", "date": f"{y + 1}/01/10", "time": "۱۰:۳۰"})
        c.post(f"/exams/{eid}/items", headers=K, json={"title": "فیزیک", "date": f"{y + 1}/01/05", "time": "8"})
        c.post(f"/exams/{eid}/items", headers=H, json={"title": "ادبیات", "date": f"{y - 1}/01/05"})
        it = c.get("/exams", headers=H, params={"year": 1405, "term": "مهر"}).json()["items"][0]["items"]
        check("امتحان‌ها به ترتیب تاریخ", [i["title"] for i in it] == ["ادبیات", "فیزیک", "ریاضی"], it)
        check("ساعت فارسی خوانده شد", it[2]["time"] == "10:30" and it[1]["time"] == "08:00", it)
        check("تاریخ‌گذشته‌ی سبزنشده = قرمز", it[0]["state"] == "overdue", it)
        check("مسئول سبز می‌کند", c.put(f"/exams/items/{it[1]['id']}/done", headers=K, json={"done": True}).status_code == 200)
        check("مسئول قرمز را سبز نمی‌کند", c.put(f"/exams/items/{it[0]['id']}/done", headers=K, json={"done": True}).status_code == 403)
        check("مدیر هم قرمز را سبز نمی‌کند", c.put(f"/exams/items/{it[0]['id']}/done", headers=M, json={"done": True}).status_code == 403)
        check("دسترسی کل قرمز را سبز می‌کند", c.put(f"/exams/items/{it[0]['id']}/done", headers=H, json={"done": True}).status_code == 200)
        check("مالی سبز نمی‌کند", c.put(f"/exams/items/{it[2]['id']}/done", headers=F, json={"done": True}).status_code == 403)
        it = c.get("/exams", headers=H, params={"year": 1405, "term": "مهر"}).json()["items"][0]["items"]
        check("وضعیت‌ها", [i["state"] for i in it] == ["done", "done", "pending"], it)

        # D-207: روز هفته و خروجی اکسل
        check("روز هفته", exams.weekday_fa("1405/01/01") == "شنبه", exams.weekday_fa("1405/01/01"))
        q = {"year": 1405, "term": "مهر"}
        book = lambda h, **kw: load_workbook(io.BytesIO(c.get("/exams/export.xlsx", headers=h, params={**q, **kw}).content))  # noqa: E731
        text = lambda wb: " ".join(str(v) for ws in wb for row in ws.iter_rows(values_only=True) for v in row if v)  # noqa: E731
        wb = book(H)
        check("اکسل همه: شیت همه، برنامه و هر مسئول", wb.sheetnames == ["همه", "برنامه امتحان‌ها", "کارشناس یک"], wb.sheetnames)
        check("برنامه به ترتیب تاریخ", [r[4] for r in wb["برنامه امتحان‌ها"].iter_rows(min_row=2, values_only=True)] == ["ادبیات", "فیزیک", "ریاضی"])
        check("رمز به‌صورت پیش‌فرض در اکسل نیست", "p@ss" not in text(wb))
        check("رمز با درخواست صریح", "p@ss" in text(book(K, secrets=True)))
        check("مالی حتی با درخواست رمز نمی‌گیرد", "p@ss" not in text(book(F, secrets=True)))
        check("اکسل یک مسئول", book(H, responsible=str(k1)).sheetnames == ["کارشناس یک", "برنامه امتحان‌ها"])
        check("مسئول بدون دانشجو ← ۴۰۴", c.get("/exams/export.xlsx", headers=H, params={**q, "responsible": str(fin)}).status_code == 404)
        check("بدون ورود ← ۴۰۱", c.get("/exams/export.xlsx", params=q).status_code == 401)

        # D-209: تقویم چاپی (فقط آنلاین)
        with SessionLocal() as db:
            db.add(models.ServicePeriod(case_id=cid, entry_year=1405, entry_term="مهر", level="06", accepted_university="دانشگاه نمونه", major="حسابداری"))
            db.commit()
        cal = lambda h, **kw: c.get("/exams/calendar.xlsx", headers=h, params={**q, **kw})  # noqa: E731
        wb = load_workbook(io.BytesIO(cal(H).content))
        ws = wb["کارشناس یک"]
        check("تقویم: یک شیت برای هر مسئول", wb.sheetnames == ["کارشناس یک"], wb.sheetnames)
        check("تقویم: تعداد دانشجو و امتحان", "1 دانشجو، 3 امتحان" in ws["A2"].value, ws["A2"].value)
        check("تقویم: نام، دانشگاه، رشته، رمز ریلاین و امتحان", [x.value for x in ws[4]][1:7] == ["علی امتحانی", "دانشگاه نمونه", "حسابداری", "u123", "p@ss", "ادبیات"], [x.value for x in ws[4]])
        check("تقویم: خانه‌های دانشجو ادغام و ساعت هر امتحان جدا", "B4:B6" in {str(m) for m in ws.merged_cells.ranges} and ws["J6"].value == "10:30")
        check("تقویم یک مسئول", load_workbook(io.BytesIO(cal(K, responsible=str(k1)).content)).sheetnames == ["کارشناس یک"])
        t = text(load_workbook(io.BytesIO(cal(F).content)))
        check("تقویم: مالی رمز را نمی‌گیرد", "p@ss" not in t and "u123" not in t and "ثبت شده" in t)
        check("تقویم: مسئول بدون دانشجو ← ۴۰۴، بدون ورود ← ۴۰۱", cal(H, responsible=str(fin)).status_code == 404 and cal({}).status_code == 401)

        check("کارشناس حالت را عوض نمی‌کند", c.put("/exams/mode", headers=K, json={"year": 1405, "term": "مهر", "mode": "inperson"}).status_code == 403)
        check("حضوری", c.put("/exams/mode", headers=M, json={"year": 1405, "term": "مهر", "mode": "inperson"}).status_code == 200)
        lst = c.get("/exams", headers=H, params={"year": 1405, "term": "مهر"}).json()
        ip = lst["items"][0]
        check("حضوری خالی نشان داده می‌شود", lst["mode"] == "inperson" and ip["paid_amount"] is None and not ip["items"] and not ip["has_relyn"], ip)
        check("حضوری ریز امتحان ندارد", c.post(f"/exams/{ip['id']}/items", headers=H, json={"title": "x", "date": "1405/10/10"}).status_code == 409)
        check("اکسل حضوری", "همه" in book(H).sheetnames and "برنامه امتحان‌ها" not in book(H).sheetnames)
        check("تقویم در حضوری ← ۴۰۹", cal(H).status_code == 409)
        check("حضوری ✅", c.put(f"/exams/{ip['id']}/done", headers=H, json={"done": True}).status_code == 200)
        c.put("/exams/mode", headers=M, json={"year": 1405, "term": "مهر", "mode": "online"})
        on = c.get("/exams", headers=H, params={"year": 1405, "term": "مهر"}).json()["items"][0]
        check("برگشت به آنلاین: داده سر جایش است", on["paid_amount"] == 3000000 and len(on["items"]) == 3 and on["relyn_user"] == "u123", on)

        r = c.post(f"/exams/{eid}/files/entry_card", headers=K, files={"file": ("card.pdf", b"%PDF-1.4 test", "application/pdf")})
        check("بارگذاری برگه‌ی ورود به جلسه", r.status_code == 200, r.text)
        check("دریافت فایل", c.get(f"/exams/{eid}/files/entry_card", headers=H).status_code == 200)
        check("حذف از لیست فقط مدیر", c.delete(f"/exams/{eid}", headers=K).status_code == 403)
        check("حذف از لیست", c.delete(f"/exams/{eid}", headers=M).status_code == 200
              and not c.get("/exams", headers=H, params={"year": 1405, "term": "مهر"}).json()["items"])

    if FAILED:
        print("شکست:", FAILED)
        sys.exit(1)
    print("D-206 همه موفق ✔")


if __name__ == "__main__":
    main()

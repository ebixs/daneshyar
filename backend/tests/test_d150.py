"""
D-150: خروجی اکسل فیلترشده‌ی سنجش و پرونده‌های در حال خدمت. داده‌ها ساختگی است.

    python -m tests.test_d146
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_150_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["EXCEL_WRITEBACK"] = "0"
os.environ["AUTO_BACKUP"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from io import BytesIO  # noqa: E402

from openpyxl import Workbook, load_workbook  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import SessionLocal  # noqa: E402
from app.importer import Importer  # noqa: E402
from app.main import app  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:600])
    if not cond:
        FAILED.append(name)


HEADER = ["نام و نام خانوادگی", "کد ملی", "سال تولد", "کد موسسه", "شماره دانشجویی/دانش‌آموزی", "موسسه/نمایندگی",
          "مقطع", "نظام آموزشی", "دانشگاه", "سال", "ورودی", "وضعیت", "کارشناس", "کارشناس ستادی", "مدارک ناقص",
          "تأیید مالی", "تأیید مدیر"]


def services_book(path):
    wb = Workbook()
    ws = wb.active
    ws.title = "لیست خدمات"
    ws.append(HEADER)
    ws.append(["علی تست", "TMP000011", None, None, "9901", "موسسه", "کارشناسی", "غیرانتفاعی", "واحد الف", 1404, "بهمن",
               "خدمات", "خانم تست", "خانم تست", None, "تأیید", "تأیید"])
    ws.append(["رضا تست", "TMP000012", None, None, None, "موسسه", "کاردانی", "علمی‌کاربردی", "واحد ب", 1403, "مهر",
               "خدمات", "خانم تست", "خانم تست", None, "تأیید", "تأیید"])
    wb.save(path)


def xl(r):
    return load_workbook(BytesIO(r.content)).active


def main():
    path = TMP / "services.xlsx"
    services_book(path)
    with TestClient(app) as c:
        A = {"Authorization": "Bearer " + c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()["token"]}
        me = c.get("/auth/me", headers=A).json()["id"]
        c.post("/users", headers=A, json={"full_name": "other", "username": "other", "role": "کارشناس", "password": "secret1"})
        O = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "other", "password": "secret1"}).json()["token"]}
        with SessionLocal() as db:
            Importer(db, apply=True).run([path])

        # ---- در حال خدمت
        o = c.get("/reports/filtered/options", headers=A, params={"source": "services"}).json()
        check("در حال خدمت: دو پرونده‌ی فعال", o["total"] == 2 and o["count"] == 2, o)
        lv = {x["value"] for x in o["options"]["levels"]}
        check("گزینه‌های مقطع از داده", lv == {"کارشناسی", "کاردانی"}, o["options"]["levels"])
        o2 = c.get("/reports/filtered/options", headers=A, params={"source": "services", "terms": "بهمن", "years": "1404"}).json()
        check("فیلتر ورودی و سال", o2["count"] == 1, o2)
        o3 = c.get("/reports/filtered/options", headers=A, params={"source": "services", "universities": "واحد الف|واحد ب"}).json()
        check("چند مقدار در یک فیلتر = «یا»", o3["count"] == 2, o3)
        r = c.get("/reports/filtered.xlsx", headers=A, params={"source": "services", "levels": "کارشناسی", "title": "دانشجویان کارشناسی"})
        check("اکسل خدمات ساخته شد", r.status_code == 200, r.text[:200])
        ws = xl(r)
        check("تیتر در ردیف اول، ادغام‌شده روی هشت ستون", ws["A1"].value == "دانشجویان کارشناسی" and "A1:H1" in {str(m) for m in ws.merged_cells.ranges}, ws.merged_cells.ranges)
        check("تیتر B Nazanin، بولد، بزرگ و وسط‌چین", ws["A1"].font.name == "B Nazanin" and ws["A1"].font.b and ws["A1"].font.sz >= 16
              and ws["A1"].alignment.horizontal == "center", (ws["A1"].font.name, ws["A1"].font.sz))
        head = [ws.cell(row=2, column=i).value for i in range(1, 9)]
        check("فقط هشت ستون خواسته‌شده (D-196: + دانشگاه)", head == ["نام و نام خانوادگی", "شماره ملی", "شماره دانشجویی", "شماره تماس", "دانشگاه", "رشته", "مقطع", "سال و نیم‌سال ورود"]
              and ws.max_column == 8, head)
        check("ردیف داده", ws["A3"].value == "علی تست" and ws["B3"].value == "TMP000011" and ws["G3"].value == "کارشناسی"
              and ws["H3"].value == "بهمن 1404" and ws["E3"].value, [c.value for c in ws[3]])
        check("ردیف آخر: جمع دانشجویان", ws.max_row == 4 and ws["A4"].value == "جمع دانشجویان: 1 نفر", ws["A4"].value)
        check("کاربر بی‌ربط پرونده‌ی کسی را نمی‌بیند", c.get("/reports/filtered/options", headers=O, params={"source": "services"}).json()["total"] == 0)

        # ---- سنجش
        per = c.post("/sanjesh/periods", headers=A, json={"title": "سنجش مهر ۱۴۰۵", "season": "مهر"}).json()
        nids = iter(["0012345911", "0012345920", "0012345938", "0012345946"])

        def ent(name, level, system, **kw):
            return c.post(f"/sanjesh/periods/{per['id']}/entries", headers=A, json={
                "full_name": name, "national_id": next(nids), "phone": "09121234567", "level": level, "advisor_id": me,
                "education_system": system, "registration_status": "انجام_شد", **kw}).json()

        res = lambda e, **kw: c.post(f"/sanjesh/entries/{e['id']}/result", headers=A, params=kw)  # noqa: E731
        a = ent("الف قبول", "02", "علمی‌کاربردی", majors=["حسابداری"])
        res(a, result="مجاز", accepted_university="صنایع")
        b = ent("ب مردود", "02", "غیرانتفاعی", majors=["کامپیوتر"])
        res(b, result="غیرمجاز")
        d = ent("د هردو", "03", "هردو", majors=["حقوق"], majors_ak=["حسابداری"])
        res(d, result2="مردود")
        res(d, result="مجاز", accepted_university="صنایع", side="ak")
        ent("ه کنسل", "03", "غیرانتفاعی", registration_status="کنسل_کرده")

        P = {"source": "sanjesh", "period_id": per["id"]}
        o = c.get("/reports/filtered/options", headers=A, params=P).json()
        check("سنجش: کنسل‌کرده نمی‌آید", o["total"] == 3, o)
        rs = {x["value"]: x["count"] for x in o["options"]["results"]}
        check("گزینه‌ی نتیجه با تعداد", rs.get("قبول") == 2 and rs.get("مردود") == 2, rs)
        q = c.get("/reports/filtered/options", headers=A, params={**P, "results": "قبول"}).json()
        check("فقط قبولی‌ها", q["count"] == 2, q)
        q = c.get("/reports/filtered/options", headers=A, params={**P, "results": "قبول", "systems": "غیرانتفاعی"}).json()
        check("«هردو» با نتیجه‌ی همان نظام فیلتر می‌شود (قبول غیرانتفاعی = ۰)", q["count"] == 0, q)
        q = c.get("/reports/filtered/options", headers=A, params={**P, "results": "مردود", "systems": "غیرانتفاعی"}).json()
        check("مردودی غیرانتفاعی = ۲", q["count"] == 2, q)
        q = c.get("/reports/filtered/options", headers=A, params={**P, "majors": "حسابداری", "results": "قبول"}).json()
        check("فیلتر رشته", q["count"] == 2, q)
        r = c.get("/reports/filtered.xlsx", headers=A, params={**P, "results": "قبول"})
        ws = xl(r)
        names = [ws.cell(row=i, column=1).value for i in range(3, ws.max_row)]
        check("اکسل سنجش: قبولی‌ها", sorted(names) == ["الف قبول", "د هردو"], names)
        row_d = next(i for i in range(3, ws.max_row) if ws.cell(row=i, column=1).value == "د هردو")
        check("D-196: دانشگاه قبولی در خروجی سنجش", ws.cell(row=row_d, column=5).value == "صنایع", ws.cell(row=row_d, column=5).value)
        check("رشته‌ی همان ثبت‌نامِ قبول‌شده", ws.cell(row=row_d, column=6).value == "حسابداری", ws.cell(row=row_d, column=6).value)
        check("سال و نیم‌سال از عنوان دوره", ws.cell(row=row_d, column=8).value == "مهر 1405", ws.cell(row=row_d, column=8).value)
        check("تیتر پیش‌فرض از عنوان دوره", ws["A1"].value == "لیست سنجش مهر ۱۴۰۵", ws["A1"].value)
        check("جمع دانشجویان", ws.cell(row=ws.max_row, column=1).value == "جمع دانشجویان: 2 نفر")
        check("بدون دوره ← ۴۰۴", c.get("/reports/filtered/options", headers=A, params={"source": "sanjesh"}).status_code == 404)

    print("\nFAILED:" if FAILED else "\nهمه‌ی تست‌ها گذشت.", FAILED or "")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

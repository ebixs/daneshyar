"""
D-137: کد ملی موقت (TMP) در فایل «لیست خدمات» پذیرفته می‌شود و پرونده‌ی فعال می‌سازد؛
داشبورد فهرست پرونده‌های ناقص را با دلیلشان نشان می‌دهد.
داده‌ها ساختگی است.

    python -m tests.test_d137
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_137_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["EXCEL_WRITEBACK"] = "0"
os.environ["AUTO_BACKUP"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from openpyxl import Workbook  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import models  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.importer import Importer  # noqa: E402
from app.main import app  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:400])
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
    ws.append(["سمیه تست", "TMP000001", None, None, None, "موسسه", "کارشناسی", None, "واحد تست", 1404, "بهمن",
               "خدمات", "خانم تست", "خانم تست", None, "تأیید", "تأیید"])
    # نام خالی: شخص با کد ملی موقت ساخته می‌شود و نام‌هایش خالی می‌ماند (نه «؟»)
    ws.append([None, "TMP000002", None, None, None, "موسسه", "کارشناسی", None, "واحد تست", 1404, "مهر",
               "خدمات", "خانم تست", "خانم تست", None, "تأیید", "تأیید"])
    wb.save(path)


def main():
    path = TMP / "services.xlsx"
    services_book(path)
    with TestClient(app) as c:
        A = {"Authorization": "Bearer " + c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()["token"]}
        with SessionLocal() as db:
            Importer(db, apply=True).run([path])
        with SessionLocal() as db:
            p = db.query(models.Person).filter_by(national_id="TMP000001").first()
            check("کد ملی موقت از فایل خدمات پذیرفته شد", p is not None, "no person")
            check("نام و فامیل از ستون «نام و نام خانوادگی» جدا شد",
                  p is not None and (p.first_name, p.last_name) == ("سمیه", "تست"), p and (p.first_name, p.last_name))
            p2 = db.query(models.Person).filter_by(national_id="TMP000002").first()
            check("شخص بدون نام ساخته شد و نام‌هایش خالی است", p2 is not None and (p2.first_name, p2.last_name) == ("", ""), p2 and (p2.first_name, p2.last_name))
            check("پرونده‌ی فعال با کد ملی موقت ساخته شد",
                  p is not None and db.query(models.Case).filter_by(person_id=p.id, status="ACTIVE").count() == 1)
        with SessionLocal() as db:
            Importer(db, apply=True).run([path])
        with SessionLocal() as db:
            n = db.query(models.Person).filter_by(national_id="TMP000001").count()
            check("ورود دوباره شخص تکراری نمی‌سازد", n == 1, n)
            check("هیچ نام «؟» ساخته نشد", db.query(models.Person).filter(models.Person.first_name == "؟").count() == 0)

        s = c.get("/dashboard/summary", headers=A)
        check("داشبورد باز می‌شود", s.status_code == 200, s.status_code)
        pc = s.json().get("problem_cases", {})
        check("پرونده‌ی کد ملی موقت در فهرست ناقص‌ها است", pc.get("total", 0) >= 1, pc)
        item = next((i for i in pc.get("items", []) if i["national_id"] == "TMP000001"), None)
        check("دلیل «کد ملی موقت» نوشته شده", item is not None and "کد ملی موقت" in item["reasons"], item)
        check("دلیل «کد موسسه ندارد» نوشته شده", item is not None and "کد موسسه ندارد" in item["reasons"], item)
        check("هر ردیف شناسه‌ی پرونده دارد", item is not None and isinstance(item["case_id"], int), item)

    print("\nFAILED:" if FAILED else "\nهمه‌ی تست‌ها گذشت.", FAILED or "")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

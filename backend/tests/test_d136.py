"""
D-136: دیپلم/مهارتی که فقط در بایگانی اکسل است (نام + کد موسسه) مستقیم پرونده‌ی «فعال» (خدمات) می‌گیرد،
با کد ملی موقت؛ ورود دوباره تکراری نمی‌سازد؛ کد ملی واقعی فقط از مسیر کد ملی موقت عوض می‌شود.
داده‌ها ساختگی است.

    python -m tests.test_d136
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_136_"))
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


def archive_book(path):
    wb = Workbook()
    ws = wb.active
    ws.title = "داوطلبان ستادی بایگانی 1405"
    ws.append(["داوطلبان ستادی بایگانی 1405"])
    ws.append(["ردیف", "عضو پروژه", "مقطع", "نام ،نام خانوادگی", "کد داوطلب", "شناسنامه صفحه اول", "کارت ملی"])
    ws.append([1, None, "دیپلم", "سامان نمونه", 14050101001, "دارد", "دارد"])
    ws.append([2, None, "دیپلم", "پیمان آزما", 14050101002, "ندارد", "دارد"])
    ws.append([3, None, "کارشناسی", "نفر بی‌پرونده", 14050103099, "ندارد", "ندارد"])
    wb.save(path)


def main():
    path = TMP / "archive.xlsx"
    archive_book(path)
    with TestClient(app) as c:
        A = {"Authorization": "Bearer " + c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()["token"]}
        with SessionLocal() as db:
            r1 = Importer(db, apply=True).run([path])
        with SessionLocal() as db:
            case = db.query(models.Case).filter_by(institute_code="14050101001").first()
            check("دیپلم بایگانی پرونده‌ی فعال گرفت", case is not None and case.status == "ACTIVE" and case.level == "01", case and (case.status, case.level))
            check("کد ملی موقت گذاشته شد", case and case.person.national_id == "TMP14050101001", case and case.person.national_id)
            check("نام و نام خانوادگی جدا شد", case and (case.person.first_name, case.person.last_name) == ("سامان", "نمونه"))
            check("مدارک پرونده ساخته شد", case and len(case.documents) > 0, case and len(case.documents))
            check("کارشناسی بی‌پرونده ساخته نشد", db.query(models.Case).filter_by(institute_code="14050103099").first() is None)
            pid = case.person_id
        with SessionLocal() as db:
            r2 = Importer(db, apply=True).run([path])
        with SessionLocal() as db:
            n = db.query(models.Case).filter_by(institute_code="14050101001").count()
            check("ورود دوباره پرونده‌ی تکراری نمی‌سازد", n == 1, n)
        check("گزارش ورود اول پرونده‌ی دیپلم را شمرد", r1["counts"].get("پرونده‌ی دیپلم/مهارت از بایگانی (فعال)") == 2, r1["counts"])
        check("ورود دوم: دیگر چیزی نساخت", "پرونده‌ی دیپلم/مهارت از بایگانی (فعال)" not in r2["counts"], r2["counts"])

        bad = c.post(f"/people/{pid}/national-id", headers=A, json={"national_id": "123"})
        check("کد ملی ناقص رد می‌شود", bad.status_code == 422, bad.status_code)
        short = c.post(f"/people/{pid}/national-id", headers=A, json={"national_id": "123456789"})
        check("کد ۹ رقمی (صفر اول حذف‌شده) ۱۰ رقمی می‌شود", short.status_code == 200 and short.json()["national_id"] == "0123456789", short.text[:200])
        bad_short = c.post(f"/people/{pid}/national-id", headers=A, json={"national_id": "1234567"})
        check("کد کمتر از ۸ رقم رد می‌شود", bad_short.status_code == 422, bad_short.status_code)
        again = c.post(f"/people/{pid}/national-id", headers=A, json={"national_id": "0012345680"})
        check("کد ملی قطعی با کد نامعتبر (رقم کنترل غلط) عوض نمی‌شود", again.status_code == 409, again.status_code)
        lst = c.get("/cases?status=ACTIVE", headers=A).json()
        codes = [it.get("institute_code") for it in lst.get("items", [])]
        check("در لیست خدمات (فعال) دیده می‌شود", "14050101001" in codes, codes)
        with SessionLocal() as db:
            rows = [(x.id, x.person_id) for x in db.query(models.Case).filter_by(institute_code="14050101001")]
        bad_pages = []
        for cid, p_id in rows:
            for path in (f"/cases/{cid}", f"/cases/{cid}/summary", f"/people/{p_id}", f"/people/{p_id}/cases", f"/cases/{cid}/documents"):
                rr = c.get(path, headers=A)
                if rr.status_code >= 400:
                    bad_pages.append((path, rr.status_code))
        check("صفحه‌ی پرونده و شخص کد موقت خطا نمی‌دهد (GET)", not bad_pages, bad_pages)
        other = c.post("/people/999999/national-id", headers=A, json={"national_id": "0012345681"})
        check("شخص ناموجود ۴۰۴", other.status_code == 404, other.status_code)

    print()
    if FAILED:
        print("شکست:", FAILED)
        sys.exit(1)
    print("همه موفق ✔")


if __name__ == "__main__":
    main()

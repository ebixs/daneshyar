"""
D-114: شماره‌ی پیگیری و پرونده‌ی سنجش از اکسل (نام‌های مختلف سرستون، عدد بزرگ اکسل، پر کردن جای خالی در ورود دوباره).
داده‌ها ساختگی است.

    python -m tests.test_import_tracking
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_it_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from openpyxl import Workbook  # noqa: E402

from app import models  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.importer import Importer  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:400])
    if not cond:
        FAILED.append(name)


def book(path, track_header, rows):
    wb = Workbook()
    ws = wb.active
    ws.title = "لیست سنجش مهر 1405"
    ws.append(["لیست سنجش 1405"])
    ws.append(["ردیف", "نام و نام خانوادگی", "کد موسسه", "کد ملی", "شماره تماس", "شماره پرونده سنجش", track_header, "مقطع", "رشته", "دانشگاه", "کارشناس", "ثبت نام"])
    for r in rows:
        ws.append(r)
    wb.save(path)


def main():
    Base.metadata.create_all(bind=engine)
    p1 = TMP / "a.xlsx"
    book(p1, "ش. پیگیری", [
        [1, "داوطلب یک", None, "0012345679", 9120000001, 5600057, 1405012345678901.0, "کاردانی", "حسابداری", "علمی کاربردی", "کارشناس الف", "انجام شد"],
        [2, "داوطلب دو", None, "0012345680", 9120000002, None, None, "کاردانی", "حسابداری", "علمی کاربردی", "کارشناس الف", "انجام شد"],
    ])
    with SessionLocal() as db:
        Importer(db, apply=True).run([p1])
    with SessionLocal() as db:
        e = {x.full_name: x for x in db.query(models.SanjeshEntry)}
        check("لیست با سرستون «ش. پیگیری» شناخته شد", len(e) == 2, list(e))
        one = e.get("داوطلب یک")
        check("شماره پیگیری عدد بزرگ بدون نماد علمی", one and one.tracking_no == "1405012345678901", one and one.tracking_no)
        check("شماره پرونده", one and one.file_no == "5600057", one and one.file_no)
    p2 = TMP / "b.xlsx"
    book(p2, "شماره پیگیری", [
        [2, "داوطلب دو", None, "0012345680", 9120000002, "۵۶۰۰۰۹۹", "۱۴۰۵۰۹۹۹۹۹۹۹۹۹۹۹", "کاردانی", "حسابداری", "علمی کاربردی", "کارشناس الف", "انجام شد"],
    ])
    with SessionLocal() as db:
        Importer(db, apply=True, update=False).run([p2])
    with SessionLocal() as db:
        two = db.query(models.SanjeshEntry).filter_by(national_id="0012345680").first()
        check("ورود دوباره: شماره‌ی خالی از اکسل پر شد (رقم فارسی هم)", two.tracking_no == "1405099999999999" and two.file_no == "5600099",
              (two.tracking_no, two.file_no))
    print()
    if FAILED:
        print("شکست:", FAILED)
        sys.exit(1)
    print("همه موفق ✔")


if __name__ == "__main__":
    main()

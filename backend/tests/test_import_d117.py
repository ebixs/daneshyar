"""
D-117: ورود اکسل — نظام آموزشی و دانشگاه (ستون جدا یا داخل «دانشگاه»، نظام از فهرست دانشگاه‌ها)،
دو ستون نتیجه (دوره‌ی اول / دوم)، و منتقل شدن «قبول/مردود» قدیمی به ستون دوره‌ی دوم.
داده‌ها ساختگی است.

    python -m tests.test_import_d117
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_i117_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from openpyxl import Workbook  # noqa: E402

from app import models, services  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.importer import Importer, parse_system, split_university  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:400])
    if not cond:
        FAILED.append(name)


def main():
    check("نظام: املاهای مختلف", [parse_system(x) for x in ("علمی کاربردی", "علمی-کاربردی", "جامع علمی کاربردی", "غیر انتفاعی", "غیرانتفاعی", "برج آوران")]
          == ["علمی‌کاربردی", "علمی‌کاربردی", "علمی‌کاربردی", "غیرانتفاعی", "غیرانتفاعی", None])
    check("جدا کردن نظام از نام دانشگاه", split_university("علمی کاربردی - صنایع") == ("علمی‌کاربردی", "صنایع"), split_university("علمی کاربردی - صنایع"))
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        db.add(models.University(name="برج آوران", education_system="غیرانتفاعی", active=True))
        db.commit()
    wb = Workbook()
    ws = wb.active
    ws.title = "تمامی ورودی ها"
    ws.append(["تمامی ورودی های موسسه"])
    ws.append(["نام ، نام خانوادگی", "اسم", "فامیل", "شماره دانشجویی", "کد ملی", "تاریخ تولد", "دانشگاه", "سال", "ورودی", "مقطع", "رشته", "شماره تلفن", "کارشناس", "کارشناس ستادی", "وضعیت"])
    ws.append(["علی یک", "علی", "یک", "4031", "0012345679", None, "برج آوران", 1403, "بهمن", "کاردانی", "حسابداری", 9120000001, "", "", "خدمات"])
    ws.append(["سارا دو", "سارا", "دو", "4032", "0012345680", None, "علمی کاربردی - صنایع", 1403, "مهر", "کاردانی", "عمران", 9120000002, "", "", "خدمات"])
    s2 = wb.create_sheet("لیست سنجش مهر 1405")
    s2.append(["لیست سنجش 1405"])
    s2.append(["ردیف", "نام و نام خانوادگی", "کد موسسه", "کد ملی", "شماره تماس", "شماره پرونده سنجش", "شماره پیگیری سنجش", "مقطع", "رشته",
               "نظام آموزشی", "دانشگاه", "کارشناس", "ثبت نام", "نتیجه دوره اول", "نتیجه دوره دوم"])
    s2.append([1, "داوطلب الف", None, "0012345681", 912, 1, 2, "کاردانی", "حسابداری", "غیر انتفاعی", "برج آوران", "", "انجام شد", "مجاز", "قبول"])
    s2.append([2, "داوطلب ب", None, "0012345682", 912, 3, 4, "کاردانی", "حسابداری", "علمی کاربردی", "", "", "انجام شد", "غیر مجاز", None])
    s2.append([3, "داوطلب ج", None, "0012345683", 912, 5, 6, "کاردانی", "حسابداری", "", "برج آوران", "", "در انتظار", None, None])
    path = TMP / "a.xlsx"
    wb.save(path)
    with SessionLocal() as db:
        Importer(db, apply=True).run([path])
    with SessionLocal() as db:
        sps = {sp.case.person.first_name: sp for sp in db.query(models.ServicePeriod)}
        check("خدمات: نظام از فهرست دانشگاه‌ها", sps["علی"].education_system == "غیرانتفاعی" and sps["علی"].accepted_university == "برج آوران",
              (sps["علی"].education_system, sps["علی"].accepted_university))
        check("خدمات: «علمی کاربردی - صنایع» جدا شد", sps["سارا"].education_system == "علمی‌کاربردی" and sps["سارا"].accepted_university == "صنایع",
              (sps["سارا"].education_system, sps["سارا"].accepted_university))
        e = {x.full_name: x for x in db.query(models.SanjeshEntry)}
        a, b, c = e["داوطلب الف"], e["داوطلب ب"], e["داوطلب ج"]
        check("سنجش: ستون جدای نظام + دانشگاه + دو نتیجه", a.education_system == "غیرانتفاعی" and a.accepted_university == "برج آوران"
              and a.result == "مجاز" and a.result2 == "قبول" and services.sanjesh_passed(a), (a.education_system, a.accepted_university, a.result, a.result2))
        check("سنجش: غیرمجاز", b.result == "غیرمجاز" and b.result2 is None and services.sanjesh_failed(b) and b.education_system == "علمی‌کاربردی")
        check("سنجش: بدون نتیجه، دانشگاه انتخابی نگه داشته می‌شود و نظام از فهرست", c.university == "برج آوران" and c.education_system == "غیرانتفاعی",
              (c.university, c.education_system))
        # داده‌ی قدیمی
        c.result = "مردود"
        a.result, a.result2 = "قبول", None
        db.commit()
        services.migrate_sanjesh_results(db)
        db.refresh(a)
        db.refresh(c)
        check("قبول/مردود قدیمی به دوره‌ی دوم رفت", a.result == "مجاز" and a.result2 == "قبول" and c.result is None and c.result2 == "مردود",
              (a.result, a.result2, c.result, c.result2))
    print()
    if FAILED:
        print("شکست:", FAILED)
        sys.exit(1)
    print("همه موفق ✔")


if __name__ == "__main__":
    main()

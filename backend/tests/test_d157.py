"""
D-157: فایل کامل کدها (حسابداری): فقط کدهای جاافتاده پرونده می‌سازند؛ اختلاف‌ها گزارش می‌شوند. داده‌ها ساختگی است.
داده‌ها ساختگی است.

    python -m tests.test_d157
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_157_"))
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



def main():
    svc = TMP / "svc.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "لیست خدمات"
    ws.append(["نام و نام خانوادگی", "کد ملی", "کد موسسه", "مقطع", "سال", "ورودی", "وضعیت", "کارشناس"])
    ws.append(["علی موجود تست", "0012345911", "14040203001", "کارشناسی", 1404, "بهمن", "خدمات", "خانم تست"])
    ws.append(["رضا بی کد تست", "0012345920", None, "کارشناسی", 1404, "بهمن", "خدمات", "خانم تست"])
    ws.append(["مریم دیگر تست", "0012345938", "14040203005", "کارشناسی", 1404, "بهمن", "خدمات", "خانم تست"])
    wb.save(svc)
    acc = TMP / "acc.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "1404"
    ws.append([None, None])
    ws.append(["کد معین", "نام حساب تفصیلی", "حساب معادل"])
    ws.append(["کارشناسی", "علی موجود تست 14040203001-N", None])      # از قبل هست
    ws.append(["کارشناسی", "رضا بی کد تست  14040203002-M", None])     # کد روی پرونده‌ی بی‌کد
    ws.append(["کارشناسی", "سارا جاافتاده تست 14040203003-A", None])  # جاافتاده ← پرونده
    ws.append(["کارشناسی", "حسن غریبه تست 14040203005", None])        # کد مال دیگری
    ws.append(["کارشناسی", "مریم دیگر تست 14040203009-N", None])      # همین نفر کد دیگری دارد
    ws.append(["کارشناسی", "نادر تایپی تست 1404023004-؟", None])      # کد نامعتبر
    ws.append(["کاردانی و کارشناسی", "بی کد حسابداری تست", None])     # کد ندارد
    wb.save(acc)
    with TestClient(app) as c:
        c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"})
        with SessionLocal() as db:
            Importer(db, apply=True).run([svc])
        with SessionLocal() as db:  # کد موسسه‌ی پرونده‌های موجود (معمولاً از بایگانی)
            for nid, code in (("0012345911", "14040203001"), ("0012345938", "14040203005")):
                p = db.query(models.Person).filter_by(national_id=nid).one()
                db.query(models.Case).filter_by(person_id=p.id).one().institute_code = code
            db.commit()
        with SessionLocal() as db:
            n0 = db.query(models.Case).count()
            rep = Importer(db, apply=True).run([acc])
        kinds = {d["name"]: d["kind"] for d in rep["code_diffs"]}
        with SessionLocal() as db:
            C = models.Case
            check("فقط یک پرونده‌ی جاافتاده ساخته شد", db.query(C).count() == n0 + 1, (n0, db.query(C).count()))
            s = db.query(C).filter_by(institute_code="14040203003").first()
            check("پرونده‌ی جاافتاده: فعال، کد ملی موقت، دوره‌ی بهمن ۱۴۰۴", s is not None and s.status == "ACTIVE" and s.person.national_id == "TMP14040203003"
                  and s.service_periods[0].entry_year == 1404 and s.service_periods[0].entry_term == "بهمن", s and (s.status, s.person.national_id))
            r = db.query(C).filter_by(institute_code="14040203002").first()
            check("کد روی پرونده‌ی بی‌کدِ همان نفر نشست", r is not None and r.person.national_id == "0012345920")
            check("پرونده‌ی موجود دست نخورد", db.query(C).filter_by(institute_code="14040203001").one().person.national_id == "0012345911")
            check("کد ۹ مریم ساخته نشد", db.query(C).filter_by(institute_code="14040203009").count() == 0)
        check("اختلاف: کد مال دیگری", kinds.get("حسن غریبه تست") == "این کد در سامانه مال شخص دیگری است", kinds)
        check("اختلاف: همین نفر کد دیگری دارد", kinds.get("مریم دیگر تست") == "همین نفر در سامانه با کد دیگری هست", kinds)
        check("اختلاف: کد نامعتبر", "نامعتبر" in (kinds.get("نادر تایپی تست") or ""), kinds)
        check("اختلاف: کد ندارد", kinds.get("بی کد حسابداری تست") == "کد ندارد", kinds)
        with SessionLocal() as db:
            Importer(db, apply=True).run([acc])
            check("ورود دوباره چیزی نساخت", db.query(models.Case).count() == n0 + 1)

    print("\nFAILED:" if FAILED else "\nهمه‌ی تست‌ها گذشت.", FAILED or "")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

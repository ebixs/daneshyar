"""
D-156: کد موسسه‌ی تکراری در اکسل ردیف را به پرونده‌ی شخص دیگر وصل نمی‌کند؛ گزارش ردیف‌های جامانده. داده‌ها ساختگی است.
داده‌ها ساختگی است.

    python -m tests.test_d156
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_156_"))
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
    path = TMP / "s.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "لیست سنجش مهر 1405"
    ws.append(["ردیف", "نام و نام خانوادگی", "کد موسسه", "کد ملی", "شماره تماس", "شماره پرونده سنجش", "شماره پیگیری سنجش", "مقطع", "رشته", "نظام آموزشی", "کارشناس", "ثبت نام"])
    ws.append([1, "رضا تقی تست", "14050105014", "0012345911", "0912", "1", "2", "کارشناسی", "برق", "علمی کاربردی", "خانم تست", "انجام شد"])
    ws.append([2, "فاطمه حسن تست", "14050105014", "0012345920", "0912", "3", "4", "کارشناسی", "حقوق", "علمی کاربردی", "خانم تست", "انجام شد"])
    ws.append([3, "کنسلی تست", None, "0012345938", "0912", "5", "6", "کاردانی", "برق", "علمی کاربردی", "خانم تست", "انجام شد"])
    wb.save(path)
    with TestClient(app) as c:
        c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"})
        with SessionLocal() as db:
            rep = Importer(db, apply=True).run([path])
        with SessionLocal() as db:
            es = {e.full_name: e for e in db.query(models.SanjeshEntry)}
            r, f = es["رضا تقی تست"], es["فاطمه حسن تست"]
            check("نفر اول به پرونده‌ی کد وصل شد", r.case is not None and r.case.institute_code == "14050105014")
            check("نفر دوم با همان کد به پرونده‌ی نفر اول وصل نشد", f.case_id is None, f.case_id)
            check("هشدار کد تکراری", any("14050105014" in w["message"] and "فاطمه حسن تست" in w["message"] for w in rep["warnings"]), rep["warnings"])
            check("بدون ردیف جامانده", rep["missing"] == [], rep["missing"])
            # وصل اشتباه قدیمی (پیش از این نسخه) ← جدا می‌شود
            f.case_id = r.case_id
            k = es["کنسلی تست"]
            k.withdrawn_id = 999
            db.commit()
            from app import services
            check("وصل اشتباه قدیمی جدا شد", services.unlink_mismatched_sanjesh_cases(db) == 1)
            db.refresh(f)
            db.refresh(r)
            check("ردیف دوم دیگر پرونده‌ی نفر اول را ندارد، نفر اول دارد", f.case_id is None and r.case_id is not None)
        with SessionLocal() as db:
            rep = Importer(db, apply=True).run([path])
        m = rep["missing"]
        check("ردیف کنسلی در گزارش جامانده‌ها با علت", len(m) == 1 and m[0]["name"] == "کنسلی تست" and m[0]["withdrawn"] and "کنسلی" in m[0]["reason"], m)

    print("\nFAILED:" if FAILED else "\nهمه‌ی تست‌ها گذشت.", FAILED or "")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

"""
D-152: کد ملی تکراری با نام دیگر در یک لیست سنجش، شخص دوم را گم نمی‌کند (کد ملی موقت + هشدار).
داده‌ها ساختگی است.

    python -m tests.test_d152
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_152_"))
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
    path = TMP / "sanjesh.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "لیست سنجش مهر 1405"
    ws.append(["ردیف", "نام و نام خانوادگی", "کد موسسه", "کد ملی", "شماره تماس", "شماره پرونده سنجش", "شماره پیگیری سنجش", "مقطع", "رشته", "نظام آموزشی", "کارشناس", "ثبت نام"])
    ws.append([1, "لیلا تست صادقی", "14040203072", "9900000013", "9000000102", "400002", "40001", "کارشناسی", "شبکه", "علمی کاربردی", "خانم تست", "انجام شد"])
    ws.append([2, "پریسا صابر تست", "14040203071", "9900000013", "9000000102", "400003", "40002", "کارشناسی", "فناوری", "علمی کاربردی", "خانم تست", "انجام شد"])
    ws.append([3, "سید جواد موسوی تست", None, "0012345911", "0912", "1", "2", "کاردانی", "برق", "علمی کاربردی", "خانم تست", "انجام شد"])
    ws.append([4, "موسوی تست سید جواد", None, "0012345911", "0912", "1", "2", "کاردانی", "برق", "علمی کاربردی", "خانم تست", "انجام شد"])
    wb.save(path)
    with TestClient(app) as c:
        c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"})
        reps = []
        for _ in range(2):
            with SessionLocal() as db:
                reps.append(Importer(db, apply=True).run([path]))
        with SessionLocal() as db:
            es = {e.full_name: e for e in db.query(models.SanjeshEntry)}
            h, p = es.get("لیلا تست صادقی"), es.get("پریسا صابر تست")
            check("نفر اول با همان کد ملی وارد شد", h is not None and h.national_id == "9900000013", h and h.national_id)
            check("نفر دوم با همان کد ملی گم نشد (کد ملی موقت از کد موسسه)", p is not None and p.national_id == "TMP14040203071", p and p.national_id)
            check("دو شخص جدا", h is not None and p is not None and h.person_id != p.person_id)
            check("جابه‌جایی نام و فامیل = یک نفر (ردیف تکراری نساخت)",
                  sum(1 for e in es.values() if e.national_id == "0012345911") == 1, [n for n, e in es.items() if e.national_id == "0012345911"])
            check("ورود دوباره تکراری نساخت", db.query(models.SanjeshEntry).count() == 3, db.query(models.SanjeshEntry).count())
        w = [x["message"] for x in reps[0]["warnings"] if "9900000013" in x["message"]]
        check("هشدار کد ملی تکراری با نام دیگر", any("پریسا صابر تست" in m and "لیلا تست صادقی" in m for m in w), w)

    print("\nFAILED:" if FAILED else "\nهمه‌ی تست‌ها گذشت.", FAILED or "")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

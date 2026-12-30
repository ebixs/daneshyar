"""
D-200: کد ملیِ قطعیِ اشتباه را فقط «دسترسی کل» اصلاح می‌کند؛ کد تازه باید رقم کنترل درست داشته باشد،
تکراری نباشد، تأیید کد ملی برداشته شود و ردیف سنجشِ همین شخص به کد تازه برود. داده‌ها ساختگی است.

    python -m tests.test_d200
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_200_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["EXCEL_WRITEBACK"] = "0"
os.environ["AUTO_BACKUP"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app import models  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:400])
    if not cond:
        FAILED.append(name)


def main():
    with TestClient(app) as c:
        A = {"Authorization": "Bearer " + c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()["token"]}
        c.post("/users", headers=A, json={"full_name": "مدیر", "role": "مدیر", "username": "m1", "password": "secret1"})
        M = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "m1", "password": "secret1"}).json()["token"]}

        pid = c.post("/people", headers=A, json={"first_name": "حمید", "last_name": "آزمون", "national_id": "1640336555"}).json()["id"]
        c.post("/people", headers=A, json={"first_name": "دیگر", "last_name": "آزمون", "national_id": "9900000064"})
        with SessionLocal() as db:
            p = db.get(models.Person, pid)
            p.nid_verified_by = "تست"
            per = models.SanjeshPeriod(title="لیست آزمون", season="مهر")
            db.add(per)
            db.flush()
            db.add(models.SanjeshEntry(period_id=per.id, full_name="حمید آزمون", national_id="1640336555", person_id=pid, phone="09120000000", tracking_no="1", file_no="1", level="03", advisor_id=1))
            db.commit()

        r = c.post(f"/people/{pid}/national-id", headers=M, json={"national_id": "9900000072"})
        check("مدیر (غیر دسترسی کل) کد ملی قطعی را عوض نمی‌کند", r.status_code == 403, r.status_code)
        r = c.post(f"/people/{pid}/national-id", headers=A, json={"national_id": "1640336558"})
        check("کد با رقم کنترل غلط رد می‌شود", r.status_code == 409, r.status_code)
        r = c.post(f"/people/{pid}/national-id", headers=A, json={"national_id": "9900000064"})
        check("کد ملیِ شخص دیگر رد می‌شود", r.status_code == 409, r.status_code)
        r = c.post(f"/people/{pid}/national-id", headers=A, json={"national_id": "9900000072"})
        check("دسترسی کل کد ملی را اصلاح می‌کند", r.status_code == 200 and r.json()["national_id"] == "9900000072", r.text[:200])
        with SessionLocal() as db:
            p = db.get(models.Person, pid)
            e = db.query(models.SanjeshEntry).filter_by(person_id=pid).first()
            check("تأیید کد ملی برداشته شد", p.nid_verified_by is None, p.nid_verified_by)
            check("ردیف سنجش همین شخص به کد تازه رفت", e.national_id == "9900000072", e.national_id)
            log = db.query(models.AuditLog).filter_by(entity_type="people", entity_id=pid, action="NATIONAL_ID_SET").first()
            check("در گزارش فعالیت ثبت شد", log is not None)

    print()
    if FAILED:
        print("شکست:", FAILED)
        sys.exit(1)
    print("همه درست")


if __name__ == "__main__":
    main()

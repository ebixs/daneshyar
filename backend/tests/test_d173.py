"""
D-173: حذف پرونده‌ی اضافه‌ی یک نفر (نه خود نفر) — فقط مدیر و دسترسی کل؛ مدرک، ردیف سنجش و دوره به پرونده‌ی دیگر همان نفر.
داده‌ها ساختگی است.

    python -m tests.test_d173
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_173_"))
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
        s = c.post("/auth/setup", json={"full_name": "مالک", "username": "admin", "password": "secret1"}).json()
        c.headers["Authorization"] = "Bearer " + s["token"]
        uid = s["user"]["id"]
        c.post("/users", json={"full_name": "حسابدار", "username": "fin", "role": "مالی", "password": "secret1"})
        F = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "fin", "password": "secret1"}).json()["token"]}

        p = c.post("/people", json={"first_name": "محمد", "last_name": "آزمون", "national_id": "0012345679", "gender": "مرد"}).json()
        real = c.post("/cases", json={"person_id": p["id"], "level": "04", "advisor_id": uid, "status": "SANJESH"}).json()["id"]
        extra = c.post("/cases", json={"person_id": p["id"], "level": "04", "advisor_id": uid, "status": "SANJESH"})
        if extra.status_code != 200:  # پرونده‌ی دوم هم‌مقطع: مستقیم در دیتابیس (مثل داده‌ی قدیمی)
            with SessionLocal() as db:
                cs = models.Case(person_id=p["id"], level="04", advisor_id=uid, status="SANJESH")
                db.add(cs)
                db.commit()
                extra_id = cs.id
        else:
            extra_id = extra.json()["id"]

        pv = c.get(f"/cases/{extra_id}/delete-preview").json()
        check("پیش‌نمایش: پرونده‌ی خالی بی‌مقصد حذف می‌شود", not pv["blockers"] and not pv["needs_target"], pv)
        check("مالی حذف نمی‌کند", c.delete(f"/cases/{extra_id}", headers=F, params={"reason": "تکراری"}).status_code == 403)
        check("بی‌دلیل ← ۴۲۲", c.delete(f"/cases/{extra_id}").status_code == 422)
        r = c.delete(f"/cases/{extra_id}", params={"reason": "پرونده‌ی تکراری"})
        check("پرونده‌ی اضافه حذف شد", r.status_code == 200, r.text)
        with SessionLocal() as db:
            check("نفر و پرونده‌ی اصلی ماندند", db.get(models.Person, p["id"]) is not None and db.get(models.Case, real) is not None
                  and db.get(models.Case, extra_id) is None)
            log = db.query(models.AuditLog).filter_by(action="CASE_DELETED", entity_id=p["id"]).first()
            check("سابقه با دلیل روی نفر", log is not None and log.detail["reason"] == "پرونده‌ی تکراری", log and log.detail)

        pv = c.get(f"/cases/{real}/delete-preview").json()
        check("تنها پرونده حذف نمی‌شود", any("تنها پرونده" in b for b in pv["blockers"]), pv)
        check("تنها پرونده ← ۴۰۹", c.delete(f"/cases/{real}", params={"reason": "اشتباه"}).status_code == 409)

        # ---- پرونده‌ی دوم با ردیف سنجش، دوره و مدرک ← باید مقصد داشته باشد و همه منتقل شود
        with SessionLocal() as db:
            cs = models.Case(person_id=p["id"], level="04", advisor_id=uid, status="SANJESH")
            db.add(cs)
            db.flush()
            per = models.SanjeshPeriod(title="ارشد ۱۴۰۵", season="سالانه_ارشد")
            db.add(per)
            db.flush()
            e = models.SanjeshEntry(period_id=per.id, case_id=cs.id, person_id=p["id"], full_name="محمد آزمون",
                                    national_id="0012345679", phone="09120000000", advisor_id=uid)
            db.add(e)
            db.add(models.ServicePeriod(case_id=cs.id, entry_year=1405, entry_term="مهر", level="04", education_system="غیرانتفاعی", status="خدمات"))
            f = TMP / "dip.jpg"
            f.write_bytes(b"\xff\xd8x")
            db.add(models.Document(case_id=cs.id, doc_type="مدرک تحصیلی", status="UPLOADED", file_path=str(f)))
            db.commit()
            sec, entry_id = cs.id, e.id
        pv = c.get(f"/cases/{sec}/delete-preview").json()
        check("پیش‌نمایش: مقصد لازم است", pv["needs_target"] and pv["move"]["sanjesh_entries"] == 1, pv)
        check("بی‌مقصد ← ۴۰۹", c.delete(f"/cases/{sec}", params={"reason": "تکراری"}).status_code == 409)
        r = c.delete(f"/cases/{sec}", params={"reason": "تکراری", "target_case_id": real})
        check("حذف با انتقال به پرونده‌ی اصلی", r.status_code == 200, r.text)
        with SessionLocal() as db:
            check("ردیف سنجش به پرونده‌ی اصلی رفت", db.get(models.SanjeshEntry, entry_id).case_id == real)
            rc = db.get(models.Case, real)
            check("دوره‌ی خدمت منتقل شد", any(sp.entry_year == 1405 for sp in rc.service_periods), [sp.entry_year for sp in rc.service_periods])
            check("مدرک تحصیلی با فایلش منتقل شد", any(d.doc_type == "مدرک تحصیلی" and d.file_path == str(f) for d in rc.documents))

        # ---- قرارداد دارد ← حذف نمی‌شود
        with SessionLocal() as db:
            cs = models.Case(person_id=p["id"], level="04", advisor_id=uid, status="SANJESH")
            db.add(cs)
            db.flush()
            db.add(models.Contract(case_id=cs.id, contract_type="ارشد", contract_no="1/04/01/1405", contract_date="1405/08/01",
                                   total_amount=100_000_000))
            db.commit()
            third = cs.id
        r = c.delete(f"/cases/{third}", params={"reason": "تکراری", "target_case_id": real})
        check("پرونده‌ی قرارداددار حذف نمی‌شود", r.status_code == 409 and "قرارداد" in r.text, r.text)

    print("\nنتیجه:", "همه درست" if not FAILED else f"{len(FAILED)} خطا: {FAILED}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())

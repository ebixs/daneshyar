"""
D-163/D-165: تغییر نوع قرارداد، تأییدشده، نسخه، خط زمانی، صفحه‌ی اصلاح داده، پر شدن جای خالی از اکسل. داده‌ها ساختگی است.
داده‌ها ساختگی است.

    python -m tests.test_d163
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_163_"))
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
FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:400])
    if not cond:
        FAILED.append(name)


def main():
    with TestClient(app) as c:
        A = {"Authorization": "Bearer " + c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()["token"]}
        me = c.get("/auth/me", headers=A).json()["id"]
        c.post("/users", headers=A, json={"full_name": "k", "username": "k", "role": "کارشناس", "password": "secret1"})
        K = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "k", "password": "secret1"}).json()["token"]}
        p = c.post("/people", headers=A, json={"first_name": "کاوه", "last_name": "قرارداد", "national_id": "0012345911"}).json()
        case = c.post("/cases", headers=A, json={"person_id": p["id"], "level": "02", "advisor_id": me, "status": "ACTIVE"}).json()
        cid = case["id"]
        c.post(f"/cases/{cid}/allocate-code", headers=A, json={"year": 1402, "entry": "01"})
        code0 = c.get(f"/cases/{cid}", headers=A).json()["institute_code"]
        check("کد ۱۴۰۲ کاردانی", code0 == "14020102001", code0)
        check("کارشناس تغییر نوع قرارداد ندارد", c.post(f"/cases/{cid}/change-contract", headers=K, json={"level": "05"}).status_code == 403)
        r = c.post(f"/cases/{cid}/change-contract", headers=A, json={"level": "05"})
        check("تغییر نوع قرارداد ← کد تازه با همان سال و ورودی", r.status_code == 200 and r.json()["institute_code"] == "14020105001"
              and r.json()["level"] == "05" and r.json()["previous_codes"] == [code0], r.text)
        w = c.get("/cases/whereis", headers=A, params={"q": code0}).json()
        check("جستجو با کد قبلی پیدا می‌کند", any(g["national_id"] == "0012345911" for g in w), w)
        lst = c.get("/cases", headers=A, params={"q": code0}).json()
        check("لیست پرونده‌ها هم با کد قبلی", any(it["id"] == cid for it in lst["items"]), lst.get("counts"))
        # تأییدشده
        r = c.post(f"/cases/{cid}/verify", headers=A, json={"field": "code"})
        check("تأیید کد", r.status_code == 200 and "مدیر کل" in (r.json()["code_verified_by"] or ""), r.text)
        check("کارشناس تأیید نمی‌کند", c.post(f"/cases/{cid}/verify", headers=K, json={"field": "contract"}).status_code == 403)
        r = c.post(f"/cases/{cid}/verify", headers=A, json={"field": "nid"})
        check("تأیید کد ملی", r.status_code == 200, r.text)
        # نسخه
        v = c.get(f"/people/{p['id']}", headers=A).json()["row_version"]
        r1 = c.patch(f"/people/{p['id']}", headers=A, json={"father_name": "علی", "row_version": v})
        r2 = c.patch(f"/people/{p['id']}", headers=A, json={"father_name": "حسن", "row_version": v})
        check("ویرایش هم‌زمان شخص ← دومی رد می‌شود", r1.status_code == 200 and r2.status_code == 409, (r1.text[:100], r2.text[:100]))
        cv = c.get(f"/cases/{cid}", headers=A).json()["row_version"]
        check("ویرایش پرونده با نسخه‌ی کهنه ← ۴۰۹", c.patch(f"/cases/{cid}", headers=A, json={"education_system": "علمی‌کاربردی", "row_version": cv - 1}).status_code == 409)
        # خط زمانی
        t = c.get(f"/people/{p['id']}/timeline", headers=A).json()
        kinds = [e["title"] for e in t["events"]]
        check("خط زمانی: پرونده، تغییر قرارداد، تأیید", any("پرونده" in k for k in kinds) and "تغییر نوع قرارداد" in kinds and "تأیید از روی مدرک اصلی" in kinds, kinds)
        # اصلاح داده
        p2 = c.post("/people", headers=A, json={"first_name": "کاوه", "last_name": "قرار داد", "national_id": "TMP14020102999"}).json() if False else None
        with SessionLocal() as db:
            q = models.Person(national_id="TMPN0000aaaa11", first_name="کاوه", last_name="قرار داد")
            db.add(q)
            db.flush()
            db.add(models.Case(person_id=q.id, level="03", advisor_id=me, status="ACTIVE", finance_approval="APPROVED", manager_approval="APPROVED"))
            db.commit()
        dq = c.get("/data-quality", headers=A).json()
        check("اصلاح داده: کد ملی موقت", dq["counts"]["temp_nid"] == 1, dq["counts"])
        check("اصلاح داده: تکراری احتمالی", dq["counts"]["duplicates"] == 1 and dq["sections"]["duplicates"][0]["likely"], dq["sections"]["duplicates"])
        check("اصلاح داده: بدون کد (منتظر قرارداد)", dq["counts"]["no_contract"] == 1, dq["counts"])
        check("درصد تأییدشده", dq["verified"]["code"] == [1, 1], dq["verified"])
        s = c.get("/data-quality/similar", headers=A, params={"name": "کاوه قرارداد", "national_id": "0012345910"}).json()
        check("پیش از ثبت: هم‌نام‌ها و رقم کنترل", len(s["matches"]) == 2 and s["nid_valid"] is False, s)

        # اکسل: پر شدن جای خالی (بدون «به‌روزرسانی») و ۰۵ = همان پرونده
        path = TMP / "svc.xlsx"
        wb = Workbook()
        ws = wb.active
        ws.title = "لیست خدمات"
        ws.append(["نام ، نام خانوادگی", "اسم", "فامیل", "شماره دانشجویی", "کد ملی", "دانشگاه", "سال", "ورودی", "مقطع", "رشته", "شماره تلفن", "کارشناس", "وضعیت"])
        ws.append(["کاوه قرارداد", "کاوه", "قرارداد", "4021", "0012345911", "صنایع", 1402, "مهر", "کاردانی", "برق", "9121112233", "خانم تست", "خدمات"])
        wb.save(path)
        with SessionLocal() as db:
            n0 = db.query(models.Case).count()
            Importer(db, apply=True).run([path])
        with SessionLocal() as db:
            pp = db.query(models.Person).filter_by(national_id="0012345911").one()
            check("موبایل خالی از اکسل پر شد", pp.phone_mobile == "09121112233", pp.phone_mobile)
            check("نام پدرِ پر دست نخورد", pp.father_name == "علی")
            check("ردیف «کاردانی» به پرونده‌ی ۰۵ همین نفر رفت (پرونده‌ی دوم ساخته نشد)", db.query(models.Case).count() == n0, (n0, db.query(models.Case).count()))
            sp = db.query(models.ServicePeriod).filter_by(case_id=cid).first()
            check("دوره‌ی خدمت با شماره دانشجویی", sp is not None and sp.university_student_id == "4021" and sp.level == "02", sp and sp.level)

    print("\nFAILED:" if FAILED else "\nهمه‌ی تست‌ها گذشت.", FAILED or "")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

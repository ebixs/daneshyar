"""
D-170: «تشکیل پرونده» از لیست سنجش ← اطلاعات ردیف سنجش (کد ملی واقعی به‌جای موقت، نام خالی، شماره تماس، ش. شناسنامه، نظام)
به شخص می‌رسد و تا به خدمات نرفته دانشگاه و رشته‌ی سنجش در خلاصه‌ی پرونده دیده می‌شود. داده‌ها ساختگی است.

    python -m tests.test_d170
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_170_"))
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
        s = c.post("/auth/setup", json={"full_name": "مدیر", "username": "admin", "password": "secret1"}).json()
        c.headers["Authorization"] = "Bearer " + s["token"]
        uid = s["user"]["id"]
        per = c.post("/sanjesh/periods", json={"title": "سنجش مهر ۱۴۰۵", "season": "مهر"}).json()

        # ---- شخص با کد ملی موقت و نام «؟» (از اکسل)، ردیف سنجش با اطلاعات کامل
        with SessionLocal() as db:
            p = models.Person(national_id="TMP14030103001", first_name="سینا آزمونی", last_name="؟")
            db.add(p)
            db.commit()
            pid = p.id
        e = c.post(f"/sanjesh/periods/{per['id']}/entries", json={
            "full_name": "سینا آزمونی", "national_id": "9900000056", "phone": "9000000104", "id_number": "2139", "level": "03",
            "advisor_id": uid, "education_system": "علمی‌کاربردی", "majors": ["مدیریت کسب و کار"], "university": "صنایع"}).json()
        with SessionLocal() as db:
            db.get(models.SanjeshEntry, e["id"]).person_id = pid
            db.commit()
        r = c.post(f"/sanjesh/entries/{e['id']}/form-case", json={"mode": "new", "contract_level": "03", "issue_code": False})
        check("تشکیل پرونده", r.status_code == 200, r.text)
        person = c.get(f"/people/{pid}").json()
        check("کد ملی واقعی به‌جای موقت", person["national_id"] == "9900000056", person)
        check("نام خانوادگی خالی از سنجش پر شد", person["last_name"] == "آزمونی" and person["first_name"] == "سینا", person)
        check("شماره تماس از سنجش (با صفر)", person["phone_mobile"] == "09000000104", person)
        check("شماره شناسنامه از سنجش", person["id_number"] == "2139", person)
        cid = r.json()["case_id"]
        summ = c.get(f"/cases/{cid}/summary").json()
        sj = summ.get("sanjesh") or {}
        check("خلاصه: دانشگاه و رشته‌ی سنجش", sj.get("university") == "صنایع" and sj.get("majors") == ["مدیریت کسب و کار"], summ)
        check("خلاصه: نظام از سنجش", summ["education_system"] == "علمی‌کاربردی", summ)
        hist = c.get(f"/cases/{cid}/history").json()
        check("تاریخچه: «اطلاعات فردی از ردیف سنجش»", any(h["action"] == "PERSON_FROM_SANJESH" for h in hist), [h["action"] for h in hist])

        # ---- شخص موجود با شماره‌ی دیگر: هیچ شماره‌ای پاک نمی‌شود؛ نام پرشده دست نمی‌خورد
        q = c.post("/people", json={"first_name": "زهرا", "last_name": "قدیمی", "national_id": "0012345679", "gender": "زن",
                                    "phone_mobile": "09120000000"}).json()
        e2 = c.post(f"/sanjesh/periods/{per['id']}/entries", json={
            "full_name": "سارا آزمون‌نژاد", "national_id": "0012345679", "phone": "09351111111", "level": "02",
            "advisor_id": uid, "education_system": "غیرانتفاعی"}).json()
        r = c.post(f"/sanjesh/entries/{e2['id']}/form-case", json={"mode": "new", "contract_level": "02", "issue_code": False})
        check("تشکیل پرونده‌ی دوم", r.status_code == 200, r.text)
        q = c.get(f"/people/{q['id']}").json()
        check("شماره‌ی قبلی ماند و شماره‌ی سنجش شماره‌ی دوم شد", q["phone_mobile"] == "09120000000" and q["phone_landline"] == "09351111111", q)
        check("نام پرشده عوض نشد", q["last_name"] == "قدیمی", q)

        # ---- کد ملی سنجش مال کس دیگری است ← موقت عوض نمی‌شود
        with SessionLocal() as db:
            t = models.Person(national_id="TMP14030103002", first_name="رضا", last_name="آزمون")
            db.add(t)
            db.commit()
            tid = t.id
        e3 = c.post(f"/sanjesh/periods/{per['id']}/entries", json={
            "full_name": "رضا آزمون", "national_id": "0012345679", "phone": "09360000000", "level": "02",
            "advisor_id": uid, "education_system": "غیرانتفاعی"})
        if e3.status_code == 200:
            with SessionLocal() as db:
                en = db.get(models.SanjeshEntry, e3.json()["id"])
                en.person_id, en.case_id = tid, None
                db.commit()
            c.post(f"/sanjesh/entries/{e3.json()['id']}/form-case", json={"mode": "new", "contract_level": "02", "issue_code": False})
        check("کد ملیِ تکراری روی شخص دیگر نمی‌نشیند", c.get(f"/people/{tid}").json()["national_id"] == "TMP14030103002")

    print("\nنتیجه:", "همه درست" if not FAILED else f"{len(FAILED)} خطا: {FAILED}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())

"""
D-168: مدارک شخصی (کارت ملی، شناسنامه، عکس، پایان خدمت) مال «نفر» است، نه پرونده. نفری که پرونده‌ی تازه می‌گیرد
(مثلاً ارشد بعد از کارشناسی) مدارک شخصی‌اش را بی‌بارگذاری دوباره دارد؛ فایل کپی نمی‌شود. داده‌ها ساختگی است.

    python -m tests.test_d168
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_168_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["EXCEL_WRITEBACK"] = "0"
os.environ["AUTO_BACKUP"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app import models, services  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:400])
    if not cond:
        FAILED.append(name)


def docs_of(c, cid):
    return {d["doc_type"]: d for d in c.get(f"/cases/{cid}/documents").json()}


def main():
    with TestClient(app) as c:
        s = c.post("/auth/setup", json={"full_name": "مدیر", "username": "admin", "password": "secret1"}).json()
        c.headers["Authorization"] = "Bearer " + s["token"]
        uid = s["user"]["id"]

        types = {t["name"]: t for t in c.get("/document-types").json()}
        check("کارت ملی، شناسنامه، عکس و پایان خدمت «شخصی»اند",
              all(types[n]["personal"] for n in ("کارت ملی", "شناسنامه", "عکس پرسنلی", "پایان خدمت / معافیت")), types)
        check("مدرک تحصیلی و ریز نمرات مال پرونده‌اند", not types["مدرک تحصیلی"]["personal"] and not types["ریز نمرات"]["personal"])

        p = c.post("/people", json={"first_name": "علی", "last_name": "آزمون", "national_id": "0012345678", "gender": "مرد",
                                    "phone_mobile": "09120000000"}).json()
        a = c.post("/cases", json={"person_id": p["id"], "level": "03", "education_system": "علمی‌کاربردی", "advisor_id": uid,
                                   "status": "ACTIVE"}).json()["id"]
        da = docs_of(c, a)
        r = c.post(f"/cases/{a}/documents/{da['کارت ملی']['id']}/upload", files={"file": ("id.jpg", b"\xff\xd8card", "image/jpeg")})
        check("کارت ملی در پرونده‌ی کارشناسی بارگذاری شد", r.status_code == 200, r.text)
        card_path = r.json()["file_path"]
        c.patch(f"/cases/{a}/documents/{da['شناسنامه']['id']}", json={"status": "VERIFIED"})
        c.post(f"/cases/{a}/documents/{da['مدرک تحصیلی']['id']}/upload", files={"file": ("dip.jpg", b"\xff\xd8dip", "image/jpeg")})

        # ---- پرونده‌ی تازه‌ی همان نفر (ارشد): مدارک شخصی خودکار، مدرک تحصیلی نه
        r = c.post("/cases", json={"person_id": p["id"], "level": "04", "education_system": "غیرانتفاعی", "advisor_id": uid,
                                   "status": "ACTIVE", "close_previous": True})
        check("پرونده‌ی ارشد برای همان نفر ساخته شد", r.status_code == 200, r.text)
        b = r.json()["id"]
        db_ = docs_of(c, b)
        check("پرونده‌ی ارشد: کارت ملی بی‌بارگذاری دوباره «دارد»",
              db_["کارت ملی"]["status"] == "UPLOADED" and db_["کارت ملی"]["file_path"] == card_path, db_["کارت ملی"])
        cards = [f for f in (TMP / "Mossese").rglob("کارت ملی*") if "فارغ التحصیل ها" not in str(f)]  # کپیِ فارغ‌التحصیلی جداست
        check("فایل کپی نشد (همان یک فایل)", len(cards) == 1, cards)
        check("شناسنامه‌ی تأییدشده تأییدشده آمد", db_["شناسنامه"]["status"] == "VERIFIED", db_["شناسنامه"])
        check("مدرک تحصیلی مال پرونده است و ناقص ماند", db_["مدرک تحصیلی"]["status"] == "MISSING", db_["مدرک تحصیلی"])
        r = c.get(f"/cases/{b}/documents/{db_['کارت ملی']['id']}/file")
        check("دیدن کارت ملی از پرونده‌ی ارشد", r.status_code == 200 and r.content == b"\xff\xd8card", r.status_code)

        # ---- تغییر در پرونده‌ی تازه به پرونده‌ی قبلی هم می‌رسد
        r = c.post(f"/cases/{b}/documents/{db_['عکس پرسنلی']['id']}/upload", files={"file": ("p.jpg", b"\xff\xd8photo", "image/jpeg")})
        da = docs_of(c, a)
        check("عکس بارگذاری‌شده در ارشد در کارشناسی هم هست", da["عکس پرسنلی"]["file_path"] == r.json()["file_path"], da["عکس پرسنلی"])
        c.patch(f"/cases/{b}/documents/{db_['کارت ملی']['id']}", json={"status": "VERIFIED"})
        check("تأیید کارت ملی در یک پرونده = تأیید در همه", docs_of(c, a)["کارت ملی"]["status"] == "VERIFIED")
        r = c.delete(f"/cases/{b}/documents/{db_['عکس پرسنلی']['id']}/file")
        check("حذف فایل اشتباه از یک پرونده ← در پرونده‌ی دیگر هم ناقص",
              r.status_code == 200 and docs_of(c, a)["عکس پرسنلی"]["status"] == "MISSING", r.text)

        # ---- نفر دیگر دست نمی‌خورد
        q = c.post("/people", json={"first_name": "مریم", "last_name": "دیگر", "national_id": "0098765432", "gender": "زن"}).json()
        k = c.post("/cases", json={"person_id": q["id"], "level": "03", "education_system": "علمی‌کاربردی", "advisor_id": uid,
                                   "status": "ACTIVE"}).json()["id"]
        check("نفر دیگر کارت ملی علی را نمی‌گیرد", docs_of(c, k)["کارت ملی"]["status"] == "MISSING")

        # ---- جابه‌جایی پوشه‌ی پرونده‌ی کارشناسی (کنسلی/راکد) مسیر مدرک ارشد را هم درست می‌کند
        with SessionLocal() as db:
            ka = db.get(models.Case, a)
            old = ka.folder_path
            new = str(TMP / "Mossese" / "کنسلی ها" / Path(old).name)
            Path(new).parent.mkdir(parents=True, exist_ok=True)
            Path(old).rename(new)
            services.rebase_case_paths(db, ka, old, new)
            ka.folder_path = new
            db.commit()
        r = c.get(f"/cases/{b}/documents/{db_['کارت ملی']['id']}/file")
        check("بعد از جابه‌جایی پوشه، کارت ملی از ارشد هنوز باز می‌شود", r.status_code == 200, r.status_code)
        check("کنار مدرک نوشته می‌شود از کدام پرونده آمده", docs_of(c, b)["کارت ملی"]["shared_from"] is not None, docs_of(c, b)["کارت ملی"])

        # ---- داده‌ی قدیمی: یک بار پر کردن، اول پیش‌نمایش؛ دو فایل متفاوت ← فقط گزارش
        with SessionLocal() as db:
            db.info["doc_sharing"] = True  # مثل داده‌ی پیش از D-168: بدون همگام‌سازی ساخته شود

            def old_case(pid, level, files):
                kk = models.Case(person_id=pid, level=level, advisor_id=uid, status="GRADUATED",
                                 finance_approval="APPROVED", manager_approval="APPROVED")
                db.add(kk)
                db.flush()
                for t, path in files.items():
                    db.add(models.Document(case_id=kk.id, doc_type=t, status="UPLOADED" if path else "MISSING", file_path=path))
                return kk.id

            r1 = models.Person(first_name="رضا", last_name="قدیمی", national_id="0011111111")
            db.add(r1)
            db.flush()
            c1 = old_case(r1.id, "02", {"کارت ملی": "/x/card.jpg", "شناسنامه": "/x/sh1.jpg"})
            c2 = old_case(r1.id, "03", {"کارت ملی": None, "شناسنامه": "/y/sh2.jpg"})
            db.commit()
            db.info.pop("doc_sharing", None)
            pre = services.share_existing_personal_docs(db, apply=False)
            check("پیش‌نمایش چیزی را عوض نمی‌کند",
                  db.query(models.Document).filter_by(case_id=c2, doc_type="کارت ملی").one().status == "MISSING")
            check("پیش‌نمایش: کارت ملی پرونده‌ی دوم پر می‌شود",
                  any(f["to_case"] == c2 and f["doc_type"] == "کارت ملی" for f in pre["filled"]), pre)
            check("دو شناسنامه‌ی متفاوت فقط گزارش می‌شود", any(x["doc_type"] == "شناسنامه" for x in pre["conflicts"]), pre)
            services.share_existing_personal_docs(db, apply=True)
            db.expire_all()
            got = {d.doc_type: d for d in db.query(models.Document).filter_by(case_id=c2)}
            check("اعمال: کارت ملی پرونده‌ی دوم از اولی", got["کارت ملی"].file_path == "/x/card.jpg", got["کارت ملی"].file_path)
            check("اعمال: شناسنامه‌ی دوم دست نخورد", got["شناسنامه"].file_path == "/y/sh2.jpg")
            check("پرونده‌ی اول دست نخورد", db.query(models.Document).filter_by(case_id=c1, doc_type="شناسنامه").one().file_path == "/x/sh1.jpg")

        # ---- مدیر می‌تواند نوع مدرک را شخصی/پرونده کند
        t = types["ریز نمرات"]
        r = c.patch(f"/document-types/{t['id']}", json={"personal": True})
        check("تغییر «شخصی» از تنظیمات", r.status_code == 200 and r.json()["personal"] is True, r.text)

    print()
    print("همه‌ی تست‌های D-168 گذشت" if not FAILED else f"{len(FAILED)} تست ناموفق: {FAILED}")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

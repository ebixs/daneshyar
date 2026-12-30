"""
D-148: (۱) فارغ‌التحصیلیِ دوره‌ی آخر قرارداد ← کل پرونده به فارغ‌التحصیل‌ها (کاردانیِ ۰۵ نه).
(۲) پرونده‌ی ادامه‌ی تحصیل: مدارک هم‌نام از پرونده‌ی قبلی کپی می‌شود و سابقه‌ی پرونده‌های قبلی دیده می‌شود.
(۳) ثبت دوباره‌ی همان شخص در همان لیست سنجش تکراری نمی‌سازد؛ فقط خانه‌های خالی پر می‌شود.
داده‌ها ساختگی است.

    python -m tests.test_d148
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_148_"))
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
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:500])
    if not cond:
        FAILED.append(name)


def main():
    with TestClient(app) as c:
        A = {"Authorization": "Bearer " + c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()["token"]}
        me = c.get("/auth/me", headers=A).json()["id"]
        c.post("/universities", headers=A, json={"name": "برج آوران", "education_system": "علمی‌کاربردی"})
        nids = iter(["0012345911", "0012345920", "0012345938", "0012345946"])

        def person():
            return c.post("/people", headers=A, json={"first_name": "محمد", "last_name": "اعظمی", "national_id": next(nids), "phone_mobile": "0912"}).json()

        def case(pid, level, code=None):
            cid = c.post("/cases", headers=A, json={"person_id": pid, "level": level, "advisor_id": me, "status": "ACTIVE"}).json()["id"]
            if code:
                assert c.post(f"/cases/{cid}/set-code", headers=A, json={"code": code}).status_code == 200
            return cid

        def period(cid, level):
            return c.post(f"/cases/{cid}/service-periods", headers=A, json={"entry_year": 1403, "entry_term": "بهمن", "level": level,
                                                                              "major": "تربیت بدنی", "accepted_university": "برج آوران"}).json()

        # (۱) کارشناسی: فارغ‌التحصیلی دوره ← کل پرونده
        p = person()
        k1 = case(p["id"], "03", "14030103019")
        sp = period(k1, "03")
        doc = next(d for d in c.get(f"/cases/{k1}/documents", headers=A).json() if d["doc_type"] == "کارت ملی")
        r = c.post(f"/cases/{k1}/documents/{doc['id']}/upload", headers=A, files={"file": ("k.jpg", b"\xff\xd8kart", "image/jpeg")})
        check("بارگذاری کارت ملی در پرونده‌ی قبلی", r.status_code == 200, r.text)
        r = c.patch(f"/cases/{k1}/service-periods/{sp['id']}", headers=A, json={"status": "فارغ‌التحصیل"})
        check("دوره‌ی آخر قرارداد فارغ‌التحصیل ← کل پرونده فارغ‌التحصیل", r.status_code == 200
              and c.get(f"/cases/{k1}", headers=A).json()["status"] == "GRADUATED", (r.text, c.get(f"/cases/{k1}", headers=A).json()["status"]))

        # ۰۵: کاردانی فارغ‌التحصیل ← پرونده فعال می‌ماند
        q = person()
        k5 = case(q["id"], "05", "14030105001")
        sp5 = period(k5, "02")
        c.patch(f"/cases/{k5}/service-periods/{sp5['id']}", headers=A, json={"status": "فارغ‌التحصیل"})
        check("کاردانیِ قرارداد ۰۵ ← پرونده فعال می‌ماند", c.get(f"/cases/{k5}", headers=A).json()["status"] == "ACTIVE")

        # «ادامه‌ی تحصیل دارد» (final=False) برای دوره‌ی آخر پذیرفته نمی‌شود
        z = person()
        kz = case(z["id"], "02", "14030102007")
        spz = period(kz, "02")
        c.post(f"/cases/{kz}/folder", headers=A, params={"folder_path": str(TMP / "Mossese" / "x" / "z 14030102007")})
        (TMP / "Mossese" / "x" / "z 14030102007").mkdir(parents=True, exist_ok=True)
        r = c.post(f"/cases/{kz}/graduate", headers=A, json={"service_period_id": spz["id"], "final": False})
        check("فارغ‌التحصیلی دوره‌ی آخر با final=False هم کل پرونده را می‌بندد", r.status_code == 200
              and c.get(f"/cases/{kz}", headers=A).json()["status"] == "GRADUATED", r.text)

        # مهاجرت شروع: دوره‌ی آخر فارغ‌التحصیل ولی پرونده فعال مانده
        w = person()
        kw = case(w["id"], "06", "14030106002")
        spw = period(kw, "06")
        with SessionLocal() as db:
            db.get(models.ServicePeriod, spw["id"]).status = "فارغ‌التحصیل"
            db.commit()
            n = services.migrate_finished_cases(db)
        check("مهاجرت: پرونده‌ی فعالِ تمام‌شده به فارغ‌التحصیل‌ها رفت", n >= 1 and c.get(f"/cases/{kw}", headers=A).json()["status"] == "GRADUATED", n)
        with SessionLocal() as db:
            check("مهاجرت کاردانیِ ۰۵ را نمی‌بندد", services.migrate_finished_cases(db) == 0 and db.get(models.Case, k5).status == "ACTIVE")

        # (۲) پرونده‌ی ارشد برای همان شخص: مدارک شخصی همان فایل (D-168، بی‌کپی)، سابقه
        r = c.post("/cases", headers=A, json={"person_id": p["id"], "level": "04", "advisor_id": me})
        check("پرونده‌ی ارشد برای فارغ‌التحصیل ساخته شد", r.status_code == 200, r.text)
        k4 = r.json()["id"]
        d4 = next((d for d in c.get(f"/cases/{k4}/documents", headers=A).json() if d["doc_type"] == "کارت ملی"), None)
        check("کارت ملی از پرونده‌ی قبلی آمد", d4 is not None and d4["status"] == "UPLOADED" and d4.get("shared_from") == "14030103019", d4)
        with SessionLocal() as db:
            new = db.get(models.Document, d4["id"])
            old = db.get(models.Document, doc["id"])
            check("همان فایل، بدون کپی (D-168)", new.file_path == old.file_path and Path(old.file_path).read_bytes() == b"\xff\xd8kart",
                  (new.file_path, old.file_path))
        check("مدارکی که قبلاً نبود ناقص می‌ماند", all(d["status"] == "MISSING" for d in c.get(f"/cases/{k4}/documents", headers=A).json() if d["doc_type"] != "کارت ملی"))
        hist = c.get(f"/cases/{k4}/other-cases", headers=A).json()
        check("سابقه: پرونده‌ی کارشناسی با کد و دوره‌ها", len(hist) == 1 and hist[0]["code"] == "14030103019" and hist[0]["status"] == "GRADUATED"
              and hist[0]["periods"][0]["accepted_university"] == "برج آوران" and hist[0]["periods"][0]["status"] == "فارغ‌التحصیل", hist)
        check("سابقه در پرونده‌ی قبلی هم پرونده‌ی ارشد را نشان می‌دهد", [x["case_id"] for x in c.get(f"/cases/{k1}/other-cases", headers=A).json()] == [k4])

        # (۳) سنجش: همان شخص دوباره در همان لیست
        per = c.post("/sanjesh/periods", headers=A, json={"title": "لیست سنجش ارشد 1405", "season": "سالانه_ارشد"}).json()
        e1 = c.post(f"/sanjesh/periods/{per['id']}/entries", headers=A, json={"full_name": "محمد اعظمی", "national_id": p["national_id"], "phone": "0912",
                                                                           "advisor_id": me, "tracking_no": "111"}).json()
        r = c.post(f"/sanjesh/periods/{per['id']}/entries", headers=A, json={"full_name": "محمد اعظمی", "national_id": p["national_id"], "phone": "0999",
                                                                          "advisor_id": me, "case_id": k4, "person_id": p["id"], "tracking_no": "222",
                                                                          "file_no": "333", "majors": ["مدیریت ورزشی"]})
        j = r.json()
        check("ردیف تکراری ساخته نشد", r.status_code == 200 and j["id"] == e1["id"] and j["merged"] is True, r.text)
        check("فقط خانه‌های خالی پر شد", (j["tracking_no"], j["phone"], j["file_no"], j["case_id"], j["majors"]) == ("111", "0912", "333", k4, ["مدیریت ورزشی"]), j)
        check("یک ردیف در لیست", len(c.get(f"/sanjesh/periods/{per['id']}/entries", headers=A).json()) == 1)

    print("\nFAILED:" if FAILED else "\nهمه‌ی تست‌ها گذشت.", FAILED or "")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

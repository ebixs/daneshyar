"""
D-149: (۱) پذیرش نهایی ۰۵ + هم‌زمان پیوسته (همان پرونده و کد، دوره‌ی پیوسته)؛ (۲) آخرین مدرک بعد از هر فارغ‌التحصیلی؛
(۳) ساخت لیست سنجش فقط مدیر/دسترسی کل؛ (۴) مدارک سنجش هر مرحله جدا و بدون انتقال به پرونده‌ی بعدی.
داده‌ها ساختگی است.

    python -m tests.test_d149
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_149_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["EXCEL_WRITEBACK"] = "0"
os.environ["AUTO_BACKUP"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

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
        c.post("/users", headers=A, json={"full_name": "کارشناس", "username": "k1", "role": "کارشناس", "password": "secret1"})
        K = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "k1", "password": "secret1"}).json()["token"]}
        c.post("/universities", headers=A, json={"name": "صنایع", "education_system": "علمی‌کاربردی"})

        # (۳) ساخت لیست سنجش
        check("کارشناس لیست سنجش نمی‌سازد", c.post("/sanjesh/periods", headers=K, json={"title": "x", "season": "مهر"}).status_code == 403)
        per = c.post("/sanjesh/periods", headers=A, json={"title": "لیست سنجش مهر 1405", "season": "مهر"})
        check("مدیر/دسترسی کل لیست می‌سازد", per.status_code == 200, per.text)
        per = per.json()

        # (۱) ۰۵ + پیوسته
        p = c.post("/people", headers=A, json={"first_name": "سارا", "last_name": "پیوسته", "national_id": "0012345911", "phone_mobile": "0912"}).json()
        k5 = c.post("/cases", headers=A, json={"person_id": p["id"], "level": "05", "advisor_id": me, "same_time_peyvaste": True}).json()["id"]
        assert c.post(f"/cases/{k5}/set-code", headers=A, json={"code": "14050105001"}).status_code == 200
        e = c.post(f"/sanjesh/periods/{per['id']}/entries", headers=A, json={
            "full_name": "سارا پیوسته", "national_id": "0012345911", "phone": "0912", "level": "05", "advisor_id": me, "person_id": p["id"],
            "case_id": k5, "education_system": "علمی‌کاربردی", "same_time_peyvaste": True, "majors": ["حسابداری"],
            "majors_pv": ["مدیریت"], "tracking_no_pv": "777", "file_no_pv": "888"}).json()
        check("ثبت‌نام پیوسته جدا ذخیره شد", (e["majors_pv"], e["tracking_no_pv"]) == (["مدیریت"], "777"), e)
        res = lambda **kw: c.post(f"/sanjesh/entries/{e['id']}/result", headers=A, params=kw)  # noqa: E731
        res(result="مجاز", accepted_university="صنایع")
        j = res(result="مجاز", result2="قبول", accepted_university="صنایع", side="pv").json()
        check("نتیجه‌ی جدای پیوسته", (j["result"], j["result2_pv"], j["accepted_university_pv"]) == ("مجاز", "قبول", "صنایع")
              and j["passed_sides"] == ["main", "pv"], j)
        r = c.post(f"/sanjesh/entries/{e['id']}/to-services", headers=A, json={"entry_year": 1405, "entry_term": "مهر"})
        check("هر دو قبول ← باید پذیرش نهایی انتخاب شود", r.status_code == 422 and "پذیرش نهایی" in r.text, r.text)
        r = c.post(f"/sanjesh/entries/{e['id']}/to-services", headers=A, json={"entry_year": 1405, "entry_term": "مهر", "side": "pv"})
        sps = c.get(f"/cases/{k5}/service-periods", headers=A).json()
        check("پذیرش پیوسته ← دوره‌ی «کارشناسی پیوسته» در همان پرونده‌ی ۰۵", r.status_code == 200 and r.json()["final_side"] == "pv"
              and [s["level"] for s in sps] == ["06"] and sps[0]["major"] == "مدیریت", (r.text, sps))
        check("کد پرونده عوض نشد", c.get(f"/cases/{k5}", headers=A).json()["institute_code"] == "14050105001")
        r = c.post(f"/cases/{k5}/service-periods", headers=A, json={"entry_year": 1406, "entry_term": "مهر", "level": "02", "major": "x", "accepted_university": "صنایع"})
        check("بعد از پیوسته، کاردانی در همین قرارداد باز نمی‌شود", r.status_code == 409, r.text)

        # (۴) مدارک سنجش
        st = c.get(f"/cases/{k5}/sanjesh-docs", headers=A).json()
        check("مرحله‌های سنجش ۰۵ + پیوسته", [x["stage"] for x in st] == ["02", "03", "06"] and len(st[0]["items"]) == 3, st)
        up = lambda stage, kind, H=A: c.post(f"/cases/{k5}/sanjesh-docs/upload", headers=H, data={"stage": stage, "kind": kind},  # noqa: E731
                                             files={"file": ("a.pdf", b"%PDF-1.4 x", "application/pdf")})
        r = up("06", "کارت سنجش")
        check("کارت سنجش پیوسته بارگذاری شد", r.status_code == 200 and r.json()["doc_type"] == "کارت سنجش — کارشناسی پیوسته", r.text)
        check("برگه نتایج کاردانی جدا", up("02", "برگه اعلام نتایج سنجش").status_code == 200)
        check("مرحله‌ی خارج از قرارداد پذیرفته نمی‌شود", up("04", "کارت سنجش").status_code == 422)
        check("نوع نامعتبر پذیرفته نمی‌شود", up("02", "چیز دیگر").status_code == 422)
        st = {x["stage"]: {i["kind"]: i["document_id"] for i in x["items"]} for x in c.get(f"/cases/{k5}/sanjesh-docs", headers=A).json()}
        check("هر مرحله جدا", st["06"]["کارت سنجش"] and not st["02"]["کارت سنجش"] and st["02"]["برگه اعلام نتایج سنجش"], st)
        missing = c.get(f"/cases/{k5}/summary", headers=A).json()["docs_missing"]
        r = c.delete(f"/cases/{k5}/documents/{st['06']['کارت سنجش']}/file", headers=A)
        check("حذف فایل مدرک سنجش، مدرک ناقص اضافه نمی‌کند", r.status_code == 200 and c.get(f"/cases/{k5}/summary", headers=A).json()["docs_missing"] == missing, r.text)

        # (۱ ادامه) فارغ‌التحصیلی پیوسته ← پایان کل پرونده؛ (۲) آخرین مدرک
        r = c.patch(f"/cases/{k5}/service-periods/{sps[0]['id']}", headers=A, json={"status": "فارغ‌التحصیل"})
        check("فارغ‌التحصیلی پیوسته ← کل پرونده‌ی ۰۵ فارغ‌التحصیل", c.get(f"/cases/{k5}", headers=A).json()["status"] == "GRADUATED", r.text)
        info = c.get(f"/people/{p['id']}", headers=A).json()["education_info"] or {}
        check("آخرین مدرک = کارشناسی، رشته و دانشگاه", (info.get("last_degree"), info.get("last_major"), info.get("last_place"), info.get("last_code"))
              == ("کارشناسی", "مدیریت", "صنایع", "14050105001") and info.get("last_date"), info)

        # پرونده‌ی بعدی (ارشد): مدارک سنجش قبلی کپی نمی‌شود، آخرین مدرک در فرم هست
        k4 = c.post("/cases", headers=A, json={"person_id": p["id"], "level": "04", "advisor_id": me}).json()["id"]
        docs4 = [d["doc_type"] for d in c.get(f"/cases/{k4}/documents", headers=A).json()]
        check("مدارک سنجش به پرونده‌ی جدید منتقل نشد", not any("سنجش" in d for d in docs4), docs4)
        st4 = c.get(f"/cases/{k4}/sanjesh-docs", headers=A).json()
        check("پرونده‌ی ارشد مرحله‌ی سنجش ارشد خودش را دارد و خالی است", [x["stage"] for x in st4] == ["04"]
              and not any(i["document_id"] for i in st4[0]["items"]), st4)

        # دیپلم: آخرین مدرک دیپلم با مدرسه
        q = c.post("/people", headers=A, json={"first_name": "علی", "last_name": "دیپلمی", "national_id": "0012345920", "phone_mobile": "0912"}).json()
        k1 = c.post("/cases", headers=A, json={"person_id": q["id"], "level": "01", "advisor_id": me}).json()["id"]
        sp1 = c.post(f"/cases/{k1}/service-periods", headers=A, json={"entry_year": 1404, "entry_term": "مهر", "level": "01", "major": "ریاضی",
                                                                     "accepted_university": "دبیرستان البرز"}).json()
        c.patch(f"/cases/{k1}/service-periods/{sp1['id']}", headers=A, json={"status": "فارغ‌التحصیل"})
        info = c.get(f"/people/{q['id']}", headers=A).json()["education_info"] or {}
        check("دیپلم: آخرین مدرک دیپلم، مدرسه و رشته‌ی دیپلم", (info.get("last_degree"), info.get("last_place"), info.get("diploma_field"))
              == ("دیپلم", "دبیرستان البرز", "ریاضی"), info)
        check("دیپلم: پرونده هم فارغ‌التحصیل شد", c.get(f"/cases/{k1}", headers=A).json()["status"] == "GRADUATED")
        check("دیپلم مرحله‌ی سنجش ندارد", c.get(f"/cases/{k1}/sanjesh-docs", headers=A).json() == [])

    print("\nFAILED:" if FAILED else "\nهمه‌ی تست‌ها گذشت.", FAILED or "")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

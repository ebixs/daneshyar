"""
D-161/D-162: بستن دوره‌ی خدمت با دلیل، حذف دوره، نسخه، تشکیل پرونده از سنجش و ادامه با همان کد. داده‌ها ساختگی است.

    python -m tests.test_d146
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_161_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["EXCEL_WRITEBACK"] = "0"
os.environ["AUTO_BACKUP"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import models  # noqa: E402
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

        def user(u, role):
            uid = c.post("/users", headers=A, json={"full_name": u, "username": u, "role": role, "password": "secret1"}).json()["id"]
            return uid, {"Authorization": "Bearer " + c.post("/auth/login", json={"username": u, "password": "secret1"}).json()["token"]}
        _, M = user("mgr", "مدیر")
        adv, K = user("jazb", "کارشناس")
        _, K2 = user("jazb2", "کارشناس")

        p = c.post("/people", headers=A, json={"first_name": "سعید", "last_name": "دوره", "national_id": "0012345911"}).json()
        case = c.post("/cases", headers=A, json={"person_id": p["id"], "level": "05", "advisor_id": adv, "status": "ACTIVE"}).json()
        cid = case["id"]
        r = c.post(f"/cases/{cid}/service-periods", headers=A, json={"entry_year": 1403, "entry_term": "مهر", "level": "02", "major": "برق", "accepted_university": "صنایع"})
        sp1 = r.json()
        check("دوره‌ی اول", r.status_code == 200, r.text)
        r = c.post(f"/cases/{cid}/service-periods", headers=A, json={"entry_year": 1404, "entry_term": "مهر", "level": "02", "major": "کامپیوتر", "accepted_university": "صنایع"})
        check("دوره‌ی تازه با دوره‌ی باز ← دلیل بستن می‌خواهد", r.status_code == 409 and "دلیل" in r.text, r.text)
        r = c.post(f"/cases/{cid}/service-periods", headers=A, json={"entry_year": 1404, "entry_term": "مهر", "level": "02", "major": "کامپیوتر",
                                                                   "accepted_university": "صنایع", "close_previous_reason": "تغییر رشته"})
        check("با دلیل «تغییر رشته» باز شد", r.status_code == 200, r.text)
        sps = {x["id"]: x for x in c.get(f"/cases/{cid}/service-periods", headers=A).json()}
        check("دوره‌ی قبلی «بسته‌شده» با دلیل", sps[sp1["id"]]["status"] == "بسته‌شده" and sps[sp1["id"]]["close_reason"] == "تغییر رشته", sps[sp1["id"]])
        sp2 = r.json()
        r = c.post(f"/cases/{cid}/service-periods", headers=A, json={"entry_year": 1404, "entry_term": "بهمن", "level": "02", "major": "x",
                                                                   "accepted_university": "صنایع", "close_previous_reason": "سایر"})
        check("«سایر» بدون توضیح ← ۴۲۲", r.status_code == 422, r.text)

        # نسخه (ویرایش هم‌زمان)
        v = sp2["row_version"]
        r1 = c.patch(f"/cases/{cid}/service-periods/{sp2['id']}", headers=A, json={"major": "کامپیوتر نرم‌افزار", "row_version": v})
        r2 = c.patch(f"/cases/{cid}/service-periods/{sp2['id']}", headers=A, json={"major": "کامپیوتر سخت‌افزار", "row_version": v})
        check("ذخیره‌ی اول با نسخه", r1.status_code == 200, r1.text)
        check("ذخیره‌ی دوم با نسخه‌ی کهنه ← ۴۰۹", r2.status_code == 409 and "دوباره باز" in r2.text, r2.text)

        # حذف دوره
        check("مدیر دوره را حذف نمی‌کند", c.delete(f"/cases/{cid}/service-periods/{sp1['id']}", headers=M).status_code == 403)
        r = c.delete(f"/cases/{cid}/service-periods/{sp1['id']}", headers=A)
        check("دسترسی کل دوره را کلاً حذف می‌کند", r.status_code == 200 and len(c.get(f"/cases/{cid}/service-periods", headers=A).json()) == 1, r.text)

        # بستن دوره با «فارغ‌التحصیل» و ادامه‌ی ۰۵ از سنجش
        r = c.post(f"/cases/{cid}/service-periods/{sp2['id']}/close", headers=A, json={"reason": "فارغ‌التحصیل"})
        check("بستن با فارغ‌التحصیل", r.status_code == 200 and r.json()["status"] == "فارغ‌التحصیل", r.text)
        with SessionLocal() as db:
            k = db.get(models.Case, cid)
            k.status, k.institute_code = "GRADUATED", "14030105001"  # مثل اکسل: پرونده‌ی کاردانیِ فارغ‌التحصیل
            db.commit()
        per = c.post("/sanjesh/periods", headers=A, json={"title": "سنجش مهر ۱۴۰۵", "season": "مهر"}).json()
        e = c.post(f"/sanjesh/periods/{per['id']}/entries", headers=A, json={"full_name": "سعید دوره", "national_id": "0012345911", "phone": "0912",
                                                                             "level": "05", "advisor_id": adv, "education_system": "علمی‌کاربردی"}).json()
        check("ردیف بی‌پرونده: کارشناس جذبِ خودش «تشکیل پرونده» دارد",
              next(x for x in c.get(f"/sanjesh/periods/{per['id']}/entries", headers=K).json() if x["id"] == e["id"])["can_form_case"])
        check("کارشناس جذبِ دیگر ندارد", not any(x.get("can_form_case") for x in c.get(f"/sanjesh/periods/{per['id']}/entries", headers=K2).json()))
        o = c.get(f"/sanjesh/entries/{e['id']}/case-options", headers=K).json()
        check("پیشنهاد: ادامه با همان پرونده (قرارداد ۰۵ کارشناسی را پوشش می‌دهد)", o["suggest"] == {"mode": "continue", "case_id": cid}, o)
        check("سال و ورودی از عنوان دوره", o["entry_year"] == 1405 and o["entry_term"] == "مهر", o)
        r = c.post(f"/sanjesh/entries/{e['id']}/form-case", headers=K, json={"mode": "continue", "case_id": cid})
        check("ادامه با همان کد", r.status_code == 200 and r.json()["case_code"] == "14030105001" and r.json()["case_status"] == "SANJESH", r.text)
        c.post(f"/sanjesh/entries/{e['id']}/result", headers=A, params={"result": "مجاز", "accepted_university": "صنایع"})
        r = c.post(f"/sanjesh/entries/{e['id']}/to-services", headers=A, json={"entry_year": 1405, "entry_term": "مهر", "major": "برق"})
        check("انتقال به خدمات: دوره‌ی کارشناسی در همان پرونده", r.status_code == 200, r.text)
        sps = c.get(f"/cases/{cid}/service-periods", headers=A).json()
        check("دوره‌ی کارشناسی باز شد و پرونده فعال", any(x["level"] == "03" and x["status"] == "خدمات" for x in sps)
              and c.get(f"/cases/{cid}", headers=A).json()["status"] == "ACTIVE", sps)

        # پرونده‌ی تازه از ردیف بدون شخص
        e2 = c.post(f"/sanjesh/periods/{per['id']}/entries", headers=A, json={"full_name": "نرگس تازه", "national_id": "0012345920", "phone": "0935",
                                                                              "level": "02", "advisor_id": adv, "education_system": "غیرانتفاعی"}).json()
        o = c.get(f"/sanjesh/entries/{e2['id']}/case-options", headers=K).json()
        check("بدون پرونده ← پیشنهاد پرونده‌ی تازه", o["suggest"]["mode"] == "new" and o["cases"] == [], o)
        r = c.post(f"/sanjesh/entries/{e2['id']}/form-case", headers=K, json={"mode": "new", "contract_level": "05", "entry_year": 1405, "entry_term": "مهر"})
        check("پرونده‌ی تازه با قرارداد ۰۵ و کد", r.status_code == 200 and (r.json()["case_code"] or "").startswith("14050105"), r.text)
        with SessionLocal() as db:
            pp = db.query(models.Person).filter_by(national_id="0012345920").one()
            check("شخص از ردیف ساخته شد", (pp.first_name, pp.last_name, pp.phone_mobile) == ("نرگس", "تازه", "0935"))
        check("دوباره تشکیل ← ۴۰۹", c.post(f"/sanjesh/entries/{e2['id']}/form-case", headers=K, json={"mode": "new", "contract_level": "02"}).status_code == 409)

        # انتقال با دوره‌ی باز ← دلیل
        e3 = c.post(f"/sanjesh/periods/{per['id']}/entries", headers=A, json={"full_name": "سعید دوره", "national_id": "0012345911", "phone": "0912",
                                                                              "level": "05", "advisor_id": adv, "education_system": "علمی‌کاربردی"}).json()
        check("ردیف تکراری همان شخص در همان دوره ادغام می‌شود (D-148)", e3["id"] == e["id"], e3)

    print("\nFAILED:" if FAILED else "\nهمه‌ی تست‌ها گذشت.", FAILED or "")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

"""
تست سرتاسری API (بازبینی 1405/07/20) — کل مسیر ثبت‌نام تا کنسلی، به‌علاوه‌ی
رگرسیون باگ‌های B1 تا B6.

اجرا (از پوشه‌ی backend):
    python -m tests.test_api_flow

روی یک دیتابیس SQLite و پوشه‌ی بایگانی موقت اجرا می‌شود؛ به داده‌ی واقعی دست نمی‌زند.
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_test_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services import today_jalali  # noqa: E402

FAILED = []


def check(name, response, status=200):
    ok = response.status_code == status
    print(("✔" if ok else "✘"), name, response.status_code, "" if ok else response.text[:200])
    if not ok:
        FAILED.append(name)
    try:
        return response.json()
    except ValueError:
        return None


def main():
    M = 1_000_000
    with TestClient(app, raise_server_exceptions=False) as c:
        check("health", c.get("/health"))
        # D-84: بدون ورود هیچ داده‌ای برنمی‌گردد؛ اولین اجرا = راه‌اندازی دسترسی‌کل
        check("بدون ورود → ۴۰۱", c.get("/cases"), 401)
        assert c.get("/auth/status").json()["needs_setup"] is True
        s = check("راه‌اندازی اولیه", c.post("/auth/setup", json={"full_name": "ابراهیم", "username": "admin", "password": "secret1"}))
        c.headers["Authorization"] = "Bearer " + s["token"]
        # B1: ساخت کاربر با bcrypt جدید
        k = check("B1 ساخت کاربر", c.post("/users", json={"full_name": "کارشناس", "role": "کارشناس", "username": "k1", "password": "secret1"}))
        mgr = check("ساخت مدیر", c.post("/users", json={"full_name": "مدیر", "role": "مدیر", "username": "m1", "password": "secret1"}))
        check("B1 پسورد خیلی بلند → ۴۲۲", c.post("/users", json={"full_name": "x", "role": "کارشناس", "username": "k9", "password": "پ" * 60}), 422)

        types = check("فهرست پیش‌فرض مدارک", c.get("/document-types"))
        assert types and any(t["name"] == "ریز نمرات" for t in types)

        p = check("ساخت شخص", c.post("/people", json={"first_name": "علی", "last_name": "نمونه", "national_id": "0012345678", "gender": "زن"}))
        case = check("ساخت پرونده‌ی مؤسسه", c.post("/cases", json={"person_id": p["id"], "level": "03", "advisor_id": k["id"], "status": "ACTIVE"}))
        docs = check("چک‌لیست مدارک خودکار", c.get(f"/cases/{case['id']}/documents"))
        names = {d["doc_type"] for d in docs}
        assert "عکس پرسنلی" in names and "پایان خدمت / معافیت" not in names, names  # خانم: پایان خدمت ندارد

        # B2
        pend = check("B2 لیست در انتظار تأیید", c.get("/cases/pending-approval"))
        assert any(x["id"] == case["id"] for x in pend)

        case = check("صدور کد", c.post(f"/cases/{case['id']}/allocate-code", json={"year": 1405, "entry": "01"}))
        assert case["institute_code"] == "14050103001"
        check("ساخت پوشه", c.post(f"/cases/{case['id']}/create-folder"))
        ct = check("قرارداد ۱۲ قسطی", c.post(f"/cases/{case['id']}/contracts", json={
            "contract_type": "دانشگاهی", "contract_date": "1405/08/01", "total_amount": 800 * M, "discount": 100 * M,
            "prepay_amount": 100 * M, "prepay_date": "1405/08/15", "payment_ref": "412123",
            "normal_installment": 50 * M, "installment_day": 15}))
        assert ct["contract_no"] == "001/03/01/1405" and len(ct["payment_plan_rows"]) == 13
        check("قرارداد ۳ میلیارد ریالی", c.post(f"/cases/{case['id']}/contracts", json={
            "contract_type": "دانشگاهی", "contract_date": "1405/08/01", "total_amount": 3000 * M,
            "normal_installment": 500 * M, "installment_day": 5}))

        # D-75: تغییر وضعیت مدرک در طول زمان
        doc = next(d for d in docs if d["doc_type"] == "ریز نمرات")
        d1 = check("مدرک: کامل شد", c.patch(f"/cases/{case['id']}/documents/{doc['id']}", json={"status": "UPLOADED"}))
        assert d1["status"] == "UPLOADED"
        d2 = check("مدرک: دوباره ناقص", c.patch(f"/cases/{case['id']}/documents/{doc['id']}", json={"status": "MISSING", "note": "کپی ناخوانا"}))
        assert d2["status"] == "MISSING"
        nt = check("نوع مدرک جدید", c.post("/document-types", json={"name": "گواهی سلامت", "levels": ["03"]}))
        check("هم‌گام‌سازی چک‌لیست", c.post(f"/cases/{case['id']}/documents/sync-checklist"))
        check("غیرفعال‌کردن نوع مدرک", c.patch(f"/document-types/{nt['id']}", json={"active": False}))

        check("تأیید مالی", c.post(f"/cases/{case['id']}/approve-finance", params={"decision": "APPROVED", "approver_id": mgr["id"]}))
        check("دوره‌ی خدمت", c.post(f"/cases/{case['id']}/service-periods", json={"entry_year": 1405, "entry_term": "مهر", "level": "03"}))

        # B4 + B5: نمایندگی جدید و قرارداد نمایندگی
        ag = check("نمایندگی جدید ۰۴", c.post("/agencies", json={"code": "04", "name": "نمایندگی تست"}))
        p2 = check("شخص ۲", c.post("/people", json={"first_name": "سارا", "last_name": "آزمایشی", "national_id": "0098765432"}))
        ac = check("پرونده‌ی نمایندگی", c.post("/cases", json={"person_id": p2["id"], "level": "02", "advisor_id": k["id"], "agency_id": ag["id"], "status": "ACTIVE"}))
        ac = check("B4 کد نمایندگی ۰۴", c.post(f"/cases/{ac['id']}/allocate-code", json={"year": 1405}))
        assert ac["agency_code"] == "4050402001"
        act = check("B5 قرارداد نمایندگی", c.post(f"/cases/{ac['id']}/contracts", json={
            "contract_type": "دانشگاهی", "contract_date": "1405/08/01", "total_amount": 100 * M,
            "normal_installment": 10 * M, "installment_day": 5}))
        assert act["contract_no"] == "001/02/04/405", act["contract_no"]

        # B6
        p6 = check("شخص B6", c.post("/people", json={"first_name": "نگار", "last_name": "پیوسته", "national_id": "0011111111"}))
        c05 = check("B6 پرونده‌ی ۰۵ هم‌زمان پیوسته", c.post("/cases", json={"person_id": p6["id"], "level": "05", "status": "ACTIVE", "advisor_id": k["id"], "same_time_peyvaste": True}))
        assert c05["same_time_peyvaste"] is True
        check("B6 پیوسته برای غیر ۰۵ → ۴۲۲", c.post("/cases", json={"person_id": p6["id"], "level": "03", "advisor_id": k["id"], "same_time_peyvaste": True}), 422)

        # D-76: سال پوشه از امروز
        jy = today_jalali()[0]
        g = check("فارغ‌التحصیلی بدون سال", c.post(f"/cases/{case['id']}/graduate", json={"final": False}))
        assert f"/{jy}/" in g["copy_folder_path"].replace("\\", "/"), g["copy_folder_path"]
        letter = TMP / "letter.pdf"
        letter.write_bytes(b"%PDF-1.4 test")
        cn = check("کنسلی بدون سال و تاریخ", c.post(f"/cases/{case['id']}/cancel", json={"cancel_reason": "انصراف", "rescission_letter_path": str(letter)}))
        assert cn["cancel_date"].startswith(str(jy))
        check("کنسلی‌های در انتظار تأیید", c.get("/cancellations/pending-approval"))

        # سنجش + B3
        per = check("دوره‌ی سنجش", c.post("/sanjesh/periods", json={"title": "لیست سنجش بهمن ۱۴۰۵", "season": "بهمن"}))
        e = check("ردیف سنجش بدون دانشگاه", c.post(f"/sanjesh/periods/{per['id']}/entries", json={
            "full_name": "رضا", "national_id": "0011111111", "phone": "0912", "level": "02", "majors": ["حسابداری"], "advisor_id": k["id"]}))
        assert e["is_complete"] is False  # دانشگاه (نظام) خالی است
        e = check("PATCH ردیف سنجش", c.patch(f"/sanjesh/entries/{e['id']}", json={"education_system": "علمی‌کاربردی", "tracking_no": "123", "file_no": "456"}))
        assert e["is_complete"] is True
        check("B3 نتیجه‌ی مجوز + دانشگاه", c.post(f"/sanjesh/entries/{e['id']}/result", params={"result": "مجوز", "accepted_university": "برج آوران"}))
        for res in ("قبول", "مجاز", "مجازشم"):  # D-79: همه جز مردود مجازند
            check(f"نتیجه‌ی {res} + دانشگاه", c.post(f"/sanjesh/entries/{e['id']}/result", params={"result": res, "accepted_university": "برج آوران"}))
        assert c.post(f"/sanjesh/entries/{e['id']}/result", params={"result": "نامعلوم"}).status_code == 422
        r = check("مردود دانشگاه را پاک می‌کند", c.post(f"/sanjesh/entries/{e['id']}/result", params={"result": "مردود"}))
        assert r["accepted_university"] is None
        check("کنسلی در سنجش", c.patch(f"/sanjesh/entries/{e['id']}", json={"registration_status": "کنسل_کرده"}))
        check("آلارم‌ها", c.get("/sanjesh/alarms"))

        # endpoint های رابط کاربری
        lst = check("لیست پرونده‌ها", c.get("/cases"))
        # D-108: کنسلی‌ها در لیست پرونده‌ها نیستند (فقط با فیلتر یا در فضای کنسلی‌ها)
        assert lst["total"] == 3 - lst["counts"]["CANCELLED"] and set(lst["counts"]) == {"SANJESH", "ACTIVE", "GRADUATED", "CANCELLED", "DORMANT"}
        assert c.get("/cases", params={"status": "CANCELLED"}).json()["total"] == lst["counts"]["CANCELLED"]
        found = check("جستجو با کد", c.get("/cases", params={"q": "۱۴۰۵۰۱۰۳۰۰۱"}))
        assert found["total"] == 1 and found["items"][0]["full_name"] == "علی نمونه"
        found = check("جستجو با نام", c.get("/cases", params={"q": "سارا"}))
        assert found["total"] == 1  # D-112: B6 حالا شخص جدا دارد
        check("فیلتر نمایندگی", c.get("/cases", params={"agency": str(ag["id"])}))
        check("فیلتر کسری مدارک", c.get("/cases", params={"missing_docs": True}))
        upd = check("تعیین کارشناس ستادی", c.patch(f"/cases/{ac['id']}", json={"staff_officer_id": mgr["id"]}))
        assert upd["staff_officer_id"] == mgr["id"]
        sm = check("خلاصه‌ی پرونده", c.get(f"/cases/{ac['id']}/summary"))
        assert sm["staff_officer_name"] == "مدیر" and sm["agency_name"] == "نمایندگی تست"
        check("ویرایش شخص", c.patch(f"/people/{p2['id']}", json={"city": "تهران", "religion": "اسلام"}))
        sps = check("دوره‌های خدمت", c.get(f"/cases/{case['id']}/service-periods"))
        terms = check("ترم‌ها (۶ خانه)", c.get(f"/service-periods/{sps[0]['id']}/terms"))
        assert len(terms) == 6
        t1 = check("ثبت انتخاب واحد ترم ۱", c.put(f"/service-periods/{sps[0]['id']}/terms/ترم۱", json={"unit_selection_status": "انجام‌شد", "exam_type": "حضوری"}))
        assert t1["unit_selection_status"] == "انجام‌شد"
        dash = check("خلاصه‌ی داشبورد", c.get("/dashboard/summary"))
        assert dash["cases"]["active"] == 2 and len(dash["monthly"]) == 6 and dash["advisors"]
        # D-88: ثبت‌نام → «در سنجش» → قبولی → «انتقال به لیست خدمات»
        p9 = check("شخص جدید برای روند سنجش", c.post("/people", json={"first_name": "نسیم", "last_name": "روند", "national_id": "0019999999"}))
        c9 = check("پرونده‌ی تازه = در سنجش", c.post("/cases", json={"person_id": p9["id"], "level": "03", "advisor_id": k["id"]}))
        assert c9["status"] == "SANJESH", c9
        dip = check("دیپلم مستقیم فعال", c.post("/cases", json={"person_id": p9["id"], "level": "01", "advisor_id": k["id"]}))
        assert dip["status"] == "ACTIVE"
        e9 = check("ثبت پرونده در لیست سنجش", c.post(f"/sanjesh/periods/{per['id']}/entries", json={
            "full_name": "نسیم روند", "national_id": "0019999999", "phone": "0912", "level": "03", "majors": ["حسابداری"],
            "education_system": "علمی‌کاربردی", "advisor_id": k["id"], "case_id": c9["id"], "person_id": p9["id"]}))
        assert e9["case_status"] == "SANJESH"
        check("انتقال پیش از قبولی ممنوع", c.post(f"/sanjesh/entries/{e9['id']}/to-services", json={"entry_year": 1405, "entry_term": "بهمن"}), 409)
        check("قبولی", c.post(f"/sanjesh/entries/{e9['id']}/result", params={"result": "مجازشم", "accepted_university": "واحد ۳۰"}))
        t = check("انتقال به لیست خدمات", c.post(f"/sanjesh/entries/{e9['id']}/to-services", json={"entry_year": 1405, "entry_term": "بهمن", "university_student_id": "40312345"}))
        assert t["transferred_period_id"] and t["case_status"] == "ACTIVE", t
        sp9 = c.get(f"/cases/{c9['id']}/service-periods").json()
        assert sp9[0]["accepted_university"] == "واحد ۳۰" and sp9[0]["major"] == "حسابداری", sp9
        check("انتقال دوباره ممنوع", c.post(f"/sanjesh/entries/{e9['id']}/to-services", json={"entry_year": 1405, "entry_term": "بهمن"}), 409)
        li = c.get("/cases", params={"q": "نسیم"}).json()
        assert li["counts"]["ACTIVE"] == 2 and any(i["student_id"] == "40312345" for i in li["items"]), li
        assert c.get("/cases", params={"q": "40312345"}).json()["total"] == 1  # جستجو با شماره دانشجویی

        # D-90: سری شناسنامه‌ی سه‌بخشی و سوابق تحصیلی روی شخص ذخیره می‌شوند
        edu = {"diploma_field": "علوم تجربی", "diploma_date": "1399/04", "gpa": "17.5", "priorities": ["حسابداری", "مدیریت"]}
        pp = check("ذخیره‌ی سوابق تحصیلی", c.patch(f"/people/{p9['id']}", json={"id_series": "32 د 123456", "education_info": edu, "birth_date": "1380/02/03"}))
        assert pp["education_info"] == edu and pp["id_series"] == "32 د 123456", pp


    print()
    if FAILED:
        print(f"✘ {len(FAILED)} مورد شکست خورد: {FAILED}")
        sys.exit(1)
    print("همه‌ی تست‌های API موفق بود ✔")


if __name__ == "__main__":
    main()

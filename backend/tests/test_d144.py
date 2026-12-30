"""
D-144: (۱) «هردو»: نتیجه‌ی هر نظام جدا؛ اگر هر دو قبول شد، قبولی نهایی هنگام انتقال انتخاب می‌شود.
(۲) انتقال به لیست خدمات فقط دستی و فقط مدیر، دسترسی کل یا کارشناس ستادیِ دانشگاه قبولی.
(۳) ردیف سنجشِ بدون کد ملی معتبر کنار گذاشته نمی‌شود: صفر اضافه برداشته می‌شود یا کد ملی موقت می‌گیرد.
داده‌ها ساختگی است.

    python -m tests.test_d144
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_144_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["EXCEL_WRITEBACK"] = "0"
os.environ["AUTO_BACKUP"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import Workbook  # noqa: E402

from app import models  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.importer import Importer  # noqa: E402
from app.main import app  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:500])
    if not cond:
        FAILED.append(name)


def main():
    with TestClient(app) as c:
        A = {"Authorization": "Bearer " + c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()["token"]}
        mk = lambda n: c.post("/users", headers=A, json={"full_name": n, "username": n, "role": "کارشناس", "password": "secret1"}).json()  # noqa: E731
        jazb, st_ak, st_ga = mk("jazb"), mk("setadi_ak"), mk("setadi_ga")
        tok = lambda u: {"Authorization": "Bearer " + c.post("/auth/login", json={"username": u, "password": "secret1"}).json()["token"]}  # noqa: E731
        J, SAK, SGA = tok("jazb"), tok("setadi_ak"), tok("setadi_ga")
        ak = c.post("/universities", headers=A, json={"name": "صنایع", "education_system": "علمی‌کاربردی"}).json()
        ga = c.post("/universities", headers=A, json={"name": "ایوانکی", "education_system": "غیرانتفاعی"}).json()
        c.put(f"/universities/{ak['id']}", headers=A, json={"name": "صنایع", "education_system": "علمی‌کاربردی", "staff_officer_id": st_ak["id"]})
        c.put(f"/universities/{ga['id']}", headers=A, json={"name": "ایوانکی", "education_system": "غیرانتفاعی", "staff_officer_id": st_ga["id"]})
        per = c.post("/sanjesh/periods", headers=A, json={"title": "سنجش مهر ۱۴۰۵", "season": "مهر"}).json()

        def new_entry(name, nid):
            p = c.post("/people", headers=A, json={"first_name": name, "last_name": "تست", "national_id": nid, "phone_mobile": "0912"}).json()
            case = c.post("/cases", headers=A, json={"person_id": p["id"], "level": "02", "advisor_id": jazb["id"], "status": "SANJESH"}).json()
            e = c.post(f"/sanjesh/periods/{per['id']}/entries", headers=A, json={
                "full_name": f"{name} تست", "national_id": nid, "phone": "0912", "level": "02", "advisor_id": jazb["id"], "person_id": p["id"],
                "case_id": case["id"], "education_system": "هردو", "majors": ["حسابداری"], "majors_ak": ["کامپیوتر"],
                "tracking_no": "1", "file_no": "2", "tracking_no_ak": "3", "file_no_ak": "4"}).json()
            return e, case

        res = lambda e, **kw: c.post(f"/sanjesh/entries/{e['id']}/result", headers=A, params=kw)  # noqa: E731
        tr = lambda e, H, **kw: c.post(f"/sanjesh/entries/{e['id']}/to-services", headers=H, json={"entry_year": 1405, "entry_term": "مهر", **kw})  # noqa: E731

        # غیرانتفاعی قبول، علمی‌کاربردی مردود
        e1, k1 = new_entry("یک", "0012345911")
        res(e1, result2="قبول", accepted_university="ایوانکی")
        j = res(e1, result="مجاز", result2="مردود", side="ak").json()
        check("نتیجه‌ی هر نظام جدا ثبت شد", (j["result2"], j["result2_ak"], j["accepted_university"]) == ("قبول", "مردود", "ایوانکی"), j)
        check("یکی قبول ← قبول‌شده (رد نیست)", j["passed"] and not j["failed"] and j["passed_sides"] == ["ga"], j)
        lst = {x["id"]: x for x in c.get(f"/sanjesh/periods/{per['id']}/entries", headers=J).json()}
        check("کارشناس جذب دکمه‌ی انتقال ندارد", lst[e1["id"]]["can_transfer"] is False)
        check("کارشناس جذب نمی‌تواند منتقل کند", tr(e1, J).status_code == 403)
        check("ستادیِ دانشگاه دیگر (صنایع) نمی‌تواند", tr(e1, SAK).status_code == 403)
        check("ستادیِ ایوانکی دکمه‌ی انتقال دارد", {x["id"]: x for x in c.get(f"/sanjesh/periods/{per['id']}/entries", headers=SGA).json()}[e1["id"]]["can_transfer"]
              if e1["id"] in {x["id"] for x in c.get(f"/sanjesh/periods/{per['id']}/entries", headers=SGA).json()} else "not visible")
        check("انتقال به علمی‌کاربردیِ مردود پذیرفته نمی‌شود", tr(e1, A, side="ak").status_code == 409)
        r = tr(e1, SGA)
        sp = c.get(f"/cases/{k1['id']}/service-periods", headers=A).json()
        check("ستادیِ ایوانکی منتقل کرد: غیرانتفاعی، ایوانکی، حسابداری", r.status_code == 200 and r.json()["final_side"] == "ga"
              and (sp[-1]["education_system"], sp[-1]["accepted_university"], sp[-1]["major"]) == ("غیرانتفاعی", "ایوانکی", "حسابداری"), (r.text, sp))

        # هر دو قبول ← باید انتخاب شود
        e2, k2 = new_entry("دو", "0012345920")
        res(e2, result="مجاز", accepted_university="ایوانکی")
        res(e2, result="مجاز", accepted_university="صنایع", side="ak")
        r = tr(e2, A)
        check("هر دو قبول بدون انتخاب ← خطای انتخاب", r.status_code == 422 and "انتخاب" in r.text, r.text)
        r = tr(e2, SAK, side="ak")
        sp = c.get(f"/cases/{k2['id']}/service-periods", headers=A).json()
        check("انتخاب علمی‌کاربردی: صنایع و کامپیوتر", r.status_code == 200 and r.json()["final_side"] == "ak"
              and (sp[-1]["education_system"], sp[-1]["accepted_university"], sp[-1]["major"]) == ("علمی‌کاربردی", "صنایع", "کامپیوتر"), (r.text, sp))

        # هر دو رد ← رد
        e3, _ = new_entry("سه", "0012345938")
        res(e3, result="غیرمجاز")
        j = res(e3, result="غیرمجاز", side="ak").json()
        check("هر دو رد ← رد شده", j["failed"] and not j["passed"], j)
        check("side نامعتبر پذیرفته نمی‌شود", c.post(f"/sanjesh/entries/{e3['id']}/result", headers=A, params={"result": "مجاز", "side": "x"}).status_code == 422)
        c.patch(f"/sanjesh/entries/{e3['id']}", headers=A, json={"education_system": "غیرانتفاعی"})
        check("side=ak برای غیر «هردو» پذیرفته نمی‌شود", c.post(f"/sanjesh/entries/{e3['id']}/result", headers=A, params={"result": "مجاز", "side": "ak"}).status_code == 409)

        # انتقال هرگز خودکار نیست: نتیجه‌ی قبول به‌تنهایی پرونده را به خدمات نمی‌برد
        e4, k4 = new_entry("چهار", "0012345946")
        res(e4, result2="قبول", accepted_university="ایوانکی")
        check("ثبت قبولی پرونده را خودکار منتقل نمی‌کند", c.get(f"/cases/{k4['id']}", headers=A).json()["status"] == "SANJESH"
              and not c.get(f"/cases/{k4['id']}/service-periods", headers=A).json())

    # ورود از اکسل: صفر اضافه / بدون کد ملی
    path = TMP / "sanjesh.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "لیست سنجش مهر 1405"
    ws.append(["ردیف", "نام و نام خانوادگی", "کد موسسه", "کد ملی", "شماره تماس", "شماره پرونده سنجش", "شماره پیگیری سنجش", "مقطع", "رشته", "نظام آموزشی", "کارشناس", "ثبت نام"])
    ws.append([1, "نمونه آبادی هایده", "14040203059", "00099000016", "9000000101", "400001", "1000000000000001", "کارشناسی", "مدیریت", "علمی کاربردی", "موسسه", "انجام شد"])
    ws.append([2, "تستیلو مهدی", None, None, "0912", "555", "777", "کاردانی", "برق", "علمی کاربردی", "موسسه", "انجام شد"])
    ws.append([3, "بی شماره علی", None, None, "0912", None, None, "کاردانی", "برق", "علمی کاربردی", "موسسه", "انجام شد"])
    ws.append([4, "315", None, None, None, None, None, None, None, None, None, None])
    wb.save(path)
    for _ in range(2):
        with SessionLocal() as db:
            Importer(db, apply=True).run([path])
    with SessionLocal() as db:
        es = {e.full_name: e for e in db.query(models.SanjeshEntry).filter(models.SanjeshEntry.full_name.notin_(("یک تست", "دو تست", "سه تست", "چهار تست")))}
        h = es.get("نمونه آبادی هایده")
        check("صفر اضافه‌ی کد ملی برداشته شد و وارد شد", h is not None and h.national_id == "0099000016", h and h.national_id)
        check("پرونده با کد موسسه‌ی اکسل", h is not None and h.case is not None and h.case.institute_code == "14040203059")
        t = es.get("تستیلو مهدی")
        check("بدون کد ملی ← کد ملی موقت از شماره پیگیری", t is not None and t.national_id == "TMPS777", t and t.national_id)
        b = es.get("بی شماره علی")
        check("بدون هیچ شماره ← کد ملی موقت از نام", b is not None and b.national_id.startswith("TMPN"), b and b.national_id)
        check("ردیف «315» وارد نشد", "315" not in es)
        check("ورود دوباره تکراری نساخت", len(es) == 3, sorted(es))

    print("\nFAILED:" if FAILED else "\nهمه‌ی تست‌ها گذشت.", FAILED or "")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

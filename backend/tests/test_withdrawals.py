"""
تست فضای «کنسلی / انصرافی» (D-108): درخواست، تأیید مدیر/دسترسی کل، حذف از همه‌ی لیست‌ها، برگشت به جای مشخص.

    python -m tests.test_withdrawals
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_wd_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:400])
    if not cond:
        FAILED.append(name)


def main():
    with TestClient(app) as c:
        s = c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()
        A = {"Authorization": "Bearer " + s["token"]}
        c.post("/users", headers=A, json={"full_name": "کارشناس یک", "username": "k1", "role": "کارشناس", "password": "secret1"})
        K = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "k1", "password": "secret1"}).json()["token"]}
        kid = c.get("/auth/me", headers=K).json()["id"]

        p = c.post("/people", headers=A, json={"first_name": "سارا", "last_name": "رفتنی", "national_id": "0012345679", "phone_mobile": "09120000000"}).json()
        case = c.post("/cases", headers=A, json={"person_id": p["id"], "level": "03", "advisor_id": kid, "status": "ACTIVE"}).json()
        c.post(f"/cases/{case['id']}/allocate-code", headers=A, json={"year": 1405, "entry": "01"})
        folder = Path(c.post(f"/cases/{case['id']}/create-folder", headers=A).json()["folder_path"])
        sp = c.post(f"/cases/{case['id']}/service-periods", headers=A, json={"entry_year": 1405, "entry_term": "مهر", "level": "03", "education_system": "علمی‌کاربردی"}).json()
        per = c.post("/sanjesh/periods", headers=A, json={"title": "سنجش مهر", "season": "مهر"}).json()
        per2 = c.post("/sanjesh/periods", headers=A, json={"title": "سنجش بهمن", "season": "بهمن"}).json()
        e1 = c.post(f"/sanjesh/periods/{per['id']}/entries", headers=A, json={"full_name": "سارا رفتنی", "national_id": "0012345679", "phone": "0912",
                                                                       "level": "03", "advisor_id": kid, "case_id": case["id"], "person_id": p["id"]}).json()

        # ۱) درخواست کارشناس با نامه → در انتظار تأیید؛ هنوز هیچ چیز جابه‌جا نشده
        r = c.post("/withdrawals", headers=K, data={"kind": "انصراف", "reason": "انصراف به دلیل مهاجرت", "case_id": case["id"]},
                   files={"file": ("fasakh.pdf", b"%PDF-1.4 letter", "application/pdf")})
        check("درخواست کارشناس ثبت شد (در انتظار)", r.status_code == 200 and r.json()["status"] == "PENDING" and r.json()["has_letter"], r.text)
        w = r.json()
        check("درخواست تکراری رد می‌شود", c.post("/withdrawals", headers=K, data={"kind": "کنسلی", "reason": "دوباره", "case_id": case["id"]}).status_code == 409)
        check("پیش از تأیید پرونده سر جایش است", c.get(f"/cases/{case['id']}", headers=A).json()["status"] == "ACTIVE" and folder.is_dir())
        lst = c.get("/cases", headers=A).json()["items"]
        check("نشان «در انتظار کنسلی» در لیست پرونده‌ها", any(it["id"] == case["id"] and it["withdraw_pending"] for it in lst))
        check("بدون توضیح نمی‌شود", c.post("/withdrawals", headers=A, data={"kind": "کنسلی", "reason": "", "entry_id": e1["id"]}).status_code == 422)
        check("کارشناس نمی‌تواند تأیید کند", c.post(f"/withdrawals/{w['id']}/decide", headers=K, json={"decision": "APPROVED"}).status_code == 403)

        # ۲) تأیید مدیر → از همه جا کنده می‌شود
        r = c.post(f"/withdrawals/{w['id']}/decide", headers=A, json={"decision": "APPROVED", "note": "تأیید شد"})
        check("تأیید مدیر", r.status_code == 200 and r.json()["status"] == "APPROVED", r.text)
        cs = c.get(f"/cases/{case['id']}", headers=A).json()
        check("پرونده کنسل و پوشه در «کنسلی ها»", cs["status"] == "CANCELLED" and "کنسلی ها" in cs["folder_path"] and not folder.exists())
        check("نامه‌ی فسخ داخل «فصخ نامه»", any((Path(cs["folder_path"]) / "فصخ نامه").iterdir()))
        check("از لیست پرونده‌ها برداشته شد", all(it["id"] != case["id"] for it in c.get("/cases", headers=A).json()["items"]))
        check("از لیست سنجش برداشته شد", c.get(f"/sanjesh/periods/{per['id']}/entries", headers=A).json() == [])
        check("دوره‌ی خدمت بسته شد", c.get(f"/cases/{case['id']}/service-periods", headers=A).json()[0]["status"] == "انصراف")
        space = c.get("/withdrawals", headers=A).json()
        check("در فضای کنسلی‌ها هست", any(x["id"] == w["id"] and x["status"] == "APPROVED" and x["full_name"] == "سارا رفتنی" for x in space))
        check("نامه قابل دانلود", c.get(f"/withdrawals/{w['id']}/letter", headers=A).content == b"%PDF-1.4 letter")

        # ۳) برگشت: فقط مدیر/دسترسی کل، با توضیح و مقصد
        check("کارشناس نمی‌تواند برگرداند", c.post(f"/withdrawals/{w['id']}/restore", headers=K, json={"reason": "برگشت", "target": "services"}).status_code == 403)
        check("برگشت بدون توضیح نمی‌شود", c.post(f"/withdrawals/{w['id']}/restore", headers=A, json={"reason": "", "target": "services"}).status_code == 422)
        r = c.post(f"/withdrawals/{w['id']}/restore", headers=A, json={"reason": "منصرف از انصراف شد", "target": "services", "period_mode": "reopen"})
        check("برگشت به خدمات (همان دوره)", r.status_code == 200 and r.json()["status"] == "RESTORED", r.text)
        cs = c.get(f"/cases/{case['id']}", headers=A).json()
        check("پرونده فعال و پوشه سر جای قبلی", cs["status"] == "ACTIVE" and Path(cs["folder_path"]) == folder and folder.is_dir())
        check("دوره‌ی خدمت دوباره باز شد", c.get(f"/cases/{case['id']}/service-periods", headers=A).json()[0]["status"] == "خدمات")
        check("ردیف سنجش دوباره دیده می‌شود", len(c.get(f"/sanjesh/periods/{per['id']}/entries", headers=A).json()) == 1)

        # ۴) داوطلبِ فقط-سنجش؛ درخواست خود مدیر = تأیید فوری؛ برگشت به دوره‌ی سنجش دیگر
        e2 = c.post(f"/sanjesh/periods/{per['id']}/entries", headers=A, json={"full_name": "رضا تنها", "national_id": "0022222222", "phone": "0913",
                                                                       "level": "02", "advisor_id": kid}).json()
        r = c.post("/withdrawals", headers=A, data={"kind": "کنسلی", "reason": "پشیمان شد", "entry_id": e2["id"]})
        w2 = r.json()
        check("درخواست مدیر همان لحظه اجرا می‌شود", r.status_code == 200 and w2["status"] == "APPROVED" and w2["source"] == "sanjesh", r.text)
        check("ردیف از سنجش برداشته شد", all(x["id"] != e2["id"] for x in c.get(f"/sanjesh/periods/{per['id']}/entries", headers=A).json()))
        check("بی‌پرونده به خدمات برنمی‌گردد", c.post(f"/withdrawals/{w2['id']}/restore", headers=A, json={"reason": "برگشت", "target": "services"}).status_code == 409)
        r = c.post(f"/withdrawals/{w2['id']}/restore", headers=A, json={"reason": "دوباره ثبت‌نام کرد", "target": "sanjesh", "sanjesh_period_id": per2["id"]})
        check("برگشت به دوره‌ی سنجش انتخاب‌شده", r.status_code == 200 and r.json()["restore_target"]["sanjesh_period_id"] == per2["id"], r.text)
        check("ردیف تازه در دوره‌ی مقصد", [x["full_name"] for x in c.get(f"/sanjesh/periods/{per2['id']}/entries", headers=A).json()] == ["رضا تنها"])

        # ۵) رد درخواست
        r = c.post("/withdrawals", headers=K, data={"kind": "فسخ", "reason": "درخواست فسخ", "case_id": case["id"]})
        r = c.post(f"/withdrawals/{r.json()['id']}/decide", headers=A, json={"decision": "REJECTED", "note": "مدارک کامل نیست"})
        check("رد درخواست؛ پرونده فعال می‌ماند", r.json()["status"] == "REJECTED" and c.get(f"/cases/{case['id']}", headers=A).json()["status"] == "ACTIVE")

        # ۶) کنسلی قدیمی (پیش از این فضا) هم دیده و برگردانده می‌شود
        p3 = c.post("/people", headers=A, json={"first_name": "علی", "last_name": "قدیمی", "national_id": "0033333333"}).json()
        c3 = c.post("/cases", headers=A, json={"person_id": p3["id"], "level": "02", "advisor_id": kid, "status": "ACTIVE"}).json()
        c.post(f"/cases/{c3['id']}/allocate-code", headers=A, json={"year": 1405, "entry": "01"})
        c.post(f"/cases/{c3['id']}/create-folder", headers=A)
        c.post(f"/cases/{c3['id']}/cancel-with-letter", headers=A, data={"cancel_reason": "انصراف قدیمی"}, files={"file": ("f.pdf", b"%PDF", "application/pdf")})
        legacy = [x for x in c.get("/withdrawals", headers=A).json() if x["legacy"] and x["case_id"] == c3["id"]]
        check("کنسلی قدیمی در فضای کنسلی‌ها", len(legacy) == 1)
        r = c.post(f"/withdrawals/legacy/{c3['id']}/restore", headers=A, json={"reason": "برگشت", "target": "services", "period_mode": "new",
                                                                         "entry_year": 1405, "entry_term": "بهمن", "level": "02"})
        check("برگشت کنسلی قدیمی با دوره‌ی خدمت تازه", r.status_code == 200 and c.get(f"/cases/{c3['id']}", headers=A).json()["status"] == "ACTIVE", r.text)
        # D-109: حذف کل یک لیست سنجش (فقط مدیر/دسترسی کل)؛ پرونده‌ها می‌مانند
        check("کارشناس لیست سنجش را حذف نمی‌کند", c.delete(f"/sanjesh/periods/{per['id']}", headers=K).status_code == 403)
        pv = c.get(f"/sanjesh/periods/{per['id']}/delete-preview", headers=A).json()
        r = c.delete(f"/sanjesh/periods/{per['id']}", headers=A)
        check("حذف لیست سنجش", r.status_code == 200 and r.json()["entries"] == pv["entries"] and all(x["id"] != per["id"] for x in c.get("/sanjesh/periods", headers=A).json()), r.text)
        check("پرونده بعد از حذف لیست سنجش سالم است", c.get(f"/cases/{case['id']}", headers=A).status_code == 200)
        check("دانشگاه و نظام در لیست پرونده‌ها", all("university" in it for it in c.get("/cases", headers=A).json()["items"]))
        # D-110: «راکد» — فریز موقت؛ دوره‌ی خدمت باز می‌ماند. D-120: کل پوشه به «<سال>/راکد ها»
        r = c.post("/withdrawals", headers=K, data={"kind": "سربازی", "reason": "مشمول خدمت سربازی شد", "case_id": case["id"], "space": "dormant"})
        check("درخواست راکد (کارشناس) در انتظار", r.status_code == 200 and r.json()["status"] == "PENDING" and r.json()["space"] == "dormant", r.text)
        check("دلیل راکد باید از فهرست باشد", c.post("/withdrawals", headers=A, data={"kind": "انصراف", "reason": "xxx", "entry_id": e1["id"], "space": "dormant"}).status_code in (409, 422))
        r = c.post(f"/withdrawals/{r.json()['id']}/decide", headers=A, json={"decision": "APPROVED"})
        cs = c.get(f"/cases/{case['id']}", headers=A).json()
        check("راکد شد؛ کل پوشه به «راکد ها»، دوره باز", cs["status"] == "DORMANT" and Path(cs["folder_path"]).parent.name == "راکد ها"
              and Path(cs["folder_path"]).is_dir() and not folder.exists()
              and c.get(f"/cases/{case['id']}/service-periods", headers=A).json()[0]["status"] == "خدمات", (cs["status"], cs["folder_path"]))
        check("راکد در لیست پرونده‌ها نیست", all(it["id"] != case["id"] for it in c.get("/cases", headers=A).json()["items"]))
        dl = c.get("/withdrawals", headers=A, params={"space": "dormant"}).json()
        check("در فضای راکد هست (نه در کنسلی‌ها)", any(x["case_id"] == case["id"] and x["status"] == "APPROVED" for x in dl)
              and all(x["space"] == "cancel" for x in c.get("/withdrawals", headers=A).json()))
        info = c.get(f"/withdrawals/{dl[0]['id']}/restore-info", headers=A).json()
        check("پیش‌فرض‌های فرم برگشت (کد موسسه + دوره‌ی قابل ادامه)", info.get("code") and any(p["reopen"] for p in info["periods"]), info)
        check("فرم برگشت فقط مدیر", c.get(f"/withdrawals/{dl[0]['id']}/restore-info", headers=K).status_code == 403)
        code_before = c.get(f"/cases/{case['id']}", headers=A).json()["institute_code"]
        r = c.post(f"/withdrawals/{dl[0]['id']}/restore", headers=A, json={"reason": "از سربازی برگشت", "target": "services", "period_mode": "reopen",
                                                                       "major": "حسابداری", "accepted_university": "صنایع", "university_student_id": "4051234"})
        back = c.get(f"/cases/{case['id']}", headers=A).json()
        check("برگشت از راکد به خدمات؛ پوشه سر جای قبلی", r.status_code == 200 and back["status"] == "ACTIVE"
              and Path(back["folder_path"]) == folder and folder.is_dir(), (r.text, back.get("folder_path")))
        spx = [x for x in c.get(f"/cases/{case['id']}/service-periods", headers=A).json() if x["status"] == "خدمات"][-1]
        check("مشخصات اصلاح‌شده در دوره‌ی خدمت + کد موسسه همان", spx["major"] == "حسابداری" and spx["accepted_university"] == "صنایع"
              and spx["university_student_id"] == "4051234" and c.get(f"/cases/{case['id']}", headers=A).json()["institute_code"] == code_before, spx)

        # D-110: دانشگاه‌های طرف قرارداد
        check("کارشناس دانشگاه اضافه نمی‌کند", c.post("/universities", headers=K, json={"name": "برج آوران"}).status_code == 403)
        u = c.post("/universities", headers=A, json={"name": "برج آوران", "education_system": "غیرانتفاعی"}).json()
        check("دانشگاه اضافه شد", u.get("name") == "برج آوران", u)
        check("تکراری نمی‌شود", c.post("/universities", headers=A, json={"name": "برج  آوران"}).status_code == 409)
        e3 = c.post(f"/sanjesh/periods/{per2['id']}/entries", headers=A, json={"full_name": "مینا قبولی", "national_id": "0044444444", "phone": "0914",
                                                                        "level": "02", "advisor_id": kid}).json()
        check("دانشگاه خارج از فهرست رد می‌شود", c.post(f"/sanjesh/entries/{e3['id']}/result", headers=A, params={"result": "مجاز", "accepted_university": "دانشگاه ناشناس"}).status_code == 422)
        r = c.post(f"/sanjesh/entries/{e3['id']}/result", headers=A, params={"result": "مجاز", "accepted_university": "برج آوران"})
        check("دانشگاه از فهرست پذیرفته می‌شود", r.status_code == 200 and r.json()["accepted_university"] == "برج آوران", r.text)
        check("فیلتر دانشگاه در پرونده‌ها", c.get("/cases", headers=A, params={"university": "برج آوران"}).status_code == 200)
        check("حذف دانشگاه فقط برای مدیر", c.delete(f"/universities/{u['id']}", headers=K).status_code == 403 and c.delete(f"/universities/{u['id']}", headers=A).status_code == 200)

        hist = [h["action"] for h in c.get(f"/cases/{case['id']}/history", headers=A).json()]
        check("تاریخچه‌ی پرونده", "CANCELLED" in hist and "RESTORED_FROM_CANCEL" in hist, hist)

    print()
    if FAILED:
        print("شکست:", FAILED)
        sys.exit(1)
    print("همه‌ی تست‌های کنسلی / انصرافی موفق بود ✔")


if __name__ == "__main__":
    main()

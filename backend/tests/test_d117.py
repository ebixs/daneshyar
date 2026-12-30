"""
D-117: نتیجه‌ی دو دوره‌ی سنجش، فیلتر ستونی پرونده‌ها، دسترسی جدا برای هر کاربر، ورود دستی کد موسسه.

    python -m tests.test_d117
"""
import json
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_117_"))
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
        A = {"Authorization": "Bearer " + c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()["token"]}
        me = c.get("/auth/me", headers=A).json()["id"]
        for u, role in (("k1", "کارشناس"), ("m1", "مالی"), ("g1", "مدیر")):
            c.post("/users", headers=A, json={"full_name": u, "username": u, "role": role, "password": "secret1"})
        users = {u["username"]: u for u in c.get("/users", headers=A).json()}
        tok = lambda u: {"Authorization": "Bearer " + c.post("/auth/login", json={"username": u, "password": "secret1"}).json()["token"]}
        K, M, G = tok("k1"), tok("m1"), tok("g1")

        # نتیجه‌ی دو دوره
        per = c.post("/sanjesh/periods", headers=A, json={"title": "سنجش مهر", "season": "مهر"}).json()
        e = c.post(f"/sanjesh/periods/{per['id']}/entries", headers=A, json={"full_name": "داوطلب", "national_id": "0012345680", "phone": "0912",
                                                                     "level": "02", "advisor_id": me, "university": "برج آوران"}).json()
        check("دانشگاه انتخابی بدون نتیجه ذخیره می‌شود", e.get("university") == "برج آوران" and not e.get("accepted_university"), e)
        r = c.post(f"/sanjesh/entries/{e['id']}/result", headers=A, params={"result": "مجاز"}).json()
        check("دوره‌ی اول مجاز ← قابل انتقال", r["result"] == "مجاز" and r["result2"] is None and r["passed"], r)
        r = c.post(f"/sanjesh/entries/{e['id']}/result", headers=A, params={"result2": "مردود"}).json()
        check("دوره‌ی دوم مردود ← رد", r["result"] == "مجاز" and r["result2"] == "مردود" and r["failed"] and not r["passed"], r)
        check("مردود به خدمات نمی‌رود", c.post(f"/sanjesh/entries/{e['id']}/to-services", headers=A, json={"entry_year": 1405, "entry_term": "مهر"}).status_code == 409)
        r = c.post(f"/sanjesh/entries/{e['id']}/result", headers=A, params={"result2": "قبول", "accepted_university": "صنایع"}).json()
        check("دوره‌ی دوم قبول + دانشگاه", r["result2"] == "قبول" and r["passed"] and r["accepted_university"] == "صنایع", r)
        check("نتیجه‌ی نامعتبر رد می‌شود", c.post(f"/sanjesh/entries/{e['id']}/result", headers=A, params={"result": "قبول", "result2": "مجاز"}).status_code == 422)
        r = c.post(f"/sanjesh/entries/{e['id']}/result", headers=A, params={"result": "-", "result2": "-"}).json()
        check("پاک کردن هر دو نتیجه", r["result"] is None and r["result2"] is None and r["accepted_university"] is None, r)

        # پرونده‌ها + فیلتر ستونی + کد دستی
        ids = []
        for i, (fn, adv) in enumerate([("علی", users["k1"]["id"]), ("رضا", me)]):
            p = c.post("/people", headers=A, json={"first_name": fn, "last_name": "تست", "national_id": f"00123457{i}9", "phone_mobile": "0912"}).json()
            ids.append(c.post("/cases", headers=A, json={"person_id": p["id"], "level": "03", "advisor_id": adv, "status": "ACTIVE"}).json()["id"])
        lst = c.get("/cases", headers=A, params={"cf": json.dumps({"advisor": "=k1"})}).json()
        check("فیلتر ستونی کارشناس", lst["total"] == 1 and lst["items"][0]["full_name"] == "علی تست" and "k1" in lst["col_options"]["advisor"], lst.get("col_options"))
        check("فیلتر ستونی متن نام", c.get("/cases", headers=A, params={"cf": json.dumps({"name": "رضا"})}).json()["total"] == 1)
        check("کارشناس کد دستی نمی‌زند", c.post(f"/cases/{ids[0]}/set-code", headers=K, json={"code": "14050103001"}).status_code == 403)
        r = c.post(f"/cases/{ids[0]}/set-code", headers=A, json={"code": "۱۴۰۵۰۱۰۳۰۰۷"})
        check("کد دستی ثبت شد", r.status_code == 200 and r.json()["institute_code"] == "14050103007", r.text)
        r = c.post(f"/cases/{ids[1]}/set-code", headers=A, json={"code": "14050103007"})
        check("کد تکراری ← می‌گوید مال کیست", r.status_code == 409 and "علی تست" in r.text, r.text)
        check("مقطع کد باید با پرونده یکی باشد", c.post(f"/cases/{ids[1]}/set-code", headers=A, json={"code": "14050102008"}).status_code == 409)
        check("کد بد", c.post(f"/cases/{ids[1]}/set-code", headers=A, json={"code": "1234567890123"}).status_code in (409, 422))
        check("مال کیست؟", c.get("/cases/code-owner", headers=K, params={"code": "14050103007"}).json().get("full_name") == "علی تست")
        auto = c.post(f"/cases/{ids[1]}/allocate-code", headers=A, json={"year": 1405, "entry": "01"}).json()
        check("صدور خودکار بعد از کد دستی، تکراری نمی‌دهد", auto.get("institute_code") and auto["institute_code"] != "14050103007", auto)

        # دسترسی هر کاربر
        check("کارشناس پیش‌فرض: وصول ندارد", c.get("/wosool/runs", headers=K).status_code == 403)
        r = c.put(f"/users/{users['k1']['id']}", headers=A, json={"permissions": {"wosool": True, "edit_own_cases": True, "audit": False}})
        check("دسترسی کل دسترسی کارشناس را تغییر داد", r.status_code == 200 and r.json()["permissions"] == {"wosool": True}, r.text)
        check("حالا کارشناس وصول دارد", c.get("/wosool/runs", headers=K).status_code == 200)
        check("مدیر کاربران را ویرایش نمی‌کند", c.put(f"/users/{users['k1']['id']}", headers=G, json={"permissions": {"audit": True}}).status_code == 403)
        c.put(f"/users/{users['g1']['id']}", headers=A, json={"permissions": {"audit": False, "approve_manager": False}})
        check("مدیر بدون گزارش فعالیت", c.get("/audit", headers=G).status_code == 403)
        check("مدیر بدون تأیید مدیر", c.post(f"/cases/{ids[1]}/approve-manager", headers=G, json={"decision": "APPROVED"}).status_code == 403)
        c.put(f"/users/{users['k1']['id']}", headers=A, json={"permissions": {"edit_all_cases": True}})
        check("کارشناس با «همه‌ی پرونده‌ها» پرونده‌ی دیگری را ویرایش می‌کند",
              c.post(f"/cases/{ids[1]}/service-periods", headers=K, json={"entry_year": 1405, "entry_term": "مهر", "level": "03"}).status_code == 200)
        me_k = c.get("/auth/me", headers=K).json()
        check("perms در /auth/me", me_k["perms"]["edit_all_cases"] is True and me_k["perms"]["audit"] is False, me_k.get("perms"))
        mine = {r["label"]: r["mine"] for g in c.get("/auth/permissions", headers=K).json()["groups"] for r in g["rows"]}
        check("دسترسی‌های من با تنظیمات خاص", mine["ویرایش اطلاعات فردی، دوره‌ی خدمت، ترم، کارشناس جذب و فارغ‌التحصیلی"] == "yes"
              and mine["وصول مطالبات: پردازش اکسل، خروجی و داشبورد"] == "no", mine)
        defs = c.get("/users/permission-defs", headers=A).json()
        check("فهرست دسترسی‌ها برای تنظیمات", any(d["key"] == "wosool" and d["defaults"]["مالی"] for d in defs))
    print()
    if FAILED:
        print("شکست:", FAILED)
        sys.exit(1)
    print("همه موفق ✔")


if __name__ == "__main__":
    main()

"""
تست ورود و دسترسی‌ها (D-84).

اجرا (از پوشه‌ی backend):
    python -m tests.test_auth
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_auth_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else extra)
    if not cond:
        FAILED.append(name)


def H(token):
    return {"Authorization": "Bearer " + token}


def main():
    with TestClient(app) as c:
        check("بدون کاربر: نیاز به راه‌اندازی", c.get("/auth/status").json()["needs_setup"] is True)
        admin = c.post("/auth/setup", json={"full_name": "ابراهیم سلیمی", "username": "admin", "password": "secret1"}).json()
        A = H(admin["token"])
        check("راه‌اندازی دوم ممنوع", c.post("/auth/setup", json={"full_name": "xx", "username": "xx", "password": "secret1"}).status_code == 409)
        check("بدون توکن ۴۰۱", c.get("/dashboard/summary").status_code == 401)
        check("توکن جعلی ۴۰۱", c.get("/cases", headers=H(admin["token"][:-2] + "xx")).status_code == 401)

        mk = lambda n, u, r: c.post("/users", headers=A, json={"full_name": n, "username": u, "role": r, "password": "secret1"}).json()
        zahra, reza, fin, boss = mk("زهرا", "zahra", "کارشناس"), mk("رضا", "reza", "کارشناس"), mk("حسابدار", "fin", "مالی"), mk("مدیر", "boss", "مدیر")
        login = lambda u, p="secret1": c.post("/auth/login", json={"username": u, "password": p})
        Z, R, F, B = (H(login(u).json()["token"]) for u in ("zahra", "reza", "fin", "boss"))
        check("me", c.get("/auth/me", headers=Z).json()["username"] == "zahra")
        check("کارشناس کاربر نمی‌سازد", c.post("/users", headers=Z, json={"full_name": "x", "username": "y", "role": "کارشناس", "password": "secret1"}).status_code == 403)
        check("مدیر هم کاربر نمی‌سازد (فقط دسترسی کل)", c.post("/users", headers=B, json={"full_name": "x", "username": "y", "role": "کارشناس", "password": "secret1"}).status_code == 403)

        p = c.post("/people", headers=Z, json={"first_name": "علی", "last_name": "تست", "national_id": "0012345679", "gender": "مرد"}).json()
        case = c.post("/cases", headers=Z, json={"person_id": p["id"], "level": "03", "advisor_id": zahra["id"]}).json()
        cid = case["id"]
        # D-127: کارشناس جذب به‌طور پیش‌فرض فقط دانشجوهای خودش را می‌بیند
        check("رضا پرونده‌ی زهرا را نمی‌بیند (D-127)", c.get(f"/cases/{cid}", headers=R).status_code == 403
              and all(it["id"] != cid for it in c.get("/cases", headers=R).json()["items"]))
        check("رضا پرونده‌ی زهرا را تغییر نمی‌دهد", c.patch(f"/cases/{cid}", headers=R, json={"education_system": "غیرانتفاعی"}).status_code == 403)
        check("رضا اطلاعات فرد را تغییر نمی‌دهد", c.patch(f"/people/{p['id']}", headers=R, json={"father_name": "x"}).status_code == 403)
        check("زهرا پرونده‌ی خودش را تغییر می‌دهد", c.patch(f"/cases/{cid}", headers=Z, json={"staff_officer_id": reza["id"]}).status_code == 200)
        check("رضا حالا کارشناس ستادی است و تغییر می‌دهد", c.patch(f"/cases/{cid}", headers=R, json={"education_system": "غیرانتفاعی"}).status_code == 200)
        # D-128: صدور کد برای پرونده‌ی موجود فقط مدیر/دسترسی کل
        check("کارشناس ستادی کد صادر نمی‌کند (D-128)", c.post(f"/cases/{cid}/allocate-code", headers=R, json={"year": 1405, "entry": "01"}).status_code == 403)
        check("مدیر کد صادر می‌کند", c.post(f"/cases/{cid}/allocate-code", headers=B, json={"year": 1405, "entry": "01"}).status_code == 200)
        check("مدیر هر پرونده‌ای را تغییر می‌دهد", c.post(f"/cases/{cid}/service-periods", headers=B, json={"entry_year": 1405, "entry_term": "مهر", "level": "03", "education_system": "علمی‌کاربردی",
                                                                                   "major": "حسابداری", "accepted_university": "صنایع"}).status_code == 200)
        sp = c.get(f"/cases/{cid}/service-periods", headers=B).json()[0]
        check("ترم: کارشناس دیگر نه", c.put(f"/service-periods/{sp['id']}/terms/ترم1", headers=H(login("fin").json()["token"]), json={"status": "انجام‌شد"}).status_code == 403)

        contract = {"contract_type": "دانشگاهی", "contract_date": "1405/07/01", "total_amount": 120_000_000, "discount": 0,
                    "prepay_amount": 0, "normal_installment": 10_000_000, "installment_day": 10}
        check("مالی قرارداد ثبت می‌کند", c.post(f"/cases/{cid}/contracts", headers=F, json=contract).status_code == 200)
        check("مالی تأیید مالی می‌زند", c.post(f"/cases/{cid}/approve-finance", headers=F, params={"decision": "APPROVED"}).status_code == 200)
        check("مالی تأیید مدیر نمی‌زند", c.post(f"/cases/{cid}/approve-manager", headers=F, params={"decision": "APPROVED"}).status_code == 403)
        check("کارشناس تأیید مالی نمی‌زند", c.post(f"/cases/{cid}/approve-finance", headers=Z, params={"decision": "APPROVED"}).status_code == 403)
        check("مدیر تأیید مدیر می‌زند", c.post(f"/cases/{cid}/approve-manager", headers=B, params={"decision": "APPROVED"}).status_code == 200)

        check("کارشناس نمایندگی نمی‌سازد", c.post("/agencies", headers=Z, json={"code": "05", "name": "تهران"}).status_code == 403)
        check("مدیر نمایندگی می‌سازد", c.post("/agencies", headers=B, json={"code": "05", "name": "تهران"}).status_code == 200)

        log = c.get("/audit", headers=B)
        check("گزارش فعالیت با نام کاربر", log.status_code == 200 and any(r["user_name"] == "حسابدار" and r["action"] == "FINANCE_APPROVAL" for r in log.json()["items"]), log.text[:300])
        check("کارشناس گزارش فعالیت کل را نمی‌بیند", c.get("/audit", headers=Z).status_code == 403)

        check("رمز اشتباه ۴۰۱", login("reza", "wrong12").status_code == 401)
        for _ in range(5):
            login("reza", "wrong12")
        check("قفل بعد از ۵ تلاش اشتباه", login("reza").status_code == 429)

        r = c.post("/auth/change-password", headers=Z, json={"old_password": "secret1", "new_password": "newpass1"})
        check("تغییر رمز", r.status_code == 200 and login("zahra", "newpass1").status_code == 200)
        check("بازنشانی رمز توسط دسترسی کل", c.post(f"/users/{zahra['id']}/set-password", headers=A, json={"new_password": "temp123"}).status_code == 200 and login("zahra", "temp123").status_code == 200)
        check("غیرفعال‌کردن آخرین دسترسی کل ممنوع", c.put(f"/users/{admin['user']['id']}", headers=A, json={"active": False}).status_code == 409)
        c.put(f"/users/{reza['id']}", headers=A, json={"active": False})
        check("کاربر غیرفعال وارد نمی‌شود", c.post("/auth/login", json={"username": "boss", "password": "secret1"}).status_code == 200 and c.get("/cases", headers=R).status_code == 401)
        # D-93: حذف کاربر — ستادی پاک می‌شود، کارشناس جذب و تاریخچه می‌ماند
        check("خودتان را حذف نمی‌کنید", c.delete(f"/users/{admin['user']['id']}", headers=A).status_code == 409)
        check("مدیر کاربر حذف نمی‌کند", c.delete(f"/users/{zahra['id']}", headers=B).status_code == 403)
        u = c.get(f"/users/{reza['id']}/usage", headers=A).json()
        check("پیش از حذف: سوابق کاربر", u["staff_cases"] == 1 and u["activities"] >= 1, u)
        r = c.delete(f"/users/{reza['id']}", headers=A).json()
        check("حذف کارشناس ستادی", r["kept_history"] and r["staff_cases_cleared"] == 1, r)
        check("پرونده بدون کارشناس ستادی شد", c.get(f"/cases/{cid}", headers=A).json()["staff_officer_id"] is None)
        check("حذف‌شده در فهرست کاربران نیست", all(x["id"] != reza["id"] for x in c.get("/users", headers=A).json()))
        check("نام کاربری آزاد شد", c.post("/users", headers=A, json={"full_name": "رضا ۲", "username": "reza", "role": "کارشناس", "password": "secret1"}).status_code == 200)
        check("کاربر حذف‌شده را نمی‌شود ستادی کرد", c.patch(f"/cases/{cid}", headers=A, json={"staff_officer_id": reza["id"]}).status_code == 404)
        c.delete(f"/users/{zahra['id']}", headers=A)
        it = next(x for x in c.get("/cases", headers=A).json()["items"] if x["id"] == cid)
        check("کارشناس جذب حذف‌شده روی پرونده می‌ماند", it["advisor_name"] == "زهرا", it)
        check("حذف‌شده وارد نمی‌شود", login("zahra", "temp123").status_code == 401)
        log = c.get("/audit", headers=B).json()["items"]
        check("فعالیت‌های کاربر حذف‌شده با نامش می‌ماند", any(r["user_name"] == "رضا" for r in log), [r["user_name"] for r in log][:20])
        # D-97: نام کاربری تکراری می‌گوید مال کیست؛ ویرایش با رمز تازه
        r = c.post("/users", headers=A, json={"full_name": "x", "username": " BOSS ", "role": "کارشناس", "password": "secret1"})
        check("تکراری: نام صاحب نام کاربری گفته می‌شود", r.status_code == 409 and "مدیر" in r.json()["detail"], r.text)
        check("ویرایش کاربر با رمز تازه", c.put(f"/users/{boss['id']}", headers=A, json={"full_name": "مدیر موسسه", "password": "boss123"}).status_code == 200
              and login("boss", "boss123").status_code == 200)
        tmp = mk("موقت", "tmpu", "کارشناس")
        r = c.delete(f"/users/{tmp['id']}", headers=A).json()
        check("کاربر بی‌سابقه کامل پاک می‌شود", not r["kept_history"] and c.get(f"/users/{tmp['id']}", headers=A).status_code == 404, r)

    print()
    if FAILED:
        print("شکست:", FAILED)
        sys.exit(1)
    print("همه‌ی تست‌های ورود و دسترسی موفق بود ✔")


if __name__ == "__main__":
    main()

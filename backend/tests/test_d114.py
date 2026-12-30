"""
D-114: ویرایش دوره‌ی خدمت، نتیجه‌ی «غیرمجاز» (دو بار اعلام نتیجه)، ویرایش/حذف نمایندگی.

    python -m tests.test_d114
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_114_"))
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
        me = c.get("/auth/me", headers=A).json()["id"]
        c.post("/users", headers=A, json={"full_name": "کارشناس دو", "username": "k2", "role": "کارشناس", "password": "secret1"})
        K = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "k2", "password": "secret1"}).json()["token"]}

        # دوره‌ی خدمت
        p = c.post("/people", headers=A, json={"first_name": "هستی", "last_name": "آزمایشی", "national_id": "0012345679", "phone_mobile": "0912"}).json()
        case = c.post("/cases", headers=A, json={"person_id": p["id"], "level": "03", "advisor_id": me, "status": "ACTIVE"}).json()
        sp = c.post(f"/cases/{case['id']}/service-periods", headers=A, json={"entry_year": 1404, "entry_term": "بهمن", "level": "03",
                                                                          "major": "مدیریت کسب و کار", "accepted_university": "واحد 46"}).json()
        r = c.patch(f"/cases/{case['id']}/service-periods/{sp['id']}", headers=A, json={"education_system": "علمی‌کاربردی", "university_student_id": "404238054190244", "major": "مدیریت بازرگانی"})
        check("ویرایش دوره‌ی خدمت فعلی", r.status_code == 200 and r.json()["education_system"] == "علمی‌کاربردی" and r.json()["major"] == "مدیریت بازرگانی", r.text)
        check("کارشناس دیگر دوره را ویرایش نمی‌کند", c.patch(f"/cases/{case['id']}/service-periods/{sp['id']}", headers=K, json={"major": "x"}).status_code == 403)
        c.post("/users", headers=A, json={"full_name": "مدیر تست", "username": "mgr114", "role": "مدیر", "password": "secret1"})
        M = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "mgr114", "password": "secret1"}).json()["token"]}
        check("رشته‌ی دوره‌ی فعال خالی نمی‌شود (مدیر؛ D-161: دسترسی کل آزاد است)",
              c.patch(f"/cases/{case['id']}/service-periods/{sp['id']}", headers=M, json={"major": ""}).status_code == 422)
        # D-135: مدیر مقطع اشتباه را اصلاح می‌کند؛ پرونده‌ی کددار (کد عوض نمی‌شود) رد می‌شود، بی‌کد مقطع پرونده هم درست می‌شود
        kase = c.get(f"/cases/{case['id']}", headers=A).json()
        r = c.patch(f"/cases/{case['id']}/service-periods/{sp['id']}", headers=A, json={"level": "04"})
        if kase.get("institute_code") or kase.get("agency_code"):
            check("مقطع خارج از کدِ پرونده رد می‌شود", r.status_code == 409, r.text)
        else:
            check("اصلاح مقطع پرونده‌ی بی‌کد", r.status_code == 200 and c.get(f"/cases/{case['id']}", headers=A).json()["level"] == "04", r.text)
            c.patch(f"/cases/{case['id']}/service-periods/{sp['id']}", headers=A, json={"level": "03"})
        hist = [h["action"] for h in c.get(f"/cases/{case['id']}/history", headers=A).json()]
        check("ویرایش دوره در تاریخچه", "SERVICE_PERIOD_UPDATED" in hist, hist)

        # نتیجه‌ی سنجش در دو مرحله
        per = c.post("/sanjesh/periods", headers=A, json={"title": "سنجش مهر", "season": "مهر"}).json()
        e = c.post(f"/sanjesh/periods/{per['id']}/entries", headers=A, json={"full_name": "داوطلب", "national_id": "0012345680", "phone": "0912", "level": "02", "advisor_id": me}).json()
        r = c.post(f"/sanjesh/entries/{e['id']}/result", headers=A, params={"result": "غیرمجاز"})
        check("نتیجه‌ی «غیرمجاز» ثبت می‌شود", r.status_code == 200 and r.json()["result"] == "غیرمجاز", r.text)
        check("غیرمجاز به خدمات نمی‌رود", c.post(f"/sanjesh/entries/{e['id']}/to-services", headers=A, json={"entry_year": 1405, "entry_term": "مهر"}).status_code == 409)

        # نمایندگی
        ag = c.post("/agencies", headers=A, json={"code": "05", "name": "تهرن"}).json()
        r = c.patch(f"/agencies/{ag['id']}", headers=A, json={"name": "تهران", "code": "06"})
        check("ویرایش نام و کد نمایندگیِ بدون پرونده", r.status_code == 200 and r.json()["code"] == "06" and r.json()["name"] == "تهران", r.text)
        check("کارشناس نمایندگی را ویرایش نمی‌کند", c.patch(f"/agencies/{ag['id']}", headers=K, json={"name": "x y"}).status_code == 403)
        p2 = c.post("/people", headers=A, json={"first_name": "نماینده", "last_name": "ای", "national_id": "0012345681", "phone_mobile": "0912"}).json()
        c.post("/cases", headers=A, json={"person_id": p2["id"], "level": "02", "advisor_id": me, "agency_id": ag["id"], "status": "ACTIVE"})
        lst = {a["id"]: a for a in c.get("/agencies", headers=A).json()}
        check("تعداد پرونده‌ی نمایندگی", lst[ag["id"]]["cases_count"] == 1, lst)
        check("کد نمایندگیِ دارای پرونده عوض نمی‌شود", c.patch(f"/agencies/{ag['id']}", headers=A, json={"code": "07"}).status_code == 409)
        check("نام نمایندگیِ دارای پرونده عوض می‌شود", c.patch(f"/agencies/{ag['id']}", headers=A, json={"name": "تهران مرکز"}).status_code == 200)
        check("نمایندگیِ دارای پرونده حذف نمی‌شود", c.delete(f"/agencies/{ag['id']}", headers=A).status_code == 409)
        ag2 = c.post("/agencies", headers=A, json={"code": "09", "name": "اشتباهی"}).json()
        check("نمایندگیِ بدون پرونده حذف می‌شود", c.delete(f"/agencies/{ag2['id']}", headers=A).status_code == 200
              and all(a["id"] != ag2["id"] for a in c.get("/agencies", headers=A).json()))
    print()
    if FAILED:
        print("شکست:", FAILED)
        sys.exit(1)
    print("همه موفق ✔")


if __name__ == "__main__":
    main()

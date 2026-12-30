"""
D-139: دیپلم (۰۱) و مهارت (۰۷):
- ردیف ثابت «مدارس» در تنظیمات ← دانشگاه‌ها با تا سه کارشناس ستادی برای همه‌ی پرونده‌های دیپلم و مهارت
- مدارک پدر و مادر (شناسنامه و کارت ملی) در چک‌لیست دیپلم و مهارت
- دوره‌ی خدمت: «مسئول دروس عمومی» (فقط ۰۱) و «مسئول مهارت» (۰۱ و ۰۷)
داده‌ها ساختگی است.

    python -m tests.test_d139
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_139_"))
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
PARENT_DOCS = {"شناسنامه پدر", "کارت ملی پدر", "شناسنامه مادر", "کارت ملی مادر"}


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:400])
    if not cond:
        FAILED.append(name)


def main():
    with TestClient(app) as c:
        A = {"Authorization": "Bearer " + c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()["token"]}
        mk = lambda name, role: c.post("/users", headers=A, json={"full_name": name, "username": name, "role": role, "password": "secret1"}).json()  # noqa: E731
        jazb, s1, s2, other = (mk(n, "کارشناس") for n in ("jazb", "madrese1", "madrese2", "other"))
        tok = lambda u: {"Authorization": "Bearer " + c.post("/auth/login", json={"username": u, "password": "secret1"}).json()["token"]}  # noqa: E731
        S1, S2, OTHER = tok("madrese1"), tok("madrese2"), tok("other")
        nids = iter(["0012345911", "0012345920", "0012345938", "0012345946", "0012345954"])

        def new_case(name, level):
            p = c.post("/people", headers=A, json={"first_name": name, "last_name": "تست", "national_id": next(nids), "phone_mobile": "0912"}).json()
            r = c.post("/cases", headers=A, json={"person_id": p["id"], "level": level, "advisor_id": jazb["id"], "status": "ACTIVE"})
            return p["id"], r.json()["id"]

        unis = c.get("/universities", headers=A).json()
        sch = next((u for u in unis if u["is_schools"]), None)
        check("ردیف «مدارس» خودکار ساخته شد و بالای فهرست است", sch is not None and unis[0]["is_schools"] and sch["name"] == "مدارس", unis)
        check("«مدارس» در انتخاب دانشگاه (in-use) نمی‌آید", "مدارس" not in c.get("/universities/in-use", headers=A).json())

        # فهرست دانشگاه هنوز خالی است ← هر نامی پذیرفته می‌شود («مدارس» فهرست را پر حساب نمی‌کند)
        _, cb = new_case("کاردان", "02")
        r = c.post(f"/cases/{cb}/service-periods", headers=A, json={"entry_year": 1405, "entry_term": "مهر", "level": "02", "major": "برق",
                                                                     "accepted_university": "هر دانشگاهی", "general_courses_responsible": "x",
                                                                     "skill_responsible": "y"})
        check("بدون دانشگاه تعریف‌شده، نام آزاد پذیرفته می‌شود", r.status_code == 200, r.text)
        check("کاردانی مسئول دروس عمومی/مهارت ندارد", r.json().get("general_courses_responsible") is None and r.json().get("skill_responsible") is None, r.text)
        c.post("/universities", headers=A, json={"name": "صنایع", "education_system": "علمی‌کاربردی"})
        r = c.post(f"/cases/{cb}/service-periods", headers=A, json={"entry_year": 1406, "entry_term": "مهر", "level": "02", "major": "برق", "accepted_university": "مدارس"})
        check("«مدارس» به‌جای دانشگاه پذیرفته نمی‌شود", r.status_code == 422, r.text)

        # کارشناس ستادیِ مدارس
        put = lambda **kw: c.put(f"/universities/{sch['id']}", headers=A, json={"name": "مدارس", "education_system": "", **kw})  # noqa: E731
        p1, d1 = new_case("دیپلمی", "01")
        p7, d7 = new_case("مهارتی", "07")
        r = put(name="اسم دیگر", staff_officer_id=s1["id"], staff_officer2_id=s2["id"])
        j = r.json()
        check("دو کارشناس ستادی برای «مدارس»", r.status_code == 200 and (j["staff_officer_id"], j["staff_officer2_id"]) == (s1["id"], s2["id"]), r.text)
        check("نام «مدارس» عوض نمی‌شود", j["name"] == "مدارس", j)
        check("«مدارس» حذف نمی‌شود", c.delete(f"/universities/{sch['id']}", headers=A).status_code == 409)
        check("«مدارس» تعداد پرونده‌های دیپلم و مهارت را نشان می‌دهد",
              next(u for u in c.get("/universities", headers=A).json() if u["is_schools"])["used"] == 2)
        k1 = c.get(f"/cases/{d1}", headers=A).json()
        check("پرونده‌ی دیپلم به کارشناس ستادی اول مدارس سپرده شد", k1["staff_officer_id"] == s1["id"], k1)
        check("پرونده‌ی مهارت هم", c.get(f"/cases/{d7}", headers=A).json()["staff_officer_id"] == s1["id"])
        check("پرونده هر دو کارشناس ستادیِ مدارس را نشان می‌دهد", k1["university_staff_ids"] == [s1["id"], s2["id"]], k1)
        check("پرونده‌ی کاردانی به مدارس سپرده نمی‌شود", c.get(f"/cases/{cb}", headers=A).json()["staff_officer_id"] is None)
        ids = lambda H: {it["id"] for it in c.get("/cases", headers=H, params={"page_size": 100}).json()["items"]}  # noqa: E731
        check("کارشناس ستادی دوم مدارس دیپلم و مهارت را می‌بیند", ids(S2) == {d1, d7}, ids(S2))
        check("کارشناس ستادی دوم اطلاعات فردی دیپلمی را ویرایش می‌کند", c.patch(f"/people/{p1}", headers=S2, json={"father_name": "پدر"}).status_code == 200)
        check("کارشناس دیگر دیپلمی را نمی‌بیند", ids(OTHER) == set() and c.get(f"/cases/{d1}", headers=OTHER).status_code == 403)

        # مدارک پدر و مادر
        docs = lambda cid: {d["doc_type"] for d in c.get(f"/cases/{cid}/documents", headers=A).json()}  # noqa: E731
        check("دیپلم مدارک پدر و مادر دارد", PARENT_DOCS <= docs(d1), docs(d1))
        check("مهارت مدارک پدر و مادر دارد", PARENT_DOCS <= docs(d7), docs(d7))
        check("کاردانی مدارک پدر و مادر ندارد", not (PARENT_DOCS & docs(cb)), docs(cb))
        doc = next(d for d in c.get(f"/cases/{d1}/documents", headers=A).json() if d["doc_type"] == "کارت ملی پدر")
        r = c.post(f"/cases/{d1}/documents/{doc['id']}/upload", headers=S1, files={"file": ("k.jpg", b"\xff\xd8k", "image/jpeg")})
        check("کارت ملی پدر بارگذاری می‌شود", r.status_code == 200, r.text)

        # مسئول دروس عمومی / مهارت
        sp = lambda cid, lvl, **kw: c.post(f"/cases/{cid}/service-periods", headers=A, json={"entry_year": 1405, "entry_term": "مهر", "level": lvl, **kw})  # noqa: E731
        r = sp(d1, "01", general_courses_responsible="  مدیر ", skill_responsible="خانم رضایی", university_student_id="123456780")
        j = r.json()
        check("دیپلم: هر دو مسئول ذخیره شد", r.status_code == 200 and (j["general_courses_responsible"], j["skill_responsible"]) == ("مدیر", "خانم رضایی"), r.text)
        r = sp(d7, "07", general_courses_responsible="نباید بماند", skill_responsible="آقای مهارتی")
        j = r.json()
        check("مهارت: فقط مسئول مهارت", r.status_code == 200 and j["general_courses_responsible"] is None and j["skill_responsible"] == "آقای مهارتی", r.text)
        r = c.patch(f"/cases/{d1}/service-periods/{c.get(f'/cases/{d1}/service-periods', headers=A).json()[0]['id']}", headers=A,
                    json={"general_courses_responsible": "خانم نو", "skill_responsible": ""})
        j = r.json()
        check("ویرایش: عوض و پاک می‌شود", r.status_code == 200 and (j["general_courses_responsible"], j["skill_responsible"]) == ("خانم نو", None), r.text)
        sp7 = c.get(f"/cases/{d7}/service-periods", headers=A).json()[0]
        r = c.patch(f"/cases/{d7}/service-periods/{sp7['id']}", headers=A, json={"general_courses_responsible": "باز هم نه"})
        check("ویرایش مهارت: مسئول دروس عمومی پذیرفته نمی‌شود", r.status_code == 200 and r.json()["general_courses_responsible"] is None, r.text)
        check("کارشناس (نه مدیر) دوره را ویرایش نمی‌کند", c.patch(f"/cases/{d7}/service-periods/{sp7['id']}", headers=S1,
                                                                  json={"skill_responsible": "x"}).status_code == 403)

        # D-140: کارشناس ستادیِ مدارس فقط مسئول‌ها را تعیین می‌کند
        sp1 = c.get(f"/cases/{d1}/service-periods", headers=A).json()[0]
        url = f"/cases/{d1}/service-periods/{sp1['id']}/responsibles"
        r = c.put(url, headers=S2, json={"general_courses_responsible": "آقای عمومی", "skill_responsible": "خانم مهارت"})
        check("ستادی دوم مدارس مسئول‌ها را تعیین می‌کند", r.status_code == 200 and (r.json()["general_courses_responsible"], r.json()["skill_responsible"])
              == ("آقای عمومی", "خانم مهارت"), r.text)
        check("بقیه‌ی دوره‌ی خدمت دست نخورد", r.json()["university_student_id"] == "123456780" and r.json()["level"] == "01", r.text)
        r = c.put(f"/cases/{d7}/service-periods/{sp7['id']}/responsibles", headers=S1, json={"general_courses_responsible": "نه", "skill_responsible": "بله"})
        check("مهارت: فقط مسئول مهارت", r.status_code == 200 and r.json()["general_courses_responsible"] is None and r.json()["skill_responsible"] == "بله", r.text)
        check("کارشناس دیگر نمی‌تواند", c.put(url, headers=OTHER, json={"skill_responsible": "x"}).status_code == 403)
        check("کارشناس جذب (غیر ستادی) نمی‌تواند", c.put(url, headers=tok("jazb"), json={"skill_responsible": "x"}).status_code == 403)
        check("مدیر می‌تواند", c.put(url, headers=A, json={"general_courses_responsible": "مدیر", "skill_responsible": None}).status_code == 200)
        spb = c.get(f"/cases/{cb}/service-periods", headers=A).json()[0]
        check("برای کاردانی پذیرفته نمی‌شود", c.put(f"/cases/{cb}/service-periods/{spb['id']}/responsibles", headers=A,
                                                     json={"skill_responsible": "x"}).status_code == 409)

        # D-141: دیپلم و مهارت «مدرسه» دارند؛ نام مدرسه آزاد است (فهرست دانشگاه‌ها بررسی نمی‌شود)
        r = c.patch(f"/cases/{d1}/service-periods/{sp1['id']}", headers=A, json={"accepted_university": "  دبیرستان  شهید بهشتی ", "major": "فنی حرفه ای"})
        check("نام مدرسه آزاد ذخیره می‌شود", r.status_code == 200 and r.json()["accepted_university"] == "دبیرستان شهید بهشتی", r.text)
        r = sp(d7, "07", accepted_university="هنرستان فنی", skill_responsible="x", close_previous_reason="تغییر دانشگاه")
        check("مهارت: مدرسه هنگام باز کردن دوره", r.status_code == 200 and r.json()["accepted_university"] == "هنرستان فنی", r.text)
        check("مدرسه پیشنهاد دانشگاه نمی‌شود", not any(x["name"] in ("دبیرستان شهید بهشتی", "هنرستان فنی")
                                                    for x in c.get("/universities/suggestions", headers=A).json()))
        check("مدرسه کارشناس ستادی را از «مدارس» عوض نمی‌کند", c.get(f"/cases/{d1}", headers=A).json()["university_staff_ids"] == [s1["id"], s2["id"]])
        r = c.post(f"/cases/{cb}/service-periods", headers=A, json={"entry_year": 1407, "entry_term": "مهر", "level": "02", "major": "برق", "accepted_university": "دبیرستان شهید بهشتی",
                                                                     "close_previous_reason": "تغییر دانشگاه"})
        check("برای کاردانی، نام خارج از فهرست دانشگاه‌ها هنوز رد می‌شود", r.status_code == 422, r.text)

    print("\nFAILED:" if FAILED else "\nهمه‌ی تست‌ها گذشت.", FAILED or "")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

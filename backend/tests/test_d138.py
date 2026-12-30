"""
D-138: هر دانشگاه تا سه کارشناس ستادی (اول، دوم، سوم؛ دومی و سومی اختیاری).
دومی و سومی همان دسترسیِ کارشناس ستادی را به دانشجوهای آن دانشگاه دارند؛ پرونده پیش‌فرض به اولی سپرده می‌شود.
داده‌ها ساختگی است.

    python -m tests.test_d138
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_138_"))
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
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:400])
    if not cond:
        FAILED.append(name)


def main():
    with TestClient(app) as c:
        A = {"Authorization": "Bearer " + c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()["token"]}
        mk = lambda name, role: c.post("/users", headers=A, json={"full_name": name, "username": name, "role": role, "password": "secret1"}).json()  # noqa: E731
        jazb, s1, s2, s3, other = (mk(n, "کارشناس") for n in ("jazb", "setadi1", "setadi2", "setadi3", "other"))
        fin = mk("mali", "مالی")
        tok = lambda u: {"Authorization": "Bearer " + c.post("/auth/login", json={"username": u, "password": "secret1"}).json()["token"]}  # noqa: E731
        S1, S2, S3, OTHER = tok("setadi1"), tok("setadi2"), tok("setadi3"), tok("other")
        uni = c.post("/universities", headers=A, json={"name": "صنایع", "education_system": "علمی‌کاربردی"}).json()
        c.post("/universities", headers=A, json={"name": "برج آوران", "education_system": "غیرانتفاعی"})
        body = {"name": "صنایع", "education_system": "علمی‌کاربردی"}
        put = lambda **kw: c.put(f"/universities/{uni['id']}", headers=A, json={**body, **kw})  # noqa: E731

        def new_case(name, nid, uni_name):
            p = c.post("/people", headers=A, json={"first_name": name, "last_name": "تست", "national_id": nid, "phone_mobile": "0912"}).json()
            cid = c.post("/cases", headers=A, json={"person_id": p["id"], "level": "02", "advisor_id": jazb["id"], "status": "ACTIVE"}).json()["id"]
            c.post(f"/cases/{cid}/service-periods", headers=A, json={"entry_year": 1405, "entry_term": "مهر", "level": "02",
                                                                      "major": "برق", "accepted_university": uni_name})
            return p["id"], cid

        p1, c1 = new_case("اول", "0012345911", "صنایع")
        p2, c2 = new_case("دوم", "0012345920", "برج آوران")

        r = put(staff_officer_id=s1["id"], staff_officer2_id=s2["id"], staff_officer3_id=s3["id"])
        j = r.json()
        check("سه کارشناس ستادی ذخیره شد", r.status_code == 200 and (j["staff_officer_name"], j["staff_officer2_name"], j["staff_officer3_name"])
              == ("setadi1", "setadi2", "setadi3"), r.text)
        row = next(u for u in c.get("/universities", headers=A).json() if u["id"] == uni["id"])
        check("فهرست دانشگاه‌ها هر سه را برمی‌گرداند", (row["staff_officer_id"], row["staff_officer2_id"], row["staff_officer3_id"])
              == (s1["id"], s2["id"], s3["id"]), row)
        case = c.get(f"/cases/{c1}", headers=A).json()
        check("پرونده پیش‌فرض به کارشناس ستادی اول سپرده می‌شود", case["staff_officer_id"] == s1["id"], case)
        check("پرونده هر سه کارشناس ستادیِ دانشگاه را نشان می‌دهد", case["university_staff_ids"] == [s1["id"], s2["id"], s3["id"]], case)
        check("پرونده‌ی دانشگاه دیگر کارشناس ستادی ندارد", c.get(f"/cases/{c2}", headers=A).json()["university_staff_ids"] == [])

        ids = lambda H: {it["id"] for it in c.get("/cases", headers=H, params={"page_size": 100}).json()["items"]}  # noqa: E731
        check("دومی و سومی دانشجوهای دانشگاه را می‌بینند", ids(S1) == ids(S2) == ids(S3) == {c1}, (ids(S1), ids(S2), ids(S3)))
        check("کارشناس دیگر نمی‌بیند", ids(OTHER) == set() and c.get(f"/cases/{c1}", headers=OTHER).status_code == 403)
        check("دومی پرونده را می‌بیند و اطلاعات فردی را ویرایش می‌کند", c.get(f"/cases/{c1}", headers=S2).status_code == 200
              and c.patch(f"/people/{p1}", headers=S2, json={"father_name": "پدر"}).status_code == 200)
        check("سومی هم ویرایش می‌کند", c.patch(f"/people/{p1}", headers=S3, json={"father_name": "پدر۲"}).status_code == 200)
        check("دومی به دانشگاه دیگر دسترسی ندارد", c.get(f"/cases/{c2}", headers=S2).status_code == 403
              and c.patch(f"/people/{p2}", headers=S2, json={"father_name": "x"}).status_code == 403)

        # پرونده‌ای که دستی به دومی سپرده شده، با ذخیره‌ی دوباره‌ی دانشگاه به اولی برنمی‌گردد
        check("سپردن دستی به دومی", c.patch(f"/cases/{c1}", headers=A, json={"staff_officer_id": s2["id"]}).status_code == 200)
        put(staff_officer_id=s1["id"], staff_officer2_id=s2["id"], staff_officer3_id=s3["id"])
        check("سپردن دستی به دومی می‌ماند", c.get(f"/cases/{c1}", headers=A).json()["staff_officer_id"] == s2["id"])

        # اعتبارسنجی
        r = put(staff_officer_id=s1["id"], staff_officer2_id=s1["id"])
        check("کارشناس تکراری رد می‌شود", r.status_code == 422, r.text)
        check("غیرکارشناس رد می‌شود", put(staff_officer_id=s1["id"], staff_officer3_id=fin["id"]).status_code == 422)
        j = put(staff_officer3_id=s3["id"]).json()
        check("جای خالی وسط نمی‌ماند (سومی به جای اول می‌آید)", (j["staff_officer_id"], j["staff_officer2_id"], j["staff_officer3_id"])
              == (s3["id"], None, None), j)
        check("کسی که برداشته شد دیگر نمی‌بیند", ids(S1) == set() and ids(S3) == {c1}, (ids(S1), ids(S3)))
        check("پرونده به کارشناس ستادیِ مانده سپرده شد", c.get(f"/cases/{c1}", headers=A).json()["staff_officer_id"] == s3["id"])
        j = put().json()
        check("هر سه می‌تواند خالی باشد", (j["staff_officer_id"], j["staff_officer2_id"], j["staff_officer3_id"]) == (None, None, None), j)

        # حذف کاربر: از دانشگاه برداشته می‌شود و نفر بعدی جای او را می‌گیرد
        put(staff_officer_id=s1["id"], staff_officer2_id=s2["id"], staff_officer3_id=s3["id"])
        check("حذف کارشناس ستادی اول", c.delete(f"/users/{s1['id']}", headers=A).status_code == 200)
        row = next(u for u in c.get("/universities", headers=A).json() if u["id"] == uni["id"])
        check("با حذف کاربر، نفر بعدی جای او را می‌گیرد", (row["staff_officer_id"], row["staff_officer2_id"], row["staff_officer3_id"])
              == (s2["id"], s3["id"], None), row)

    print("\nFAILED:" if FAILED else "\nهمه‌ی تست‌ها گذشت.", FAILED or "")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

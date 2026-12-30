"""
D-142: جستجوی «کجاهای سامانه»: هر نفر با همه‌ی پرونده‌ها (هر وضعیت)، دوره‌های خدمت، ردیف‌های سنجش (هر نظام)
و هشدار ثبت تکراری. داده‌ها ساختگی است.

    python -m tests.test_d142
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_142_"))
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
        c.post("/users", headers=A, json={"full_name": "other", "username": "other", "role": "کارشناس", "password": "secret1"})
        OTHER = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "other", "password": "secret1"}).json()["token"]}

        p = c.post("/people", headers=A, json={"first_name": "رضا", "last_name": "دوباره", "national_id": "0012345911", "phone_mobile": "09121112233"}).json()
        # پرونده‌ی کاردانی ۱۴۰۲ فارغ‌التحصیل + پرونده‌ی کاردانی‌کارشناسی فعال
        old = c.post("/cases", headers=A, json={"person_id": p["id"], "level": "02", "advisor_id": me, "status": "ACTIVE"}).json()["id"]
        c.post(f"/cases/{old}/service-periods", headers=A, json={"entry_year": 1400, "entry_term": "مهر", "level": "02", "major": "برق", "accepted_university": "صنایع"})
        from app.database import SessionLocal
        from app import models
        with SessionLocal() as db:
            db.get(models.Case, old).status = "GRADUATED"
            db.commit()
        r = c.post("/cases", headers=A, json={"person_id": p["id"], "level": "05", "advisor_id": me, "status": "ACTIVE"})
        check("پرونده‌ی ادامه‌ی تحصیل", r.status_code == 200, r.text)
        new = r.json()["id"]
        c.post(f"/cases/{new}/service-periods", headers=A, json={"entry_year": 1403, "entry_term": "بهمن", "level": "03", "major": "برق", "accepted_university": "صنایع"})
        # ثبت تکراری قدیمی: هم‌نام با کد ملی دیگر
        p2 = c.post("/people", headers=A, json={"first_name": "رضا", "last_name": "دوباره", "national_id": "0012345920", "phone_mobile": "0912"}).json()
        c.post("/cases", headers=A, json={"person_id": p2["id"], "level": "02", "advisor_id": me, "status": "ACTIVE"})
        # سنجش با دو نظام
        per = c.post("/sanjesh/periods", headers=A, json={"title": "سنجش مهر ۱۴۰۵", "season": "مهر"}).json()
        # D-148: یک شخص در یک لیست یک ردیف دارد؛ ثبت در دو نظام = «هردو» (D-143)
        r = c.post(f"/sanjesh/periods/{per['id']}/entries", headers=A, json={"full_name": "رضا دوباره", "national_id": "0012345911", "phone": "0912",
                                                                         "level": "06", "advisor_id": me, "person_id": p["id"],
                                                                         "education_system": "هردو", "file_no": "111", "file_no_ak": "222", "majors": ["کامپیوتر"]})
        check("ردیف سنجش «هردو»", r.status_code == 200, r.text)

        rows = c.get("/cases/whereis", headers=A, params={"q": "رضا دوباره"}).json()
        g = next((x for x in rows if x["national_id"] == "0012345911"), None)
        check("هر دو نفر هم‌نام برگشت", len(rows) == 2, rows)
        kinds = [pl["kind"] for pl in g["places"]] if g else []
        check("دو پرونده (فارغ‌التحصیل و فعال)", g and sorted(pl["status"] for pl in g["places"] if pl["kind"] == "case") == ["ACTIVE", "GRADUATED"], g)
        check("دوره‌های خدمت هر دو پرونده", kinds.count("period") == 2, kinds)
        sj = [pl for pl in g["places"] if pl["kind"] == "sanjesh"]
        check("ردیف سنجش «هردو» در کجاهای سامانه", len(sj) == 1 and sj[0]["education_system"] == "هردو", g)
        check("شماره پرونده‌ی هر دو نظام هم برمی‌گردد", sj and (sj[0]["file_no"], sj[0]["file_no_ak"]) == ("111", "222"), g)
        check("هشدار هم‌نام با کد ملی دیگر", any("0012345920" in w for w in g["warnings"]), g["warnings"] if g else None)
        check("با کد ملی هم پیدا می‌شود", len(c.get("/cases/whereis", headers=A, params={"q": "۰۰۱۲۳۴۵۹۱۱"}).json()) == 1)
        check("با شماره پرونده‌ی سنجش هم پیدا می‌شود", any(x["national_id"] == "0012345911" for x in c.get("/cases/whereis", headers=A, params={"q": "222"}).json()))
        # D-145: ردیف سنجشِ کنسلی (بدون پرونده) ← لینک به همان ردیف در کنسلی‌ها
        e9 = c.post(f"/sanjesh/periods/{per['id']}/entries", headers=A, json={"full_name": "آرش فرضی‌نیا", "national_id": "9900000048", "phone": "0912",
                                                                          "level": "03", "advisor_id": me, "education_system": "علمی‌کاربردی"}).json()
        with SessionLocal() as db:
            w = models.Withdrawal(kind="کنسلی", space="cancel", source="sanjesh", entry_id=e9["id"], reason="تست", status="APPROVED")
            db.add(w)
            db.flush()
            db.get(models.SanjeshEntry, e9["id"]).withdrawn_id = w.id
            db.commit()
            wid = w.id
        pl = c.get("/cases/whereis", headers=A, params={"q": "آرش"}).json()[0]["places"][0]
        check("ردیف کنسلی: شناسه و فضای کنسلی برمی‌گردد", pl["withdrawn"] and pl["withdrawal_id"] == wid and pl["withdrawal_space"] == "cancel", pl)
        check("کارشناس بی‌ربط چیزی نمی‌بیند", c.get("/cases/whereis", headers=OTHER, params={"q": "رضا"}).json() == [])
        check("جستجوی کوتاه خالی", c.get("/cases/whereis", headers=A, params={"q": " ر "}).status_code in (200, 422))

    print("\nFAILED:" if FAILED else "\nهمه‌ی تست‌ها گذشت.", FAILED or "")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

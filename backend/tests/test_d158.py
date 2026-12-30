"""
D-158: فایل کدهای حسابداری مبنا: پیش‌نمایش و اعمال اصلاح کدها. داده‌ها ساختگی است.
داده‌ها ساختگی است.

    python -m tests.test_d158
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_158_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["EXCEL_WRITEBACK"] = "0"
os.environ["AUTO_BACKUP"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from openpyxl import Workbook  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import models  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.importer import Importer  # noqa: E402
from app.main import app  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:400])
    if not cond:
        FAILED.append(name)



def main():
    acc = TMP / "acc.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "1404"
    ws.append(["کد معین", "نام حساب تفصیلی", "حساب معادل"])
    ws.append(["کارشناسی", "رضا جابجا تست 14040203002-N", None])
    ws.append(["کارشناسی", "مینا جابجا تست 14040203001-N", None])
    ws.append(["کارشناسی", "سارا بیکد تست 14040203003-M", None])
    ws.append(["کارشناسی", "حسن صاحب تست 14040203004-M", None])
    ws.append(["کارشناسی", "بهاره انیسه تست 14040203005-A", None])
    ws.append(["کارشناسی", "نادر تایپی تست 1404023006", None])
    ws.append(["کاردانی", "کاوه مقطع تست 14040105007-N", None])  # D-160: در سامانه «کاردانی» ثبت شده، قرارداد ۰۵
    ws.append(["ارشد", "مصطفی ارشد تست 14040204009", None])
    wb.save(acc)
    with TestClient(app) as c:
        A = {"Authorization": "Bearer " + c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()["token"]}
        uid = c.get("/auth/me", headers=A).json()["id"]
        with SessionLocal() as db:
            def case(nid, first, last, code):
                p = models.Person(national_id=nid, first_name=first, last_name=last)
                db.add(p)
                db.flush()
                k = models.Case(person_id=p.id, level="03", advisor_id=uid, status="ACTIVE", institute_code=code,
                                finance_approval="APPROVED", manager_approval="APPROVED")
                db.add(k)
                db.flush()
                return k.id
            ids = {"reza": case("0012345911", "رضا", "جابجا تست", "14040203001"),      # کد مینا را دارد
                   "mina": case("0012345920", "مینا", "جابجا تست", "14040203002"),     # کد رضا را دارد
                   "sara": case("0012345938", "سارا", "بیکد تست", None),
                   "ali": case("0012345946", "علی", "غریبه تست", "14040203004"),       # کد مال حسن است
                   "bahare": case("0012345954", "بهاره", "انسیه تست", "14040203005"),  # غلط املایی = همان نفر
                   "kaveh": case("0012345962", "کاوه", "مقطع تست", None),
                   "nader": case("0012345970", "نادر", "تایپی تست", None)}
            k = db.get(models.Case, ids["kaveh"])
            k.level = "02"
            db.commit()
            db.commit()
        send = lambda apply, h=A: c.post("/reports/accounting-codes", headers=h, data={"apply": "true" if apply else "false"},  # noqa: E731
                                         files=[("files", ("acc.xlsx", open(acc, "rb")))])
        r = send(False)
        check("پیش‌نمایش", r.status_code == 200, r.text[:300])
        ch = {x["case_id"]: x for x in r.json()["changes"]}
        check("جابه‌جایی رضا و مینا پیشنهاد شد", ch.get(ids["reza"], {}).get("new") == "14040203002" and ch.get(ids["mina"], {}).get("new") == "14040203001", ch)
        check("سارا کد می‌گیرد", ch.get(ids["sara"], {}).get("new") == "14040203003")
        check("کد علی (مال حسن) برداشته می‌شود", ids["ali"] in ch and ch[ids["ali"]]["new"] is None)
        check("بهاره (غلط املایی) دست نمی‌خورد", ids["bahare"] not in ch)
        check("صفر جاافتاده‌ی حسابداری خودکار درست شد", any(p["code"] == "1404023006" and p.get("fixed") == "14040203006" for p in r.json()["problems"])
              and ch.get(ids["nader"], {}).get("new") == "14040203006", r.json()["problems"])
        check("کاردانیِ سامانه کد ۰۵ حسابداری و مقطع قرارداد ۰۵ می‌گیرد", ch.get(ids["kaveh"], {}).get("new") == "14040105007"
              and ch[ids["kaveh"]].get("new_level") == "05", ch.get(ids["kaveh"]))
        with SessionLocal() as db:
            check("پیش‌نمایش چیزی عوض نکرد", db.get(models.Case, ids["reza"]).institute_code == "14040203001")
        c.post("/users", headers=A, json={"full_name": "k", "username": "k", "role": "مدیر", "password": "secret1"})
        K = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "k", "password": "secret1"}).json()["token"]}
        check("فقط دسترسی کل", send(False, K).status_code == 403)
        r = send(True)
        check("اعمال", r.status_code == 200 and r.json()["applied"] and r.json()["changed"] == 6, r.text[:300])
        with SessionLocal() as db:
            g = lambda k: db.get(models.Case, ids[k]).institute_code  # noqa: E731
            check("کدها مطابق حسابداری", (g("reza"), g("mina"), g("sara"), g("ali"), g("bahare")) ==
                  ("14040203002", "14040203001", "14040203003", None, "14040203005"), (g("reza"), g("mina"), g("sara"), g("ali"), g("bahare")))
            h = db.query(models.Case).filter_by(institute_code="14040203004").first()
            check("حسن (جاافتاده) پرونده گرفت", h is not None and h.person.first_name == "حسن")
            check("سابقه‌ی اصلاح", db.query(models.AuditLog).filter_by(action="CODE_CORRECTED").count() == 6)
            kv = db.get(models.Case, ids["kaveh"])
            check("مقطع قرارداد اعمال شد", kv.level == "05" and kv.institute_code == "14040105007")
            check("کد قبلی نگه داشته شد", db.get(models.Case, ids["reza"]).previous_codes == ["14040203001"])
        check("بار دوم چیزی برای اصلاح نیست", send(False).json()["changes"] == [])

    print("\nFAILED:" if FAILED else "\nهمه‌ی تست‌ها گذشت.", FAILED or "")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

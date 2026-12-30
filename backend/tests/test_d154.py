"""
D-154: تغییر نام لیست سنجش، ورود دوباره‌ی اکسل را تکراری نمی‌کند؛ ادغام دو لیست تکراری. داده‌ها ساختگی است.
داده‌ها ساختگی است.

    python -m tests.test_d154
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_154_"))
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



def book(path):
    wb = Workbook()
    ws = wb.active
    ws.title = "لیست سنجش مهر 1405"
    ws.append(["لیست سنجش مهر 1405"])
    ws.append(["ردیف", "نام و نام خانوادگی", "کد موسسه", "کد ملی", "شماره تماس", "شماره پرونده سنجش", "شماره پیگیری سنجش", "مقطع", "رشته", "نظام آموزشی", "کارشناس", "ثبت نام"])
    ws.append([1, "یک تست", None, "0012345911", "0912", "1", "2", "کاردانی", "برق", "علمی کاربردی", "خانم تست", "انجام شد"])
    a = wb.create_sheet("لیست ثبت نامی های ارشد 405")
    a.append(["لیست سنجش های انجام شده ارشد 405"])
    a.append(["ردیف", "نام و نام خانوادگی", "رشته", "شماره تماس", "کد ملی", "شماره پرونده", "شماره شناسنامه", "نتیجه"])
    a.append([1, "ارشد تست", "معماری", "0912", "0012345920", "56", "1", None])
    wb.save(path)


def main():
    path = TMP / "k.xlsx"
    book(path)
    with TestClient(app) as c:
        A = {"Authorization": "Bearer " + c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()["token"]}
        # لیست ارشدی که از قبل (پیش از این نسخه) با نام کوتاه در سامانه هست و عنوان اکسل را نمی‌داند
        with SessionLocal() as db:
            db.add(models.SanjeshPeriod(title="سنجش ارشد ۴۰۵", season="سالانه_ارشد", level="04"))
            db.commit()
        with SessionLocal() as db:
            Importer(db, apply=True).run([path])
        ps = {p["title"]: p for p in c.get("/sanjesh/periods", headers=A).json()}
        check("لیست ارشدِ تغییرنام‌داده دوباره ساخته نشد", set(ps) == {"لیست سنجش مهر 1405", "سنجش ارشد ۴۰۵"}, list(ps))
        check("عنوان اکسل روی لیست قدیمی نشست", ps["سنجش ارشد ۴۰۵"]["excel_title"] == "لیست سنجش های انجام شده ارشد 405", ps["سنجش ارشد ۴۰۵"])
        mehr = ps["لیست سنجش مهر 1405"]
        r = c.patch(f"/sanjesh/periods/{mehr['id']}", headers=A, json={"title": "مهر ۱۴۰۵"})
        check("تغییر نام", r.status_code == 200 and r.json()["title"] == "مهر ۱۴۰۵" and r.json()["excel_title"] == "لیست سنجش مهر 1405", r.json())
        with SessionLocal() as db:
            Importer(db, apply=True).run([path])
        ps = c.get("/sanjesh/periods", headers=A).json()
        check("ورود دوباره بعد از تغییر نام لیست تکراری نساخت", len(ps) == 2, [p["title"] for p in ps])
        with SessionLocal() as db:
            check("ردیف تکراری هم ساخته نشد", db.query(models.SanjeshEntry).count() == 2, db.query(models.SanjeshEntry).count())

        # تکراری‌های ساخته‌شده‌ی قبلی: ادغام
        dup = c.post("/sanjesh/periods", headers=A, json={"title": "لیست سنجش مهر 1405 (تکراری)", "season": "مهر"}).json()
        uid = c.get("/auth/me", headers=A).json()["id"]
        add = lambda pid, nid, **kw: c.post(f"/sanjesh/periods/{pid}/entries", headers=A, json={"full_name": "یک تست", "national_id": nid, "phone": "0912",  # noqa: E731
                                                                                           "level": "02", "advisor_id": uid, "education_system": "علمی‌کاربردی", **kw}).json()
        add(dup["id"], "0012345911", university=None, majors=["برق"], id_number="777")
        add(dup["id"], "0012345938")
        ps = {p["id"]: p for p in c.get("/sanjesh/periods", headers=A).json()}
        check("لیست شبیه علامت می‌خورد", [x["id"] for x in ps[mehr["id"]]["similar"]] == [dup["id"]], ps[mehr["id"]]["similar"])
        check("ارشد و غیرارشد ادغام نمی‌شوند", c.post(f"/sanjesh/periods/{dup['id']}/merge-into", headers=A,
                                                     json={"target_id": ps and next(p for p in ps.values() if p["season"] == "سالانه_ارشد")["id"]}).status_code == 409)
        r = c.post(f"/sanjesh/periods/{dup['id']}/merge-into", headers=A, json={"target_id": mehr["id"]})
        check("ادغام لیست", r.status_code == 200 and r.json()["moved"] == 1 and r.json()["merged"] == 1, r.text[:300])
        ps = {p["id"]: p for p in c.get("/sanjesh/periods", headers=A).json()}
        check("لیست تکراری حذف شد و نام مقصد ماند", dup["id"] not in ps and ps[mehr["id"]]["title"] == "مهر ۱۴۰۵" and not ps[mehr["id"]]["similar"], ps)
        es = c.get(f"/sanjesh/periods/{mehr['id']}/entries", headers=A).json()
        one = [e for e in es if e["national_id"] == "0012345911"]
        check("همان کد ملی یکی شد و جای خالی پر شد", len(one) == 1 and one[0]["id_number"] == "777" and one[0]["tracking_no"] == "2", one)
        check("ردیف تازه منتقل شد", any(e["national_id"] == "0012345938" for e in es) and len(es) == 2, len(es))
        _, K = None, {"Authorization": "Bearer " + c.post("/auth/login", json={"username": c.post("/users", headers=A, json={"full_name": "k", "username": "k", "role": "کارشناس", "password": "secret1"}).json()["username"], "password": "secret1"}).json()["token"]}
        check("کارشناس ادغام لیست ندارد", c.post(f"/sanjesh/periods/{mehr['id']}/merge-into", headers=K, json={"target_id": mehr["id"]}).status_code == 403)

    print("\nFAILED:" if FAILED else "\nهمه‌ی تست‌ها گذشت.", FAILED or "")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

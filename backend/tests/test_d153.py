"""
D-153: هیچ ردیفی از لیست خدمات جا نمی‌ماند، و ادغام دو ثبت تکراری یک نفر. داده‌ها ساختگی است.
داده‌ها ساختگی است.

    python -m tests.test_d153
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_153_"))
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



HEADER = ["نام و نام خانوادگی", "کد ملی", "سال تولد", "کد موسسه", "شماره دانشجویی/دانش‌آموزی", "موسسه/نمایندگی",
          "مقطع", "نظام آموزشی", "دانشگاه", "سال", "ورودی", "وضعیت", "کارشناس", "کارشناس ستادی", "مدارک ناقص",
          "تأیید مالی", "تأیید مدیر"]


def main():
    path = TMP / "services.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "لیست خدمات"
    ws.append(HEADER)
    ws.append(["بی کد ملی تست", None, None, "14040203090", None, "موسسه", "کارشناسی", None, None, 1404, "مهر", "خدمات", "خانم تست", None, None, "تأیید", "تأیید"])
    ws.append(["مقطع نامعلوم تست", "0012345938", None, "14040203091", None, "موسسه", "؟؟", None, None, 1404, "مهر", "خدمات", "خانم تست", None, None, "تأیید", "تأیید"])
    ws.append(["کاوه آزمونی تست", "0012345946", None, None, None, "موسسه", "کاردانی", None, None, 1404, "مهر", "خدمات", "خانم تست", None, None, "تأیید", "تأیید"])
    ws.append(["بردیا تستی تست", "0012345946", None, "14040202092", None, "موسسه", "کاردانی", None, None, 1404, "مهر", "خدمات", "خانم تست", None, None, "تأیید", "تأیید"])
    wb.save(path)
    with TestClient(app) as c:
        A = {"Authorization": "Bearer " + c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()["token"]}
        uid = c.post("/users", headers=A, json={"full_name": "k", "username": "k", "role": "کارشناس", "password": "secret1"}).json()["id"]
        K = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "k", "password": "secret1"}).json()["token"]}
        for _ in range(2):
            with SessionLocal() as db:
                rep = Importer(db, apply=True).run([path])
        with SessionLocal() as db:
            P = models.Person
            names = {f"{p.first_name} {p.last_name}": p for p in db.query(P)}
            p = names.get("بی کد ملی تست")
            check("بدون کد ملی ← با کد ملی موقت از کد موسسه وارد شد", p is not None and p.national_id == "TMP14040203090", p and p.national_id)
            p = names.get("مقطع نامعلوم تست")
            cs = db.query(models.Case).filter_by(person_id=p.id).all() if p else []
            check("مقطع نامعلوم ← از کد موسسه (کارشناسی)", len(cs) == 1 and cs[0].level == "03", [x.level for x in cs])
            a, b = names.get("کاوه آزمونی تست"), names.get("بردیا تستی تست")
            check("کد ملی تکراری با نام دیگر ← دو شخص جدا", a is not None and b is not None and a.id != b.id
                  and a.national_id == "0012345946" and b.national_id == "TMP14040202092", (a and a.national_id, b and b.national_id))
            check("ورود دوباره تکراری نساخت", db.query(P).count() == 4, db.query(P).count())
        check("هشدار برای هر سه ایراد", sum(1 for w in rep["warnings"] if any(k in w["message"] for k in ("کد ملی موقت", "شناخته نشد"))) >= 3, rep["warnings"])

        # ---- ادغام: ثبت موقت (پرونده‌ی فارغ‌التحصیل + ردیف سنجش) و ثبت واقعی (ردیف سنجش با شماره پیگیری)
        with SessionLocal() as db:
            per = models.SanjeshPeriod(title="سنجش مهر ۱۴۰۵", season="مهر")
            db.add(per)
            db.flush()
            pa = models.Person(national_id="TMP000001", first_name="اسامه", last_name="نمونه قشمی")
            pb = models.Person(national_id="0012345911", first_name="اسامه", last_name="نمونه قشمی", phone_mobile="09121234567", father_name="علی")
            db.add_all([pa, pb])
            db.flush()
            case = models.Case(person_id=pa.id, level="02", advisor_id=uid, status="GRADUATED", institute_code="14030102001",
                               finance_approval="APPROVED", manager_approval="APPROVED")
            db.add(case)
            db.flush()
            e1 = models.SanjeshEntry(period_id=per.id, full_name="اسامه نمونه قشمی", national_id="TMP000001", person_id=pa.id, phone="0912",
                                     level="02", majors=["کسب و کار"], advisor_id=uid, education_system="علمی‌کاربردی")
            e2 = models.SanjeshEntry(period_id=per.id, full_name="اسامه نمونه قشمی", national_id="0012345911", person_id=pb.id, phone="0912",
                                     level="02", advisor_id=uid, tracking_no="4823", file_no="338", education_system="ندارد")
            db.add_all([e1, e2])
            db.commit()
            case_id, pa_id, pb_id = case.id, pa.id, pb.id
        w = c.get("/cases/whereis", headers=A, params={"q": "اسامه"}).json()
        g = next((x for x in w if x["national_id"] == "TMP000001"), None)
        check("جستجو تکراری را با کد ملی دیگر و اجازه‌ی ادغام نشان می‌دهد", g is not None and g["duplicates"] == ["0012345911"] and g["can_merge"], g)
        check("کارشناس اجازه‌ی ادغام ندارد", c.post("/people/merge", headers=K, json={"nids": ["TMP000001", "0012345911"]}).status_code == 403)
        r = c.post("/people/merge", headers=A, json={"nids": ["TMP000001", "0012345911"]})
        check("ادغام انجام شد", r.status_code == 200, r.text[:300])
        check("کد ملی واقعی ماند (پیش‌فرض)", r.json().get("national_id") == "0012345911", r.json())
        with SessionLocal() as db:
            check("ثبت موقت حذف شد", db.get(models.Person, pa_id) is None)
            pb = db.get(models.Person, pb_id)
            check("پرونده به شخص ماندنی رسید", db.get(models.Case, case_id).person_id == pb_id)
            es = db.query(models.SanjeshEntry).filter_by(national_id="0012345911").all()
            check("دو ردیف سنجشِ یک دوره یکی شد", len(es) == 1 and db.query(models.SanjeshEntry).count() == 1, len(es))
            e = es[0]
            check("جاهای خالی ردیف از دیگری پر شد", e.majors == ["کسب و کار"] and e.tracking_no == "4823" and e.education_system == "علمی‌کاربردی",
                  (e.majors, e.tracking_no, e.education_system))
            check("اطلاعات شخص ماند", pb.phone_mobile == "09121234567" and pb.father_name == "علی")
        w = c.get("/cases/whereis", headers=A, params={"q": "اسامه"}).json()
        check("بعد از ادغام فقط یک نفر", len(w) == 1 and not w[0]["warnings"], w)
        # D-156: کد ملی موقت از نام (حروف کوچک) هم ادغام می‌شود
        with SessionLocal() as db:
            per = db.query(models.SanjeshPeriod).first()
            db.add(models.SanjeshEntry(period_id=per.id, full_name="بهاره تست", national_id="TMPN1f83f3f9c7", phone="0912", level="02",
                                       advisor_id=uid, education_system="ندارد", tracking_no="55"))
            db.add(models.Person(national_id="0012345920", first_name="بهاره", last_name="تست"))
            db.commit()
        r = c.post("/people/merge", headers=A, json={"nids": ["TMPN1f83f3f9c7", "0012345920"]})
        with SessionLocal() as db:
            e = db.query(models.SanjeshEntry).filter_by(tracking_no="55").one()
            check("ادغام کد ملی موقت با حروف کوچک", r.status_code == 200 and e.national_id == "0012345920" and e.person_id is not None, (r.text[:200], e.national_id))
        check("ادغام دوباره ← ۴۰۴", c.post("/people/merge", headers=A, json={"nids": ["TMP000001", "0012345999"]}).status_code == 404)

    print("\nFAILED:" if FAILED else "\nهمه‌ی تست‌ها گذشت.", FAILED or "")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

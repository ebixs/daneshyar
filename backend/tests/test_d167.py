"""
D-167: «نگار نمونه‌پور» — پرونده‌ی واقعی با مدارک بی‌کد مانده بود و همگام‌سازی برای همان نفر شخص دوم با کد ملی
موقت TMP+کد ساخته بود. داده‌ها ساختگی است.

    python -m tests.test_d167
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_167_"))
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
from app.identity_repair import repair_temp_duplicates  # noqa: E402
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
    ws.append(["کد معین", "نام حساب تفصیلی"])
    ws.append(["کارشناسی ", "ليلا صادقي نمونه 14040203072-B"])
    ws.append(["کارشناسی ", "حمید دوتا تست 14040203080-B"])
    ws.append(["کارشناسی ", "سمیرا تازه تست 14040203090-B"])
    wb.save(acc)
    with TestClient(app) as c:
        c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"})
        with SessionLocal() as db:
            uid = db.query(models.User).first().id

            def person(nid, first, last):
                p = models.Person(national_id=nid, first_name=first, last_name=last)
                db.add(p)
                db.flush()
                return p

            def case(p, code, status="ACTIVE", level="03"):
                k = models.Case(person_id=p.id, level=level, advisor_id=uid, status=status, institute_code=code,
                                finance_approval="APPROVED", manager_approval="APPROVED")
                db.add(k)
                db.flush()
                return k

            # ۱. وضع خراب سامانه‌ی واقعی: پرونده‌ی اصلی بی‌کد با مدرک بارگذاری‌شده + ثبت موقت کددار
            real = person("9900000013", "لیلا", "صادقی نمونه")
            rc = case(real, None, status="SANJESH")
            folder = TMP / "Mossese" / "لیلا صادقی نمونه"
            folder.mkdir(parents=True)
            (folder / "کارت ملی.jpg").write_bytes(b"x")
            rc.folder_path = str(folder)
            db.add(models.Document(case_id=rc.id, doc_type="کارت ملی", status="UPLOADED", file_path=str(folder / "کارت ملی.jpg")))
            rc_id = rc.id
            tmp = person("TMP14040203072", "ليلا", "صادقي نمونه")
            tc = case(tmp, "14040203072")
            db.add(models.ServicePeriod(case_id=tc.id, entry_year=1404, entry_term="بهمن", level="03", education_system="ندارد", status="خدمات"))
            db.add(models.Document(case_id=tc.id, doc_type="کارت ملی", status="MISSING"))

            # ۲. دو آدم واقعی هم‌نام ← دست نمی‌خورد
            person("0012345911", "حمید", "دوتا تست")
            person("0012345920", "حمید", "دوتا تست")
            t2 = person("TMP14040203080", "حمید", "دوتا تست")
            case(t2, "14040203080")

            # ۳. ثبت موقتی که رویش کار شده (مدرک) ← خودکار یکی نمی‌شود
            r3 = person("0012345938", "سمیرا", "تازه تست")
            case(r3, None)
            t3 = person("TMP14040203090", "سمیرا", "تازه تست")
            k3 = case(t3, "14040203090")
            db.add(models.Document(case_id=k3.id, doc_type="کارت ملی", status="UPLOADED", file_path=str(TMP / "f.jpg")))
            db.commit()

        # همگام‌سازی (ورود اکسل حسابداری)
        with SessionLocal() as db:
            out = Importer(db, True).run([acc])
        with SessionLocal() as db:
            P = models.Person
            check("ثبت موقت لیلا حذف شد", db.query(P).filter_by(national_id="TMP14040203072").first() is None,
                  out.get("warnings"))
            p = db.query(P).filter_by(national_id="9900000013").one()
            cs = db.query(models.Case).filter_by(person_id=p.id).all()
            check("لیلا یک پرونده دارد", len(cs) == 1, [(k.id, k.institute_code) for k in cs])
            k = cs[0]
            check("کد 14040203072 روی پرونده‌ی اصلی (با مدارک) نشست", k.institute_code == "14040203072" and k.id == rc_id, k.institute_code)
            docs = db.query(models.Document).filter_by(case_id=k.id).all()
            check("مدرک بارگذاری‌شده سر جایش است", any(d.file_path and Path(d.file_path).is_file() for d in docs),
                  [(d.doc_type, d.file_path) for d in docs])
            check("پوشه به نام کد رفت", k.folder_path and "14040203072" in Path(k.folder_path).name, k.folder_path)
            check("پرونده‌ی در سنجش دوره‌ی خدمت ساختگی نگرفت", len(k.service_periods) == 0 and k.status == "SANJESH")
            check("در گزارش همگام‌سازی آمده", any("یکی شد" in w["message"] for w in out["warnings"]), out["warnings"][:5])
            check("دو هم‌نام واقعی: ثبت موقت دست نخورد", db.query(P).filter_by(national_id="TMP14040203080").first() is not None)
            check("ثبت موقتِ دارای مدرک دست نخورد", db.query(P).filter_by(national_id="TMP14040203090").first() is not None)
            check("اجرای دوباره چیزی عوض نمی‌کند", repair_temp_duplicates(db) == [])

        # ادغام دستی از «اصلاح داده» هم پرونده‌ها را یکی می‌کند
        with SessionLocal() as db:
            p = models.Person(national_id="0012345946", first_name="نرگس", last_name="دستی تست")
            db.add(p)
            db.flush()
            uid = db.query(models.User).first().id
            a = models.Case(person_id=p.id, level="02", advisor_id=uid, status="ACTIVE", finance_approval="APPROVED", manager_approval="APPROVED")
            t = models.Person(national_id="TMP14040102055", first_name="نرگس", last_name="دستی")
            db.add_all([a, t])
            db.flush()
            db.add(models.Case(person_id=t.id, level="05", advisor_id=uid, status="ACTIVE", institute_code="14040105055",
                               finance_approval="APPROVED", manager_approval="APPROVED"))
            db.commit()
            aid = a.id
        tok = c.post("/auth/login", json={"username": "owner", "password": "secret1"}).json()["token"]
        r = c.post("/people/merge", headers={"Authorization": "Bearer " + tok}, json={"nids": ["0012345946", "TMP14040102055"]})
        check("ادغام دستی موفق", r.status_code == 200, r.text)
        check("ادغام دستی پرونده‌ها را هم یکی کرد", r.json().get("combined_cases") == 1, r.json())
        with SessionLocal() as db:
            k = db.get(models.Case, aid)
            check("پرونده‌ی بی‌کد کد و مقطع قرارداد (۰۵) گرفت", k.institute_code == "14040105055" and k.level == "05", (k.institute_code, k.level))

    # کد از پرونده‌ای که نام کوچکش با نام حسابداری یکی است برداشته نمی‌شود (فقط گزارش)
    from app.code_master import plan
    with SessionLocal() as db:
        uid = db.query(models.User).first().id
        p = models.Person(national_id="0012345954", first_name="مریم", last_name="رحیمی")
        db.add(p)
        db.flush()
        k = models.Case(person_id=p.id, level="03", advisor_id=uid, status="ACTIVE", institute_code="14040203099",
                        finance_approval="APPROVED", manager_approval="APPROVED")
        db.add(k)
        db.commit()
        res = plan(db, {"14040203099": {"name": "مریم فرضی", "sheet": "1404", "row": 9}})
        check("کد «مریم» برداشته نشد، فقط گزارش شد",
              not any(ch["case_id"] == k.id for ch in res["changes"]) and any(n["case_id"] == k.id for n in res["notes"]), res)

    print("\nهمه‌ی تست‌ها گذشت." if not FAILED else f"\n{len(FAILED)} تست شکست خورد: {FAILED}")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

"""
D-120: کسی که به کنسلی یا راکد می‌رود، کل پوشه‌اش به «<سال>/کنسلی ها» یا «<سال>/راکد ها» منتقل می‌شود
(از سامانه، از اکسل موسسه، و برای موارد قبلی با دکمه‌ی بایگانی)؛ مدارک بعد از جابه‌جایی هم باز می‌شوند.

    python -m tests.test_d120
"""
import io
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_120_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import Workbook  # noqa: E402

from app.main import app  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:500])
    if not cond:
        FAILED.append(name)


def main():
    from app import models, services
    from app.database import SessionLocal

    year = str(services.today_jalali()[0])
    with TestClient(app) as c:
        A = {"Authorization": "Bearer " + c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()["token"]}
        me = c.get("/auth/me", headers=A).json()["id"]

        def new_case(first, nid, upload=True):
            p = c.post("/people", headers=A, json={"first_name": first, "last_name": "تست", "national_id": nid, "phone_mobile": "0912"}).json()
            cid = c.post("/cases", headers=A, json={"person_id": p["id"], "level": "03", "advisor_id": me, "status": "ACTIVE"}).json()["id"]
            c.post(f"/cases/{cid}/allocate-code", headers=A, json={"year": 1405, "entry": "01"})
            if upload:
                d = next(x for x in c.get(f"/cases/{cid}/documents", headers=A).json() if x["doc_type"] == "کارت ملی")
                c.post(f"/cases/{cid}/documents/{d['id']}/upload", headers=A, files={"file": ("k.jpg", b"\xff\xd8" + first.encode(), "image/jpeg")})
                return cid, d["id"]
            return cid, None

        def doc_ok(cid, did, first):
            r = c.get(f"/cases/{cid}/documents/{did}/file", headers=A)
            return r.status_code == 200 and r.content == b"\xff\xd8" + first.encode()

        # ---- راکد از سامانه
        cid, did = new_case("رامین", "0012345743")
        orig = Path(c.get(f"/cases/{cid}", headers=A).json()["folder_path"])
        r = c.post("/withdrawals", headers=A, data={"kind": "سربازی", "reason": "مشمول سربازی", "case_id": cid, "space": "dormant"})
        now = Path(c.get(f"/cases/{cid}", headers=A).json()["folder_path"])
        check("راکد: کل پوشه به سال/راکد ها", r.status_code == 200 and now.parent.name == "راکد ها" and now.parent.parent.name == year
              and now.is_dir() and not orig.exists(), now)
        check("راکد: مدرک بعد از جابه‌جایی باز می‌شود", doc_ok(cid, did, "رامین"))
        w = r.json()
        r = c.post(f"/withdrawals/{w['id']}/restore", headers=A, json={"reason": "برگشت از سربازی", "target": "services", "period_mode": "new",
                                                                  "entry_year": 1405, "entry_term": "مهر", "major": "حسابداری"})
        back = Path(c.get(f"/cases/{cid}", headers=A).json()["folder_path"])
        check("برگشت: پوشه سر جای قبلی و مدرک باز می‌شود", r.status_code == 200 and back == orig and orig.is_dir() and doc_ok(cid, did, "رامین"), r.text)

        # ---- کنسلی از سامانه
        cid2, did2 = new_case("کامران", "0012345751")
        r = c.post("/withdrawals", headers=A, data={"kind": "کنسلی", "reason": "انصراف از ادامه", "case_id": cid2, "space": "cancel"})
        now = Path(c.get(f"/cases/{cid2}", headers=A).json()["folder_path"])
        check("کنسلی: کل پوشه به سال/کنسلی ها و مدرک باز می‌شود", r.status_code == 200 and now.parent.name == "کنسلی ها" and doc_ok(cid2, did2, "کامران"), now)

        # ---- کنسلی/راکد قدیمی که پوشه‌اش سر جای اصلی مانده
        cid3, did3 = new_case("سهراب", "0012345760")
        old3 = Path(c.get(f"/cases/{cid3}", headers=A).json()["folder_path"])
        with SessionLocal() as db:
            db.get(models.Case, cid3).status = "DORMANT"
            db.commit()
        pre = c.post("/archive/space-folders", headers=A, data={"apply": "false"}).json()
        check("بایگانی: پیش‌نمایش پوشه‌ی جامانده", pre["dormant"] == 1 and pre["cancel"] == 0 and old3.is_dir(), pre)
        ap = c.post("/archive/space-folders", headers=A, data={"apply": "true"}).json()
        now3 = Path(c.get(f"/cases/{cid3}", headers=A).json()["folder_path"])
        check("بایگانی: پوشه به راکد ها رفت و مدرک باز می‌شود", ap["applied"] and now3.parent.name == "راکد ها" and doc_ok(cid3, did3, "سهراب"), ap)
        check("بار دوم چیزی نمانده", c.post("/archive/space-folders", headers=A, data={"apply": "false"}).json()["count"] == 0)

        # ---- ورود از اکسل موسسه
        cid4, did4 = new_case("پرویز", "0012345778")
        old4 = Path(c.get(f"/cases/{cid4}", headers=A).json()["folder_path"])
        wb = Workbook()
        ws = wb.active
        ws.title = "کنسل ها و حذفی ها"
        ws.append(["نام و نام خانوادگی", "کد موسسه", "کد ملی", "توضیح", "تاریخ ثبت"])
        ws.append(["پرویز تست", None, "0012345778", "انصراف داد", "1405/08/01"])
        buf = io.BytesIO()
        wb.save(buf)
        r = c.post("/reports/import", headers=A, data={"apply": "true"}, files=[("files", ("x.xlsx", buf.getvalue(), "application/octet-stream"))]).json()
        now4 = Path(c.get(f"/cases/{cid4}", headers=A).json()["folder_path"])
        check("اکسل: پرونده کنسل و کل پوشه به کنسلی ها", r["counts"].get("پوشه به کنسلی ها رفت") == 1 and now4.parent.name == "کنسلی ها"
              and not old4.exists() and doc_ok(cid4, did4, "پرویز"), r["counts"])
        cancel = c.get("/withdrawals", headers=A, params={"space": "cancel"}).json()
        w4 = next(x for x in cancel if x["case_id"] == cid4)
        r = c.post(f"/withdrawals/{w4['id']}/restore", headers=A, json={"reason": "برگشت", "target": "services", "period_mode": "new",
                                                                   "entry_year": 1405, "entry_term": "مهر", "major": "حسابداری"})
        back4 = Path(c.get(f"/cases/{cid4}", headers=A).json()["folder_path"])
        check("برگشتِ کنسلی اکسل: پوشه سر جای قبلی", r.status_code == 200 and back4 == old4 and doc_ok(cid4, did4, "پرویز"), r.text)

    print("\n" + ("همه موفق ✔" if not FAILED else f"✘ {len(FAILED)} ناموفق: {FAILED}"))
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

"""
D-201: «تعهد نامه»‌ی مدارک — ساخت Word پرشده از پرونده با تاریخ امروز در «فرم ثبت نام»، و شناختن
نسخه‌ی امضاشده‌ی بارگذاری‌شده. داده‌ها ساختگی است.

    python -m tests.test_d201
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_201_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["EXCEL_WRITEBACK"] = "0"
os.environ["AUTO_BACKUP"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from docx import Document  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import services  # noqa: E402
from app.engines import doc_engine as de  # noqa: E402
from app.main import app  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:400])
    if not cond:
        FAILED.append(name)


def main():
    with TestClient(app) as c:
        s = c.post("/auth/setup", json={"full_name": "مدیر", "username": "admin", "password": "secret1"}).json()
        c.headers["Authorization"] = "Bearer " + s["token"]
        uid = s["user"]["id"]
        p = c.post("/people", json={"first_name": "سارا", "last_name": "نمونه", "national_id": "0012345678", "gender": "زن",
                                    "father_name": "حسن", "id_number": "123", "issued_from": "تبریز", "birth_date": "1380/02/03"}).json()
        cid = c.post("/cases", json={"person_id": p["id"], "level": "05", "education_system": "علمی‌کاربردی", "advisor_id": uid,
                                     "status": "ACTIVE"}).json()["id"]
        c.post(f"/cases/{cid}/allocate-code", json={"year": 1405, "entry": "01"})

        r = c.post(f"/cases/{cid}/generate/commitment", json={"major": "حسابداری"})
        check("تعهدنامه ساخته شد", r.status_code == 200 and r.json()["docx"] == "فرم ثبت نام/تعهدنامه 14050105001.docx", r.text)
        folder = Path(c.get(f"/cases/{cid}").json()["folder_path"])
        doc = Document(str(folder / r.json()["docx"]))
        body, head = de.body_text(doc), de.header_text(doc)
        for label, want in (("نام", "سارا نمونه"), ("کد ملی", "۰۰۱۲۳۴۵۶۷۸"), ("شماره شناسنامه", "۱۲۳"), ("نام پدر", "حسن"),
                            ("محل صدور", "تبریز"), ("تولد", "۱۳۸۰/۰۲/۰۳"), ("رشته", "حسابداری")):
            check(f"{label} پر شد", want in body, body[:300])
        today = de.fa(services.today_jalali_str())
        check("تاریخ امروز", today in body and today in head, (today, head))
        check("متن اصلاح‌شده‌ی نقص پرونده",
              "ارائه مدارک به عهده اینجانب میباشد و موارد زیر در صورت عدم ارائه جز نقص پرونده میباشد" in body)
        check("هر ۶ مدرک فهرست شده", all(x in body for x in de.COMMITMENT_DOCS))

        files = c.get(f"/cases/{cid}/files").json()
        flat = files if isinstance(files, list) else [f for v in files.values() if isinstance(v, list) for f in v]
        kinds = {f.get("name"): f.get("kind") for f in flat if isinstance(f, dict)}
        check("Word ساخته‌شده = «تعهدنامه»", kinds.get("تعهدنامه 14050105001.docx") == "تعهدنامه", kinds)

        r = c.post(f"/cases/{cid}/files/upload", data={"subdir": "فرم ثبت نام"},
                   files={"file": ("تعهدنامه امضا شده.pdf", b"%PDF-1.4 x", "application/pdf")})
        check("بارگذاری نسخه‌ی امضاشده", r.status_code == 200, r.text)
    check("نسخه‌ی امضاشده شناخته می‌شود", services.classify_case_file("فرم ثبت نام/تعهدنامه امضا شده.pdf") == "تعهدنامه امضاشده")
    check("فرم ثبت‌نام همان قبلی می‌ماند", services.classify_case_file("فرم ثبت نام/فرم ثبت نام امضا شده.pdf") == "فرم ثبت‌نام امضاشده")
    check("«تعهد نامه» با فاصله هم", services.classify_case_file("فرم ثبت نام/تعهد نامه.docx") == "تعهدنامه")

    print("\nنتیجه:", "همه درست" if not FAILED else f"{len(FAILED)} خطا: {FAILED}")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

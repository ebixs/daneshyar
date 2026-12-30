"""
تست بارگذاری مدارک، فایل‌های پوشه، تولید قرارداد/فرم و کنسلی با فسخ‌نامه.

اجرا (از پوشه‌ی backend):
    python -m tests.test_documents
"""
import io
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_docs_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = os.getenv("DOCS_PDF", "0")  # LibreOffice در تست کند است
os.environ["TEMPLATES_DIR"] = str(TMP / "templates")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from docx import Document  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:300])
    if not cond:
        FAILED.append(name)


def main():
    with TestClient(app) as c:
        s = c.post("/auth/setup", json={"full_name": "مدیر", "username": "admin", "password": "secret1"}).json()
        c.headers["Authorization"] = "Bearer " + s["token"]
        uid = s["user"]["id"]
        p = c.post("/people", json={"first_name": "سارا", "last_name": "نمونه", "national_id": "0012345678", "gender": "زن",
                                    "father_name": "حسن", "phone_mobile": "09120000000", "city": "تهران", "issued_from": "تهران"}).json()
        case = c.post("/cases", json={"person_id": p["id"], "level": "05", "education_system": "علمی‌کاربردی", "advisor_id": uid, "status": "ACTIVE"}).json()
        cid = case["id"]
        docs = c.get(f"/cases/{cid}/documents").json()
        photo = next(d for d in docs if d["doc_type"] == "عکس پرسنلی")
        r = c.post(f"/cases/{cid}/documents/{photo['id']}/upload", files={"file": ("a.jpg", b"\xff\xd8jpeg", "image/jpeg")})
        check("بدون پوشه: بارگذاری پوشه را خودکار می‌سازد (D-97)", r.status_code == 200 and "(کد ملی 0012345678)" in r.json()["file_path"], r.text)

        r = c.post(f"/cases/{cid}/allocate-code", json={"year": 1405, "entry": "01"})
        check("بعد از صدور کد پوشه به مسیر کددار منتقل شد", r.status_code == 200 and r.json()["folder_path"].endswith("سارا نمونه 14050105001"), r.text)
        folder = Path(r.json()["folder_path"])
        ph = next(d for d in c.get(f"/cases/{cid}/documents").json() if d["doc_type"] == "عکس پرسنلی")
        check("مسیر مدرک هم همراه پوشه عوض شد", ph["file_path"].startswith(str(folder)) and Path(ph["file_path"]).is_file(), ph)
        check("پوشه‌ی ۰۵ = «کاردانی،کارشناسی 05» (D-83)", folder.parent.name == "کاردانی،کارشناسی 05", folder)

        r = c.post(f"/cases/{cid}/documents/{photo['id']}/upload", files={"file": ("a.jpg", b"\xff\xd8jpeg", "image/jpeg")})
        check("بارگذاری عکس", r.status_code == 200 and r.json()["status"] == "UPLOADED", r.text)
        check("فایل در «مدارک دانشجو»", (folder / "مدارک دانشجو" / "عکس پرسنلی.jpg").is_file())
        r = c.post(f"/cases/{cid}/documents/{photo['id']}/upload", files={"file": ("b.jpg", b"\xff\xd8v2", "image/jpeg")})
        check("بارگذاری دوباره نام جدا می‌گیرد", (folder / "مدارک دانشجو" / "عکس پرسنلی (2).jpg").is_file())
        r = c.post(f"/cases/{cid}/documents/{photo['id']}/upload", files={"file": ("x.exe", b"MZ", "application/octet-stream")})
        check("پسوند غیرمجاز رد می‌شود", r.status_code == 422)
        r = c.get(f"/cases/{cid}/documents/{photo['id']}/file")
        check("دیدن فایل مدرک", r.status_code == 200 and r.content == b"\xff\xd8v2", r.status_code)
        r = c.get(f"/cases/{cid}/documents/{photo['id']}/file", params={"token": s["token"]}, headers={"Authorization": ""})
        check("لینک مستقیم با توکن (برای <img>)", r.status_code == 200, r.status_code)
        r = c.get(f"/cases/{cid}/files/download", params={"path": "../../../../etc/passwd"})
        check("جلوگیری از خروج از پوشه", r.status_code == 404)

        contract = c.post(f"/cases/{cid}/contracts", json={"contract_type": "دانشگاهی", "contract_date": "1405/07/01",
                                                           "total_amount": 230_000_000, "discount": 0, "prepay_amount": 50_000_000,
                                                           "prepay_date": "1405/07/05", "payment_ref": "6298",
                                                           "normal_installment": 40_000_000, "installment_day": 5}).json()
        r = c.post(f"/cases/{cid}/generate/contract/{contract['id']}", json={"major": "برق صنعتی"})
        check("تولید قرارداد", r.status_code == 200 and r.json()["docx"].startswith("قرارداد/"), r.text)
        doc = Document(str(folder / r.json()["docx"]))
        from app.engines import doc_engine as de
        text = de.body_text(doc) + de.header_text(doc)
        check("قرارداد: نام، رشته، مقطع، شماره", all(k in text for k in ("سارا نمونه", "برق صنعتی", "کاردانی، کارشناسی", "۰۰۱/۰۵/۰۱/۱۴۰۵")), text[:400])
        check("قرارداد: بدون تخفیف، جمله‌ی تخفیف نیست (D-23b)", "تخفیف" not in text.split("فیش")[0])
        check("قرارداد: خانم + صادره از", "خانم" in text and "صادره از" in text)
        slip = doc.tables[-1]
        check("فیش اقساط: بخش جدا با جدول و استثنای بولد", len(doc.sections) == 2 and any(r.cells[0].paragraphs[0].runs[0].bold for r in slip.rows[2:-1]))

        # D-89: مهر و امضای خودکار
        r = c.post(f"/cases/{cid}/generate/contract/{contract['id']}", json={"with_stamp": True})
        check("مهر خودکار پیش از تأییدها ممنوع", r.status_code == 409 and "تأیید" in r.text, r.text)
        c.post(f"/cases/{cid}/approve-finance", params={"decision": "APPROVED"})
        c.post(f"/cases/{cid}/approve-manager", params={"decision": "APPROVED"})
        r = c.post(f"/cases/{cid}/generate/contract/{contract['id']}", json={"with_stamp": True})
        check("بدون تصویر مهر → پیام روشن", r.status_code == 409 and "تنظیمات" in r.text, r.text)
        from PIL import Image
        buf = io.BytesIO(); Image.new("RGB", (200, 150), (255, 255, 255)).save(buf, "JPEG")
        r = c.post("/settings/stamp", files={"file": ("stamp.jpg", buf.getvalue(), "image/jpeg")})
        check("بارگذاری مهر موسسه", r.status_code == 200 and r.json()["exists"], r.text)
        r = c.post(f"/cases/{cid}/generate/contract/{contract['id']}", json={"with_stamp": True})
        doc = Document(str(folder / r.json()["docx"]))
        check("مهر در پاورقی همه‌ی صفحه‌ها", r.status_code == 200 and bool(doc.sections[0].footer._element.xpath(".//pic:pic")))

        # قالب Word خود موسسه با جای‌نگهدار
        tdir = Path(os.environ["TEMPLATES_DIR"]); tdir.mkdir(parents=True, exist_ok=True)
        t = Document(); t.add_paragraph("قرارداد {{شماره_قرارداد}} برای {{عنوان}} {{نام_کامل}} مبلغ {{مبلغ_کل}} ریال"); t.save(tdir / "قرارداد دانشگاهی.docx")
        r = c.post(f"/cases/{cid}/generate/contract/{contract['id']}")
        doc = Document(str(folder / r.json()["docx"]))
        check("قالب Word موسسه پر شد", r.json()["template"] == "قالب Word موسسه" and doc.paragraphs[0].text == "قرارداد ۰۰۱/۰۵/۰۱/۱۴۰۵ برای خانم سارا نمونه مبلغ ۲۳۰٬۰۰۰٬۰۰۰ ریال", doc.paragraphs[0].text)

        r = c.post(f"/cases/{cid}/generate/registration-form")
        check("تولید فرم ثبت‌نام", r.status_code == 200 and (folder / r.json()["docx"]).is_file(), r.text)
        # D-107: همان تقاضانامه‌ی سنجش، کادرها پر
        _x = (folder / r.json()["docx"]).read_bytes()
        import zipfile as _zf, io as _io2
        _xml = _zf.ZipFile(_io2.BytesIO(_x)).read("word/document.xml").decode()
        check("فرم ثبت‌نام = تقاضانامه‌ی سنجش پرشده", "پیش نویس تقاضانامه" in _xml and "سارا" in _xml and "FIELD:first_name" in _xml, _xml[:200])
        lst = c.get(f"/cases/{cid}/files").json()
        names = {f["path"] for f in lst["files"]}
        check("فهرست فایل‌های پوشه", "فرم ثبت نام/فرم ثبت نام 14050105001.docx" in names and any(n.startswith("قرارداد/") for n in names), names)
        r = c.get(f"/cases/{cid}/files/download", params={"path": "فرم ثبت نام/فرم ثبت نام 14050105001.docx"})
        check("دانلود فایل پوشه", r.status_code == 200 and r.content[:2] == b"PK")
        r = c.post(f"/cases/{cid}/files/upload", data={"subdir": "قرارداد"}, files={"file": ("signed.pdf", b"%PDF-1.4", "application/pdf")})
        check("بارگذاری قرارداد امضاشده", r.status_code == 200 and (folder / "قرارداد" / "signed.pdf").is_file(), r.text)
        hist = c.get(f"/cases/{cid}/history").json()
        check("تاریخچه‌ی پرونده", {"DOCUMENT_UPLOADED", "DOCUMENT_GENERATED", "CODE_ASSIGNED"} <= {h["action"] for h in hist}, [h["action"] for h in hist])

        r = c.post(f"/cases/{cid}/cancel-with-letter", data={"cancel_reason": "انصراف شخصی"}, files={"file": ("fasakh.pdf", b"%PDF-1.4 letter", "application/pdf")})
        check("کنسلی با بارگذاری فسخ‌نامه", r.status_code == 200, r.text)
        moved = Path(c.get(f"/cases/{cid}").json()["folder_path"])
        check("پوشه به «کنسلی ها» منتقل شد و فسخ‌نامه داخلش است", "کنسلی ها" in str(moved) and any((moved / "فصخ نامه").iterdir()), moved)

    # D-101: قرارداد هر سه نوع با متن موسسه در قالب رسمی سامانه (سربرگ/پاورقی/قاب)، مهر فقط وقتی خواسته شود
    from app.engines import doc_engine as de
    rows = [{"seq": 0, "kind": "prepay", "due_date": "1405/06/24", "amount": 50_000_000, "is_exception": False},
            {"seq": 1, "kind": "installment", "due_date": "1405/07/25", "amount": 30_000_000, "is_exception": False},
            {"seq": 2, "kind": "installment", "due_date": "1405/12/15", "amount": 20_000_000, "is_exception": True}]
    stamp = TMP / "stamp.png"
    from PIL import Image
    Image.new("RGBA", (300, 200), (0, 0, 200, 255)).save(stamp)
    for typ, must in (("دانشگاهی", "ماده هشتم"), ("دیپلم_و_مهارت", "سیدا"), ("ارشد", "تبصره ۱:")):
        d = de.ContractData(typ, "022/03/01/1405", "1405/06/20", "زهرا", "خانم", "سارا نمونه", "حسن", "0012345678", "09120000000",
                            "تهران", "حسابداری", "کارشناسی", "تهران", "1234567890", 100_000_000, 0, 50_000_000, "1405/06/24", "7459", 30_000_000, rows)
        for st in (None, stamp):
            doc = de.build_contract(d, stamp=st)
            txt = de.body_text(doc) + de.header_text(doc)
            pics = doc.sections[0].footer._element.xpath(".//pic:pic")
            border = doc.sections[0]._sectPr.find("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}pgBorders")
            check(f"قرارداد {typ} {'با مهر' if st else 'بدون مهر'}", "{{" not in txt and "سارا نمونه" in txt and "۱۴۰۵/۰۶/۲۰" in txt
                  and "۱۰۰٬۰۰۰٬۰۰۰" in txt and must in txt and "کد موسسه" in txt and not doc.tables[:-3] and border is not None and bool(pics) == bool(st), txt[:200])

    print()
    if FAILED:
        print("شکست:", FAILED)
        sys.exit(1)
    print("همه‌ی تست‌های مدارک و اسناد موفق بود ✔")


if __name__ == "__main__":
    main()

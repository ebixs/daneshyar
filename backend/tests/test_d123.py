"""
D-123 → D-197: اکسل «سامانه دانشیار» آینه‌ی یک‌طرفه‌ی سامانه است — هر تغییر، کل فایل از نو؛ از اکسل چیزی خوانده نمی‌شود.

    python -m tests.test_d123
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_123_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["EXCEL_WRITEBACK"] = "0"  # بدون نخ پس‌زمینه؛ صف در تست مستقیم اجرا می‌شود
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import openpyxl  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

FAILED = []
XL = TMP / "Mossese" / "_اکسل"
BOOK = XL / "سامانه دانشیار.xlsx"


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:500])
    if not cond:
        FAILED.append(name)


def sheet_rows(name):
    """ردیف‌های داده‌ی یک شیت به شکل dict (سرستون ← مقدار)."""
    wb = openpyxl.load_workbook(BOOK)
    if name not in wb.sheetnames:
        return None
    ws = wb[name]
    head = [c.value for c in ws[1]]
    return [dict(zip(head, [c.value for c in r])) for r in ws.iter_rows(min_row=2)]


def find(name, key, value):
    return next((r for r in (sheet_rows(name) or []) if str(r.get(key)) == value), None)


def main():
    from app import excel_writeback as xw
    from app.database import SessionLocal

    with TestClient(app) as c:
        A = {"Authorization": "Bearer " + c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()["token"]}
        me = c.get("/auth/me", headers=A).json()["id"]
        run = lambda: xw.process(SessionLocal)  # noqa: E731

        # ---- اکسل‌های قدیمی موسسه در «_اکسل» دیگر نه خوانده می‌شوند نه نوشته
        XL.mkdir(parents=True, exist_ok=True)
        old = openpyxl.Workbook()
        old.active.append(["نام و نام خانوادگی", "کد ملی"])
        old.save(XL / "خدمات مشتری قدیمی.xlsx")
        before = (XL / "خدمات مشتری قدیمی.xlsx").read_bytes()

        # ---- ثبت‌نام: پرونده‌ی فعال + کد + دوره‌ی خدمت
        p = c.post("/people", headers=A, json={"first_name": "نیما", "last_name": "اکسل‌نویس", "national_id": "0012345832",
                                                "phone_mobile": "09123334444", "birth_date": "1382/04/05"}).json()
        cid = c.post("/cases", headers=A, json={"person_id": p["id"], "level": "02", "advisor_id": me, "status": "ACTIVE"}).json()["id"]
        code = c.post(f"/cases/{cid}/allocate-code", headers=A, json={"year": 1405, "entry": "01"}).json()["institute_code"]
        c.post(f"/cases/{cid}/service-periods", headers=A, json={"entry_year": 1405, "entry_term": "مهر", "level": "02",
                                                                  "major": "برق", "accepted_university": "صنایع"})
        pending = xw.status(SessionLocal()).get("pending")
        rep = run()
        check("صف پر شد و فایل ساخته شد", pending and rep["processed"] >= 1 and not rep["error"] and BOOK.is_file(), rep)
        wb = openpyxl.load_workbook(BOOK)
        check("شیت‌ها", wb.sheetnames[:3] == ["راهنما", "خدمات", "فارغ‌التحصیل‌ها"]
              and {"کد داوطلبان", "کنسلی و انصراف", "راکد"} <= set(wb.sheetnames), wb.sheetnames)
        s = find("خدمات", "کد ملی", "0012345832")
        check("دانشجو در «خدمات» با مقادیر درست", s and s["اسم"] == "نیما" and s["دانشگاه"] == "صنایع" and s["رشته"] == "برق"
              and s["کد موسسه"] == code and s["مقطع دوره"] == "کاردانی" and s["ورودی"] == "مهر", s)
        check("کد ملی متن است (صفر اول نیفتاد)", isinstance(s["کد ملی"], str))
        a = find("کد داوطلبان", "کد داوطلب", code)
        check("کد در «کد داوطلبان»", a and a["نام و نام خانوادگی"] == "نیما اکسل‌نویس" and a["سال کد"] == "1405", a)
        check("اکسل قدیمی دست نخورد", (XL / "خدمات مشتری قدیمی.xlsx").read_bytes() == before)

        # ---- ویرایش و مدرک
        c.patch(f"/people/{p['id']}", headers=A, json={"phone_mobile": "09125556666"})
        doc = next(d for d in c.get(f"/cases/{cid}/documents", headers=A).json() if d["doc_type"] == "کارت ملی")
        c.post(f"/cases/{cid}/documents/{doc['id']}/upload", headers=A, files={"file": ("k.jpg", b"\xff\xd8k", "image/jpeg")})
        run()
        check("ویرایش تلفن", find("خدمات", "کد ملی", "0012345832")["شماره تماس"] == "09125556666")
        check("کارت ملی «دارد»", find("کد داوطلبان", "کد داوطلب", code)["کارت ملی"] == "دارد")
        check("پشتیبان روزانه", any((XL / "_پشتیبان").iterdir()))

        # ---- سنجش: یک شیت برای هر لیست، با نام همان لیست در سامانه
        per = c.post("/sanjesh/periods", headers=A, json={"title": "سنجش مهر 1405", "season": "مهر"}).json()
        e = c.post(f"/sanjesh/periods/{per['id']}/entries", headers=A, json={"full_name": "سپیده سنجشی", "national_id": "0012345840",
                                                                     "phone": "09127778888", "level": "02", "advisor_id": me,
                                                                     "tracking_no": "999", "majors": ["عمران"]}).json()
        c.post(f"/sanjesh/entries/{e['id']}/result", headers=A, params={"result": "مجاز"})
        run()
        r = find("سنجش مهر 1405", "کد ملی", "0012345840")
        check("داوطلب در شیت همان لیست سنجش", r and r["شماره پیگیری سنجش"] == "999" and r["رشته"] == "عمران" and r["نتیجه"] == "مجاز", r)
        c.patch(f"/sanjesh/periods/{per['id']}", headers=A, json={"title": "سنجش مهر ۱۴۰۵ (اصلاح‌شده)"})
        run()
        wb = openpyxl.load_workbook(BOOK)
        check("تغییر نام لیست ← همان یک شیت با نام تازه (شیت تکراری ساخته نمی‌شود)",
              "سنجش مهر ۱۴۰۵ (اصلاح‌شده)" in wb.sheetnames and "سنجش مهر 1405" not in wb.sheetnames, wb.sheetnames)

        # ---- راکد و برگشت
        w = c.post("/withdrawals", headers=A, data={"kind": "سربازی", "reason": "مشمول سربازی", "case_id": cid, "space": "dormant"}).json()
        run()
        d = find("راکد", "کد ملی", "0012345832")
        check("راکد: از «خدمات» به «راکد» با توضیح", not find("خدمات", "کد ملی", "0012345832") and d
              and d["دلیل / توضیح"] == "مشمول سربازی" and d["کد موسسه"] == code, d)
        c.post(f"/withdrawals/{w['id']}/restore", headers=A, json={"reason": "برگشت", "target": "services", "period_mode": "reopen"})
        run()
        check("برگشت: دوباره در «خدمات»، نه در «راکد»", find("خدمات", "کد ملی", "0012345832") and not find("راکد", "کد ملی", "0012345832"))

        # ---- کنسلی داوطلب سنجش
        c.post("/withdrawals", headers=A, data={"kind": "انصراف", "reason": "انصراف داد", "entry_id": e["id"], "space": "cancel"})
        run()
        cn = find("کنسلی و انصراف", "کد ملی", "0012345840")
        check("کنسلی: از لیست سنجش به «کنسلی و انصراف»", cn and cn["دلیل / توضیح"] == "انصراف داد"
              and not find("سنجش مهر ۱۴۰۵ (اصلاح‌شده)", "کد ملی", "0012345840"), cn)

        # ---- تغییر دستی در اکسل: با بازسازی بعدی پاک می‌شود و به سامانه نمی‌رسد
        wb = openpyxl.load_workbook(BOOK)
        ws = wb["خدمات"]
        col = [x.value for x in ws[1]].index("رشته") + 1
        ws.cell(2, col).value = "دستکاری‌شده"
        wb.save(BOOK)
        c.patch(f"/people/{p['id']}", headers=A, json={"phone_mobile": "09120001111"})
        run()
        sp = c.get(f"/cases/{cid}/service-periods", headers=A).json()
        check("دستکاری اکسل به سامانه نرسید و با بازسازی پاک شد", all(x["major"] == "برق" for x in sp)
              and find("خدمات", "کد ملی", "0012345832")["رشته"] == "برق", sp)

        # ---- فایل باز (قفل): صف می‌ماند
        import app.excel_writeback as mod
        real = mod._save

        def locked(wb):
            raise PermissionError("open in Excel")
        mod._save = locked
        c.patch(f"/people/{p['id']}", headers=A, json={"phone_mobile": "09120002222"})
        rep = run()
        check("فایل باز: خطای روشن و صف می‌ماند", rep["error"] and "باز است" in rep["error"] and xw.status(SessionLocal())["pending"] >= 1, rep)
        mod._save = real
        rep = run()
        check("بعد از بستن فایل نوشته شد", not rep["error"] and find("خدمات", "کد ملی", "0012345832")["شماره تماس"] == "09120002222", rep)

        # ---- حذف کامل
        r = c.delete(f"/people/{p['id']}/purge", headers=A)
        run()
        check("حذف کامل: از همه‌ی شیت‌ها", r.status_code == 200 and not find("خدمات", "کد ملی", "0012345832")
              and not find("کد داوطلبان", "کد داوطلب", code))

        # ---- API بایگانی
        st = c.get("/archive/excel/writeback", headers=A).json()
        check("وضعیت", st["pending"] == 0 and st["files"] and st["files"][0]["name"] == "سامانه دانشیار.xlsx" and not st["error"], st)
        check("دانلود", c.get("/archive/excel/mirror", headers=A).content[:2] == b"PK")
        check("بازسازی دستی", c.post("/archive/excel/writeback", headers=A).json()["sheets"]["خدمات"] == 0)
        check("خواندن از اکسل برداشته شد", c.post("/archive/excel/sync", headers=A, data={"apply": "true"}).status_code == 410)

    print()
    print("همه موفق ✔" if not FAILED else f"✘ {len(FAILED)} شکست")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

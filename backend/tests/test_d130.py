"""
D-130: مدارک خانم‌ها بدون پایان خدمت؛ حذف فایل اشتباه؛ فضای فارغ‌التحصیل‌ها با برگشت به خدمات و مدرک فارغ‌التحصیلی؛
کلیک روی وضعیت ← همان لیست روی همین نفر.

    python -m tests.test_d130
"""
import io
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_130_"))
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
MIL = "پایان خدمت / معافیت"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:400])
    if not cond:
        FAILED.append(name)


def main():
    with TestClient(app) as c:
        A = {"Authorization": "Bearer " + c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()["token"]}
        k1 = c.post("/users", headers=A, json={"full_name": "jazb1", "username": "jazb1", "role": "کارشناس", "password": "secret1"}).json()
        K1 = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "jazb1", "password": "secret1"}).json()["token"]}
        c.post("/universities", headers=A, json={"name": "صنایع", "education_system": "علمی‌کاربردی"})

        def new_case(name, nid, gender=None):
            body = {"first_name": name, "last_name": "تست", "national_id": nid, "phone_mobile": "0912"}
            if gender:
                body["gender"] = gender
            p = c.post("/people", headers=A, json=body).json()
            cid = c.post("/cases", headers=A, json={"person_id": p["id"], "level": "02", "advisor_id": k1["id"], "status": "ACTIVE"}).json()["id"]
            c.post(f"/cases/{cid}/service-periods", headers=A, json={"entry_year": 1405, "entry_term": "مهر", "level": "02",
                                                                      "major": "برق", "accepted_university": "صنایع"})
            c.post(f"/cases/{cid}/allocate-code", headers=A, json={"year": 1405, "entry": "01"})
            c.post(f"/cases/{cid}/create-folder", headers=A)
            return p["id"], cid

        docs = lambda cid, H=A: {d["doc_type"]: d for d in c.get(f"/cases/{cid}/documents", headers=H).json()}  # noqa: E731

        # ---- ۱. خانم‌ها پایان خدمت ندارند
        pw, cw = new_case("زهرا", "0012345911", "زن")
        check("خانم از اول پایان خدمت ندارد", MIL not in docs(cw), list(docs(cw)))
        pm, cm = new_case("علی", "0012345920")  # جنسیت هنوز نامعلوم
        check("جنسیت نامعلوم: پایان خدمت در چک‌لیست", MIL in docs(cm))
        r = c.patch(f"/people/{pm}", headers=K1, json={"gender": "زن"})
        check("جنسیت «زن» ← پایان خدمت از مدارک برداشته شد", r.status_code == 200 and MIL not in docs(cm), r.text)
        check("و در مدارک ناقص هم نیست", all(d["doc_type"] != MIL for d in c.get(f"/cases/{cm}/documents/missing", headers=A).json()))
        c.patch(f"/people/{pm}", headers=K1, json={"gender": "مرد"})
        check("برگشت به «مرد» ← پایان خدمت دوباره «ناقص»", docs(cm).get(MIL, {}).get("status") == "MISSING")

        # ---- ۲. حذف فایل اشتباه
        nc = docs(cm)["کارت ملی"]
        r = c.post(f"/cases/{cm}/documents/{nc['id']}/upload", headers=K1, files={"file": ("x.png", PNG, "image/png")})
        check("کارشناس پرونده مدرک بارگذاری می‌کند", r.status_code == 200 and r.json()["status"] == "UPLOADED", r.text)
        f = c.get(f"/cases/{cm}/files", headers=K1).json()["files"]
        check("فایل در پوشه و اسناد", any("کارت ملی" in x["name"] for x in f))
        r = c.delete(f"/cases/{cm}/documents/{nc['id']}/file", headers=K1)
        check("کارشناس فایل اشتباه مدرک را حذف می‌کند ← مدرک دوباره ناقص", r.status_code == 200 and r.json()["status"] == "MISSING", r.text)
        trash = list((TMP / "Mossese" / "_حذف‌شده").rglob("*کارت ملی*"))
        check("فایل پاک نشد؛ به «_حذف‌شده» رفت", len(trash) == 1, trash)
        c.post(f"/cases/{cm}/documents/{nc['id']}/upload", headers=K1, files={"file": ("x.png", PNG, "image/png")})
        path = next(x["path"] for x in c.get(f"/cases/{cm}/files", headers=K1).json()["files"] if "کارت ملی" in x["name"])
        r = c.delete(f"/cases/{cm}/files", headers=K1, params={"path": path})
        check("حذف از «پوشه و اسناد» مدرک وابسته را هم ناقص می‌کند", r.status_code == 200 and "کارت ملی" in r.json()["documents"]
              and docs(cm)["کارت ملی"]["status"] == "MISSING", r.text)
        k2 = c.post("/users", headers=A, json={"full_name": "jazb2", "username": "jazb2", "role": "کارشناس", "password": "secret1"}).json()
        K2 = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "jazb2", "password": "secret1"}).json()["token"]}
        check("کارشناس دیگر نمی‌تواند حذف کند", c.delete(f"/cases/{cm}/files", headers=K2, params={"path": "x"}).status_code == 403 and k2)

        # ---- ۳. فارغ‌التحصیل‌ها
        r = c.post(f"/cases/{cw}/graduate", headers=A, json={"final": True})
        check("فارغ‌التحصیلی", r.status_code == 200, r.text)
        g = c.get("/graduates", headers=A).json()
        check("فهرست جدای فارغ‌التحصیل‌ها", [x["id"] for x in g] == [cw] and g[0]["graduate_date"], g)
        check("کارشناس فارغ‌التحصیل خودش را می‌بیند (بدون دکمه‌ی برگشت)", [x["id"] for x in c.get("/graduates", headers=K1).json()] == [cw]
              and not c.get("/graduates", headers=K1).json()[0]["can_restore"])
        check("کارشناس دیگر نمی‌بیند", c.get("/graduates", headers=K2).json() == [])
        before = docs(cw)
        r = c.post(f"/cases/{cw}/graduation-certificate", headers=K1, files={"file": ("cert.png", PNG, "image/png")})
        check("کارشناس مدرک فارغ‌التحصیلی بارگذاری می‌کند", r.status_code == 200, r.text)
        after = c.get(f"/cases/{cw}/documents", headers=A).json()
        check("مدرک به‌عنوان آخرین مدرک اضافه شد؛ قبلی‌ها دست نخوردند",
              after[-1]["doc_type"] == "مدرک فارغ‌التحصیلی" and all(after_d == before[after_d["doc_type"]] for after_d in after[:-1]), after[-1])
        c.post(f"/cases/{cw}/graduation-certificate", headers=A, files={"file": ("cert2.png", PNG, "image/png")})
        check("مدرک دوم هم اضافه می‌شود (جایگزین نمی‌شود)", len(c.get("/graduates", headers=A).json()[0]["certificates"]) == 2)
        sc = c.get("/graduates/showcase", headers=A).json()
        check("ویترین: یک کارت برای هر نفر با آخرین مدرک", len(sc) == 1 and sc[0]["is_image"] and sc[0]["case_id"] == cw, sc)
        check("مدرک فارغ‌التحصیلی برای پرونده‌ی فعال نه",
              c.post(f"/cases/{cm}/graduation-certificate", headers=A, files={"file": ("c.png", PNG, "image/png")}).status_code == 409)

        loc = c.get(f"/cases/{cw}/locate", headers=A).json()
        check("کلیک روی وضعیت فارغ‌التحصیل ← /graduates", loc["path"] == "/graduates" and loc["query"]["focus"] == cw, loc)
        check("کارشناس فارغ‌التحصیل را برنمی‌گرداند", c.post(f"/cases/{cw}/ungraduate", headers=K1, json={"reason": "اشتباه"}).status_code == 403)
        check("دلیل لازم است", c.post(f"/cases/{cw}/ungraduate", headers=A, json={"reason": ""}).status_code == 422)
        r = c.post(f"/cases/{cw}/ungraduate", headers=A, json={"reason": "اشتباهی فارغ‌التحصیل شد"})
        case = c.get(f"/cases/{cw}", headers=A).json()
        check("برگشت به لیست خدمات", r.status_code == 200 and case["status"] == "ACTIVE" and c.get("/graduates", headers=A).json() == [], r.text)
        sps = c.get(f"/cases/{cw}/service-periods", headers=A).json()
        check("دوره‌ی خدمت دوباره «خدمات»", sps and sps[-1]["status"] == "خدمات", sps)
        check("مدرک فارغ‌التحصیلی در مدارک پرونده می‌ماند", sum(d["doc_type"] == "مدرک فارغ‌التحصیلی" for d in c.get(f"/cases/{cw}/documents", headers=A).json()) == 2)
        check("دوباره می‌شود فارغ‌التحصیلش کرد", c.post(f"/cases/{cw}/graduate", headers=A, json={"final": True}).status_code == 200)

        # ---- ۴. پیدا کردن جای نفر در لیست
        loc = c.get(f"/cases/{cm}/locate", headers=A).json()
        check("فعال ← /cases", loc["path"] == "/cases" and loc["query"] == {"focus": cm}, loc)
        r = c.get("/cases", headers=A, params={"page_size": 1, "focus": cm}).json()
        check("focus صفحه‌ی همان نفر را برمی‌گرداند", [x["id"] for x in r["items"]] == [cm] and r["page"] >= 1, r.get("page"))
        per = c.post("/sanjesh/periods", headers=A, json={"title": "سنجش مهر ۱۴۰۵", "season": "مهر", "year": 1405}).json()
        ps = c.post("/people", headers=A, json={"first_name": "داوطلب", "last_name": "سنجش", "national_id": "0012345938", "phone_mobile": "0912"}).json()
        cs = c.post("/cases", headers=A, json={"person_id": ps["id"], "level": "02", "advisor_id": k1["id"], "status": "SANJESH"}).json()["id"]
        e = c.post(f"/sanjesh/periods/{per['id']}/entries", headers=A, json={"full_name": "داوطلب سنجش", "national_id": "0012345938", "person_id": ps["id"],
                                                                               "case_id": cs, "phone": "0912", "level": "02", "advisor_id": k1["id"]}).json()
        loc = c.get(f"/cases/{cs}/locate", headers=A).json()
        check("سنجش ← دوره و ردیف همان نفر", loc["path"] == "/sanjesh" and loc["query"] == {"period": per["id"], "focus": e["id"]}, (loc, e))

        # ---- D-131: افزودن نامه‌ی کنسلی/راکد بعد از ثبت (فقط مدیر و دسترسی کل)
        _, cx = new_case("کنسلی", "0012345946", "مرد")
        w = c.post("/withdrawals", headers=A, data={"kind": "کنسلی", "reason": "انصراف از ادامه", "case_id": cx, "space": "cancel"}).json()
        check("کنسلی بدون نامه ثبت شد", w.get("status") == "APPROVED" and not w.get("has_letter"), w)
        PDF = b"%PDF-1.4 test"
        r = c.post(f"/withdrawals/{w['id']}/letter", headers=K1, files={"file": ("n.pdf", PDF, "application/pdf")})
        check("کارشناس نامه اضافه نمی‌کند", r.status_code == 403, r.text)
        r = c.post(f"/withdrawals/{w['id']}/letter", headers=A, files={"file": ("n.pdf", PDF, "application/pdf")})
        check("مدیر بعداً نامه اضافه می‌کند", r.status_code == 200 and r.json()["has_letter"], r.text)
        check("نامه باز می‌شود", c.get(f"/withdrawals/{w['id']}/letter", headers=A).content == PDF)
        folder = c.get(f"/cases/{cx}", headers=A).json()["folder_path"]
        check("یک نسخه در پوشه‌ی فسخ قرارداد پرونده", any(Path(folder).rglob("*نامه*.pdf")), folder)
        check("فایل غیرمجاز رد می‌شود", c.post(f"/withdrawals/{w['id']}/letter", headers=A, files={"file": ("x.exe", b"MZ", "application/octet-stream")}).status_code == 422)
        _, cd = new_case("راکد", "0012345954", "مرد")
        wd = c.post("/withdrawals", headers=A, data={"kind": "سربازی", "reason": "مشمول سربازی", "case_id": cd, "space": "dormant"}).json()
        r = c.post(f"/withdrawals/{wd['id']}/letter", headers=A, files={"file": ("n.jpg", PNG, "image/jpeg")})
        check("راکد هم نامه می‌گیرد", r.status_code == 200 and r.json()["has_letter"], r.text)

        # ---- D-132: ویرایش دوره‌ی خدمت فقط مدیر و دسترسی کل (همه‌ی ستون‌ها حتی وضعیت)
        _, cp = new_case("دوره", "0012345962", "مرد")
        sp = c.get(f"/cases/{cp}/service-periods", headers=A).json()[-1]
        r = c.patch(f"/cases/{cp}/service-periods/{sp['id']}", headers=K1, json={"major": "عمران"})
        check("کارشناس دوره‌ی خدمت را ویرایش نمی‌کند", r.status_code == 403, r.text)
        r = c.patch(f"/cases/{cp}/service-periods/{sp['id']}", headers=A, json={"major": "عمران", "entry_year": 1404, "entry_term": "بهمن",
                                                                                "university_student_id": "998877"})
        check("مدیر رشته/ورودی/ش. دانشجویی را اصلاح می‌کند", r.status_code == 200 and r.json()["major"] == "عمران"
              and r.json()["entry_term"] == "بهمن" and r.json()["university_student_id"] == "998877", r.text)
        c.post("/users", headers=A, json={"full_name": "مدیر تست", "username": "mgr130", "role": "مدیر", "password": "secret1"})
        M = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "mgr130", "password": "secret1"}).json()["token"]}
        r = c.patch(f"/cases/{cp}/service-periods/{sp['id']}", headers=M, json={"status": "انصراف"})
        check("انصراف از این‌جا نه (از کنسلی) — برای مدیر؛ D-161: دسترسی کل آزاد است", r.status_code == 409, r.text)
        r = c.patch(f"/cases/{cp}/service-periods/{sp['id']}", headers=A, json={"status": "فارغ‌التحصیل"})
        check("وضعیت «فارغ‌التحصیل» ← پرونده فارغ‌التحصیل", r.status_code == 200 and r.json()["status"] == "فارغ‌التحصیل"
              and c.get(f"/cases/{cp}", headers=A).json()["status"] == "GRADUATED", r.text)
        r = c.patch(f"/cases/{cp}/service-periods/{sp['id']}", headers=A, json={"status": "خدمات", "status_reason": "اشتباه بود"})
        check("وضعیت «خدمات» ← پرونده به خدمات برمی‌گردد", r.status_code == 200 and r.json()["status"] == "خدمات"
              and c.get(f"/cases/{cp}", headers=A).json()["status"] == "ACTIVE", r.text)

        # ---- D-133: توضیح (ابر) در لیست پرونده‌ها
        r = c.put(f"/cases/{cp}/note", headers=K1, json={"note": "سرباز است؛ به شرط ارائه‌ی معافیت"})
        check("کارشناس همان پرونده توضیح می‌نویسد", r.status_code == 200 and r.json()["note_by"] == "jazb1" and r.json()["can_edit"], r.text)
        check("کارشناس دیگر نمی‌نویسد", c.put(f"/cases/{cp}/note", headers=K2, json={"note": "x"}).status_code == 403)
        lst = c.get("/cases", headers=A, params={"status": "ACTIVE", "page_size": 200}).json()["items"]
        it = next(x for x in lst if x["id"] == cp)
        check("توضیح در لیست پرونده‌ها می‌آید", it["note"].startswith("سرباز") and it["can_edit"], it.get("note"))
        check("جستجو در توضیح هم پیدا می‌کند", [x["id"] for x in c.get("/cases", headers=A, params={"q": "معافیت"}).json()["items"]] == [cp])
        check("پروفایل هم توضیح را دارد", c.get(f"/cases/{cp}", headers=A).json()["note"].startswith("سرباز"))
        r = c.put(f"/cases/{cp}/note", headers=A, json={"note": "  "})
        check("پاک کردن توضیح", r.status_code == 200 and r.json()["note"] is None and r.json()["note_by"] is None, r.text)

        # ---- D-134: عکس نامه کنار ابر
        r = c.post(f"/cases/{cp}/letters", headers=K1, files={"file": ("letter.jpg", PNG, "image/jpeg")})
        check("کارشناس عکس نامه اضافه می‌کند", r.status_code == 200 and r.json()["is_image"], r.text)
        c.post(f"/cases/{cp}/letters", headers=A, files={"file": ("l2.pdf", b"%PDF-1.4", "application/pdf")})
        check("تعداد نامه‌ها در لیست", next(x for x in c.get("/cases", headers=A, params={"page_size": 200, "status": ""}).json()["items"] if x["id"] == cp)["letters"] == 2)
        ls = c.get(f"/cases/{cp}/letters", headers=K2)
        check("کارشناس دیگر نامه را نمی‌بیند (پرونده‌ی خودش نیست)", ls.status_code == 403, ls.status_code)
        ls = c.get(f"/cases/{cp}/letters", headers=A).json()
        check("نامه‌ها در مدارک پرونده هم هستند", sum(d["doc_type"] == "نامه" for d in c.get(f"/cases/{cp}/documents", headers=A).json()) == 2)
        check("کارشناس دیگر نامه اضافه نمی‌کند", c.post(f"/cases/{cp}/letters", headers=K2, files={"file": ("x.jpg", PNG, "image/jpeg")}).status_code == 403)
        r = c.delete(f"/cases/{cp}/letters/{ls[0]['id']}", headers=K1)
        check("حذف نامه (به _حذف‌شده)", r.status_code == 200 and len(c.get(f"/cases/{cp}/letters", headers=A).json()) == 1, r.text)
        d2 = ls[1]["id"]
        r = c.delete(f"/cases/{cp}/documents/{d2}/file", headers=A)
        check("حذف از تب مدارک: ردیف خالی «نامه» نمی‌ماند", r.status_code == 200 and not any(d["doc_type"] == "نامه" for d in c.get(f"/cases/{cp}/documents", headers=A).json()), r.text)

        # ---- D-135: اصلاح مقطع اشتباه (کاردانی ← کاردانی،کارشناسی ۰۵) توسط مدیر
        pl = c.post("/people", headers=A, json={"first_name": "مهدی", "last_name": "مقطع", "national_id": "0012345970", "phone_mobile": "0912"}).json()
        cl = c.post("/cases", headers=A, json={"person_id": pl["id"], "level": "02", "advisor_id": k1["id"], "status": "ACTIVE"}).json()["id"]
        c.post(f"/cases/{cl}/service-periods", headers=A, json={"entry_year": 1404, "entry_term": "مهر", "level": "02", "major": "کامپیوتر", "accepted_university": "صنایع"})
        spl = c.get(f"/cases/{cl}/service-periods", headers=A).json()[-1]
        r = c.patch(f"/cases/{cl}/service-periods/{spl['id']}", headers=A, json={"level": "05"})
        check("مدیر کاردانی را به ۰۵ اصلاح می‌کند (پرونده ۰۵، دوره مرحله‌ی کاردانی)", r.status_code == 200 and r.json()["level"] == "02"
              and c.get(f"/cases/{cl}", headers=A).json()["level"] == "05", r.text)
        r = c.patch(f"/cases/{cl}/service-periods/{spl['id']}", headers=A, json={"level": "03"})
        check("پرونده‌ی ۰۵: مرحله‌ی کارشناسی هم مجاز", r.status_code == 200 and r.json()["level"] == "03" and c.get(f"/cases/{cl}", headers=A).json()["level"] == "05", r.text)
        r = c.patch(f"/cases/{cp}/service-periods/{c.get(f'/cases/{cp}/service-periods', headers=A).json()[-1]['id']}", headers=M, json={"level": "03"})
        check("پرونده‌ی کددار: اول کد اصلاح شود (مدیر)", r.status_code == 409 and "کد موسسه" in r.text, r.text)
        r = c.patch(f"/cases/{cp}/service-periods/{c.get(f'/cases/{cp}/service-periods', headers=A).json()[-1]['id']}", headers=A, json={"level": "03"})
        check("D-161: دسترسی کل مقطع را حتی با کد ناهمخوان اصلاح می‌کند", r.status_code == 200, r.text)

    print("\n" + ("همه موفق ✔" if not FAILED else f"✘ {len(FAILED)} ناموفق: {FAILED}"))
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

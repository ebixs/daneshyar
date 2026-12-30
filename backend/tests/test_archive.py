"""
تست بایگانی و داده‌های قبلی (D-91): مرور/بارگذاری، اتصال پوشه‌های قدیمی، همگام‌سازی اکسل اصلاح‌شده.

اجرا (از پوشه‌ی backend):
    python -m tests.test_archive
"""
import io
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_arch_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import openpyxl  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from tests.test_reports import fake_codes, fake_khadamat  # noqa: E402

FAILED = []
ROOT = TMP / "Mossese"


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:400])
    if not cond:
        FAILED.append(name)


def main():
    with TestClient(app) as c:
        s = c.post("/auth/setup", json={"full_name": "مدیر سامانه", "username": "admin", "password": "secret1"}).json()
        c.headers["Authorization"] = "Bearer " + s["token"]
        r = c.get("/archive")
        check("مرور ریشه‌ی بایگانی", r.status_code == 200 and r.json()["path"] == "", r.text)
        check("بیرون از بایگانی ممنوع", c.get("/archive", params={"path": "../.."}).status_code == 400)
        check("ساخت پوشه", c.post("/archive/folder", data={"path": "", "name": "قدیمی ۱۴۰۳"}).status_code == 200)
        r = c.post("/archive/upload", data={"path": "قدیمی ۱۴۰۳"}, files=[("files", ("قرارداد.pdf", b"%PDF old", "application/pdf")), ("files", ("قرارداد.pdf", b"%PDF 2", "application/pdf"))])
        check("بارگذاری دو فایل هم‌نام", r.status_code == 200 and r.json()["saved"][1].endswith("قرارداد (2).pdf"), r.text)
        check("دانلود از بایگانی", c.get("/archive/file", params={"path": "قدیمی ۱۴۰۳/قرارداد.pdf"}).content == b"%PDF old")

        # D-197: داده‌ی اولیه از اکسل‌های قدیمی موسسه (فقط ابزار ورود؛ دیگر از سامانه دکمه‌ی «همگام‌سازی از اکسل» ندارد)
        xdir = ROOT / "_اکسل"; xdir.mkdir(parents=True, exist_ok=True)
        (xdir / "خدمات.xlsx").write_bytes(fake_khadamat()); (xdir / "بایگانی.xlsx").write_bytes(fake_codes())
        from app import importer
        from app.database import SessionLocal
        db = SessionLocal()
        rep = importer.run_import(db, [xdir / "خدمات.xlsx", xdir / "بایگانی.xlsx"], True, True)
        db.commit(); db.close()
        check("ورود داده‌ی اولیه از اکسل", rep["counts"].get("شخص جدید") == 5, rep["counts"])  # D-153
        check("همگام‌سازی از اکسل برداشته شد (اکسل فقط خروجی)", c.post("/archive/excel/sync", data={"apply": "true"}).status_code == 410)
        ali = next(i for i in c.get("/cases", params={"q": "علی تستی"}).json()["items"])

        # پوشه‌ی قدیمی با کد روی دیسک → اتصال خودکار
        old = ROOT / "1403" / "کاردانی 02" / "علی تستی 14030202001"
        (old / "مدارک دانشجو").mkdir(parents=True)
        (old / "مدارک دانشجو" / "کارت ملی.jpg").write_bytes(b"jpg")
        dup = ROOT / "1403" / "فارغ التحصیل ها" / "علی تستی 14030202001"; dup.mkdir(parents=True)  # نباید حساب شود
        r = c.post("/archive/link-folders", data={"apply": "false"})
        check("پیش‌نمایش اتصال پوشه", len(r.json()["linked"]) == 1 and not r.json()["ambiguous"], r.json())
        r = c.post("/archive/link-folders", data={"apply": "true"})
        files = c.get(f"/cases/{ali['id']}/files").json()
        check("پوشه‌ی قدیمی وصل شد و فایل‌هایش دیده می‌شود", files["exists"] and any(f["name"] == "کارت ملی.jpg" for f in files["files"]), files)
        br = c.get("/archive", params={"path": "1403/کاردانی 02"}).json()
        check("پوشه‌ی متصل در مرورگر بایگانی نشان پرونده دارد", br["items"][0]["case_id"] == ali["id"], br)

        # D-92: پوشه برای همه (با کد، بدون کد، کدهای بایگانی بی‌پرونده) + شناسایی مدارک گذاشته‌شده
        r = c.post("/archive/create-folders", data={"apply": "false"}).json()
        check("پیش‌نمایش ساخت پوشه‌ها", r["created_with_code"] >= 1 and r["created_without_code"] >= 1 and r["archive_only"] == 1 and not r["applied"], r)
        r = c.post("/archive/create-folders", data={"apply": "true"}).json()
        r2 = c.post("/archive/create-folders", data={"apply": "false"}).json()
        check("ساخت پوشه‌ها و اجرای دوباره چیزی نمی‌سازد", r["applied"] and r2["created_with_code"] + r2["created_without_code"] + r2["archive_only"] == 0, r2)
        kian = next(i for i in c.get("/cases", params={"q": "کیان", "status": "SANJESH"}).json()["items"])
        kc = c.get(f"/cases/{kian['id']}").json()
        check("پوشه‌ی کددار در سال/مقطع", Path(kc["folder_path"]).as_posix().endswith("1405/کاردانی 02/کیان کددار 14050102005"), kc["folder_path"])
        mar = c.get("/cases", params={"q": "مریم", "status": "GRADUATED"}).json()["items"][0]
        mf = Path(c.get(f"/cases/{mar['id']}").json()["folder_path"])
        check("پوشه‌ی بدون کد با کد ملی", mf.name == "مریم نمونه (کد ملی 0012345679)" and (mf / "مدارک دانشجو").is_dir(), mf)
        check("پوشه‌ی کد بایگانیِ بی‌پرونده", (ROOT / "1403" / "کارشناسی 03" / "ناشناس محض 14030103002").is_dir())
        (mf / "مدارک دانشجو" / "كارت_ملي پشت.jpg").write_bytes(b"jpg")
        (mf / "مدارک دانشجو" / "ریزنمرات.pdf").write_bytes(b"%PDF")
        (mf / "قرارداد" / "قرارداد قدیمی.pdf").write_bytes(b"%PDF")
        r = c.post("/archive/scan-documents", data={"apply": "true"}).json()
        st = {d["doc_type"]: d["status"] for d in c.get(f"/cases/{mar['id']}/documents").json()}
        check("مدارک گذاشته‌شده شناسایی شد", r["found"] >= 2 and st["کارت ملی"] == "UPLOADED" and st["ریز نمرات"] == "UPLOADED" and st["شناسنامه"] == "MISSING", (r, st))

        from app.config import SETTINGS_DIR
        SETTINGS_DIR.mkdir(parents=True, exist_ok=True); (SETTINGS_DIR / "x.png").write_bytes(b"png")
        check("پوشه‌ی تنظیمات (مهر) در بایگانی پنهان است", all(i["name"] != SETTINGS_DIR.name for i in c.get("/archive").json()["items"]))
        check("فایل مهر از راه بایگانی دانلود نمی‌شود", c.get("/archive/file", params={"path": f"{SETTINGS_DIR.name}/x.png"}).status_code == 403)
        z = c.post("/users", json={"full_name": "ک", "username": "kk", "role": "کارشناس", "password": "secret1"}).json()
        tok = c.post("/auth/login", json={"username": "kk", "password": "secret1"}).json()["token"]
        check("کارشناس بایگانی کل را نمی‌بیند", c.get("/archive", headers={"Authorization": "Bearer " + tok}).status_code == 403)

    print()
    if FAILED:
        print("شکست:", FAILED)
        sys.exit(1)
    print("همه‌ی تست‌های بایگانی و داده‌ی قبلی موفق بود ✔")


if __name__ == "__main__":
    main()

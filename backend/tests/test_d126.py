"""
D-126: پشتیبان خودکار روزانه (ساعت ۱۶) در «last back up»: کپی دیتابیس + آینه‌ی بایگانی، فقط فایل‌های تازه.

    python -m tests.test_d126
"""
import os
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_126_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["AUTO_BACKUP"] = "0"  # بدون نخ زمان‌بندی در تست
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:400])
    if not cond:
        FAILED.append(name)


def main():
    from app import auto_backup as ab

    with TestClient(app) as c:
        A = {"Authorization": "Bearer " + c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()["token"]}
        c.post("/users", headers=A, json={"full_name": "k1", "username": "k1", "role": "کارشناس", "password": "secret1"})
        K = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "k1", "password": "secret1"}).json()["token"]}
        root = TMP / "Mossese"
        (root / "1405" / "کاردانی" / "علی 14050102001").mkdir(parents=True)
        (root / "1405" / "کاردانی" / "علی 14050102001" / "کارت ملی.jpg").write_bytes(b"\xff\xd8a")
        (root / "_اکسل").mkdir(parents=True, exist_ok=True)
        (root / "_اکسل" / "x.xlsx").write_bytes(b"PK")
        (root / "_اکسل" / "~$x.xlsx").write_bytes(b"lock")
        st = c.get("/admin/backup/auto", headers=A).json()
        check("پوشه «last back up» کنار بایگانی", Path(st["folder"]) == TMP / "last back up" and st["hour"] == 16 and st["last"] is None, st)
        check("فقط دسترسی کل", c.get("/admin/backup/auto", headers=K).status_code == 403)

        rep = ab.run_backup("تست")
        dest = TMP / "last back up"
        dbs = list((dest / "دیتابیس").glob("daneshyar *.db"))
        check("کپی دیتابیس سالم", rep["ok"] and len(dbs) == 1
              and sqlite3.connect(dbs[0]).execute("select count(*) from users").fetchone()[0] == 2, rep)
        check("آینه‌ی بایگانی", (dest / "Mossese" / "1405" / "کاردانی" / "علی 14050102001" / "کارت ملی.jpg").read_bytes() == b"\xff\xd8a"
              and (dest / "Mossese" / "_اکسل" / "x.xlsx").is_file() and not (dest / "Mossese" / "_اکسل" / "~$x.xlsx").exists())
        check("گزارش پشتیبان", "موفق" in (dest / "گزارش پشتیبان.txt").read_text(encoding="utf-8"))

        rep2 = ab.run_backup("تست")
        check("بار دوم فقط فایل‌های تازه (این‌جا: هیچ، جز وضعیت)", rep2["ok"] and rep2["copied"] <= 1 and rep2["unchanged"] >= 2, rep2)
        (root / "1405" / "کاردانی" / "علی 14050102001" / "کارت ملی.jpg").unlink()
        time.sleep(0.1)
        ab.run_backup("تست")
        check("فایلِ پاک‌شده از بایگانی در پشتیبان می‌ماند", (dest / "Mossese" / "1405" / "کاردانی" / "علی 14050102001" / "کارت ملی.jpg").is_file())
        st = c.get("/admin/backup/auto", headers=A).json()
        check("وضعیت: آخرین پشتیبان موفق و نوبت بعد فردا ۱۶", st["last"]["ok"] and st["last_ok"] and st["next"].endswith("16:00:00+03:30"), st)
        r = c.post("/admin/backup/auto", headers=A)
        time.sleep(1.5)
        check("دکمه‌ی «همین حالا»", r.status_code == 200 and c.get("/admin/backup/auto", headers=A).json()["last"]["reason"] == "دستی")

    print("\n" + ("همه موفق ✔" if not FAILED else f"✘ {len(FAILED)} ناموفق: {FAILED}"))
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

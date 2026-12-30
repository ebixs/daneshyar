"""
D-203: تخفیف مدیریت می‌تواند برابر مبلغ کل باشد (قرارداد رایگان)؛ بیشتر از کل نه. دیتابیسِ قدیمی که قید
discount < total_amount دارد هنگام شروع بازسازی می‌شود بی آن‌که داده یا ارجاع اقساط به قرارداد خراب شود.

    python -m tests.test_d203
"""
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_203_"))
DB = TMP / "test.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["EXCEL_WRITEBACK"] = "0"
os.environ["AUTO_BACKUP"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.database import relax_contract_discount  # noqa: E402
from app.main import app  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:400])
    if not cond:
        FAILED.append(name)


def contract(c, cid, total, discount, prepay=0, **kw):
    return c.post(f"/cases/{cid}/contracts", json={"contract_type": "دانشگاهی", "contract_date": "1405/07/01",
                                                   "total_amount": total, "discount": discount, "prepay_amount": prepay,
                                                   "normal_installment": 10_000_000, "installment_day": 5, **kw})


def main():
    with TestClient(app) as c:
        s = c.post("/auth/setup", json={"full_name": "مدیر", "username": "admin", "password": "secret1"}).json()
        c.headers["Authorization"] = "Bearer " + s["token"]
        p = c.post("/people", json={"first_name": "سارا", "last_name": "نمونه", "national_id": "0012345678", "gender": "زن"}).json()
        cid = c.post("/cases", json={"person_id": p["id"], "level": "05", "education_system": "علمی‌کاربردی",
                                     "advisor_id": s["user"]["id"], "status": "ACTIVE"}).json()["id"]
        c.post(f"/cases/{cid}/allocate-code", json={"year": 1405, "entry": "01"})

        r = c.post("/installments/preview", json={"contract_type": "دانشگاهی", "contract_date": "1405/07/01",
                                                  "total_amount": 200_000_000, "discount": 200_000_000, "prepay_amount": 0})
        check("پیش‌نمایش: تخفیف = کل، بدون قسط", r.status_code == 200 and r.json()["remaining"] == 0 and r.json()["count"] == 0, r.text)
        r = contract(c, cid, 200_000_000, 200_000_000)
        check("ثبت قرارداد با تخفیف = کل", r.status_code in (200, 201) and r.json()["discount"] == 200_000_000, r.text)
        k = r.json()
        r = c.post(f"/cases/{cid}/generate/contract/{k['id']}", json={"major": "حسابداری"})
        check("فایل قرارداد ساخته می‌شود", r.status_code == 200, r.text)
        r = contract(c, cid, 200_000_000, 200_000_001)
        check("تخفیف بیشتر از کل رد می‌شود", r.status_code == 422, r.status_code)

    # دیتابیس قدیمی با قید قبلی
    db = sqlite3.connect(DB)
    sql = db.execute("SELECT sql FROM sqlite_master WHERE name='contracts'").fetchone()[0]
    db.execute("PRAGMA legacy_alter_table=ON")
    db.execute("ALTER TABLE contracts RENAME TO x_contracts")
    db.execute(sql.replace("discount <= total_amount", "discount < total_amount"))
    db.execute("INSERT INTO contracts SELECT * FROM x_contracts WHERE discount < total_amount")
    db.execute("DROP TABLE x_contracts")
    db.commit()
    before = db.execute("SELECT count(*) FROM payment_plan_rows").fetchone()[0]
    db.close()
    check("قید قدیمی بازسازی شد", relax_contract_discount() is True)
    check("بار دوم کاری نمی‌کند", relax_contract_discount() is False)
    db = sqlite3.connect(DB)
    check("قید تازه <=", "discount <= total_amount" in db.execute("SELECT sql FROM sqlite_master WHERE name='contracts'").fetchone()[0])
    check("ارجاع اقساط هنوز به contracts", all("REFERENCES contracts" in s for (s,) in
                                               db.execute("SELECT sql FROM sqlite_master WHERE name='payment_plan_rows'")))
    check("اقساط دست نخورده", db.execute("SELECT count(*) FROM payment_plan_rows").fetchone()[0] == before)
    check("هیچ جدول موقتی نمانده", not db.execute("SELECT name FROM sqlite_master WHERE instr(sql,'_old_')>0").fetchall())
    db.execute("INSERT INTO contracts (case_id, contract_type, contract_no, contract_date, total_amount, discount, prepay_amount)"
               " VALUES (1, 'دانشگاهی', 'x', '1405/07/01', 100, 100, 0)")
    db.commit()
    check("بعد از بازسازی تخفیف = کل در دیتابیس مجاز", True)
    db.close()

    print("\nنتیجه:", "همه درست" if not FAILED else f"{len(FAILED)} خطا: {FAILED}")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

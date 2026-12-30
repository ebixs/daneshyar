"""
D-213: «انتشار بدهی کل» — اکسل کلی حسابداری جدا از وصول؛ اتصال با کد موسسه، کد قبلی یا نام یکتا؛
هر آپلود مرجع قبلی را جایگزین می‌کند؛ بدهی پرونده برای همه‌ی کارکنان، آپلود فقط مالی/مدیر/دسترسی کل. داده‌ها ساختگی است.

    python -m tests.test_d213
"""
import io
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_213_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["EXCEL_WRITEBACK"] = "0"
os.environ["AUTO_BACKUP"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import Workbook  # noqa: E402

from app import models  # noqa: E402
from app.main import app  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:500])
    if not cond:
        FAILED.append(name)


def xlsx(rows, title_row=True):
    wb = Workbook()
    ws = wb.active
    if title_row:
        ws.append(["گزارش اقساط مانده"])
    ws.append(["ردیف", "بانک و شعبه", "تاریخ سررسید", "مبلغ", "معین", "تفصیلی"])
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def up(c, data, headers, name="بدهی.xlsx"):
    return c.post("/debt/upload", headers=headers,
                  files={"file": (name, data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})


def main():
    with TestClient(app) as c:
        s = c.post("/auth/setup", json={"full_name": "مالک", "username": "admin", "password": "secret1"}).json()
        c.headers["Authorization"] = "Bearer " + s["token"]
        c.post("/users", json={"full_name": "حسابدار", "username": "fin", "role": "مالی", "password": "secret1"})
        c.post("/users", json={"full_name": "کارشناس", "username": "k", "role": "کارشناس", "password": "secret1"})
        tok = lambda u: {"Authorization": "Bearer " + c.post("/auth/login", json={"username": u, "password": "secret1"}).json()["token"]}
        F, K = tok("fin"), tok("k")

        from app.database import SessionLocal
        with SessionLocal() as db:
            admin_id = db.query(models.User).filter_by(username="admin").one().id
            ids = {}
            for key, fn, ln, nid, code, prev in [("a", "علی", "آزمون", "0012345678", "14040205082", None),
                                                 ("b", "کیان", "صادقی پور", "0012345679", None, None),
                                                 ("c", "رضا", "قدیمی", "0012345680", "14050103099", ["14040103011"])]:
                p = models.Person(first_name=fn, last_name=ln, national_id=nid)
                db.add(p)
                db.flush()
                cs = models.Case(person_id=p.id, level="03", advisor_id=admin_id, institute_code=code, previous_codes=prev)
                db.add(cs)
                db.flush()
                ids[key] = cs.id
            db.commit()

        check("قبل از آپلود: بدهی در دسترس نیست", c.get(f"/debt/cases/{ids['a']}", headers=K).json() == {"available": False})
        rows = [
            [1, "(912) 944-9683", "1402/02/15", 30_000_000, "کارداني", "علي آزمون 14040205082"],
            [2, "(912) 944-9683", "1499/10/09", "20,000,000 ریال", "کارداني", "علي آزمون 14040205082"],
            [3, "", "1405/1/5", 50_000_000, "کارداني و کارشناسي 140", "کیان صادقي پور"],
            [4, "", "1405/03/01", 40_000_000, "کارشناسي", "رضا قديمي -14040103011N"],
            [5, "", "1405/03/01", 10_000_000, "کارشناسي", "ناشناس بی‌کد 1404013018"],
            [6, "", "", 10_000_000, "کارشناسي", "بی‌تاریخ"],
        ]
        check("کارشناس آپلود نمی‌کند", up(c, xlsx(rows), K).status_code == 403)
        check("فایل غیر اکسل ← ۴۲۲", c.post("/debt/upload", headers=F, files={"file": ("a.pdf", b"x", "application/pdf")}).status_code == 422)
        check("اکسل بی‌سرستون ← ۴۲۲", up(c, xlsx([], title_row=False)[:0] or b"PK", F).status_code == 422)
        r = up(c, xlsx(rows), F)
        j = r.json()
        check("آپلود مالی", r.status_code == 200 and j["upload"]["rows"] == 5 and j["bad_rows"] == 1, r.text)
        check("۳ نفر وصل، ۱ نفر وصل‌نشده", j["matched_people"] == 3 and [x["name"] for x in j["unmatched"]] == ["ناشناس بی‌کد 1404013018"], j)

        a = c.get(f"/debt/cases/{ids['a']}", headers=K).json()
        check("کارشناس بدهی پرونده را می‌بیند (کد فعلی)", a["available"] and a["count"] == 2 and a["total"] == 50_000_000, a)
        check("اقساط به ترتیب تاریخ، گذشته/آینده", [x["due_date"] for x in a["items"]] == ["1402/02/15", "1499/10/09"]
              and a["items"][0]["overdue"] and not a["items"][1]["overdue"] and a["overdue_total"] == 30_000_000, a["items"])
        b = c.get(f"/debt/cases/{ids['b']}", headers=K).json()
        check("بی‌کد ← با نام یکتا (ي/ی یکسان)", b["count"] == 1 and b["items"][0]["due_date"] == "1405/01/05", b)
        cc = c.get(f"/debt/cases/{ids['c']}", headers=K).json()
        check("کد قبلی پرونده", cc["count"] == 1 and cc["total"] == 40_000_000, cc)

        r = up(c, xlsx([[9, "", "1406/01/01", 15_000_000, "کارداني", "علي آزمون 14040205082"]]), F, "تازه.xlsx")
        check("آپلود تازه جایگزین می‌شود", r.status_code == 200 and r.json()["upload"]["file_name"] == "تازه.xlsx" and r.json()["upload"]["rows"] == 1, r.text)
        a = c.get(f"/debt/cases/{ids['a']}", headers=K).json()
        check("بدهی بروز شد (قبلی پاک)", a["count"] == 1 and a["total"] == 15_000_000, a)
        check("پرونده‌ی دیگر دیگر بدهی ندارد", c.get(f"/debt/cases/{ids['b']}", headers=K).json()["count"] == 0)
        with SessionLocal() as db:
            check("فقط یک مرجع در دیتابیس", db.query(models.DebtUpload).count() == 1 and db.query(models.DebtItem).count() == 1)
            check("به وصول دست نخورد", db.query(models.WosoolRun).count() == 0 and db.query(models.WosoolPerson).count() == 0)
        check("وضعیت فقط برای مالی", c.get("/debt/status", headers=K).status_code == 403 and c.get("/debt/status", headers=F).status_code == 200)
        h = c.get("/audit", params={"action": "DEBT_BOARD_UPLOADED"})
        check("آپلود در گزارش فعالیت", h.status_code == 200 and "DEBT_BOARD_UPLOADED" in h.text, h.status_code)

    print("\nنتیجه:", "همه درست" if not FAILED else f"{len(FAILED)} خطا: {FAILED}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())

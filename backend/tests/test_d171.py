"""
D-171: وصول مطالبات — جست‌وجوی نفر، بدهی، کارشناس، قرمز/نمایندگی، توضیح و حافظه‌ی کارشناس بین پردازش‌ها.
منطق موتور دست نمی‌خورد؛ داده‌ها ساختگی است.

    python -m tests.test_d171
"""
import os
import sys
import tempfile
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_171_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["EXCEL_WRITEBACK"] = "0"
os.environ["AUTO_BACKUP"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import Workbook, load_workbook  # noqa: E402
from openpyxl.worksheet.table import Table  # noqa: E402

from app import wosool_people as wp  # noqa: E402
from app.main import app  # noqa: E402

FAILED = []
COLS = ["term", "telephone", "date", "price_of_mounth", "state", "name_family", "status", "coach", "counter"]
A, R, S, N = "علی آزمون 14040103001", "رضا قرمز 14040103002", "سارا نماینده 14040103003", "نیما تازه 14050103004"


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:500])
    if not cond:
        FAILED.append(name)


def row(term, name, date="1405/09/05", status=None, coach=None):
    return [term, 9120000000 + term, date, 40_000_000, "کارشناسی", name, status, coach, None]


def make_input(path, ebi_rows, ahmadi_rows):
    wb = Workbook()
    ws = wb.active
    ws.title = "main_sheet_ebi"
    ws.append(COLS)
    for r in ebi_rows:
        ws.append(r)
    ws.add_table(Table(displayName="tbl_ebi", ref=f"A1:I{max(len(ebi_rows), 1) + 1}"))
    wa = wb.create_sheet("main_sheet_ahmadi")
    wa.append(COLS)
    for r in ahmadi_rows:
        wa.append(r[:5] + [r[5], None, None, None])
    wb.save(path)


def from_output(out_path, dest, ahmadi_rows):
    """پردازش بعدی: همان آخرین خروجی با شیت احمدیِ تازه (کاری که حسابداری می‌کند)."""
    wb = load_workbook(out_path)
    del wb["main_sheet_ahmadi"]
    wa = wb.create_sheet("main_sheet_ahmadi", 1)
    wa.append(COLS)
    for r in ahmadi_rows:
        wa.append(r[:5] + [r[5], None, None, None])
    wb.save(dest)


def ebi_of(path):
    wb = load_workbook(path, read_only=True)
    rows = list(wb["main_sheet_ebi"].iter_rows(values_only=True))
    hi = next(i for i, r in enumerate(rows) if r and "term" in r)
    h = list(rows[hi])
    wb.close()  # فایلِ باز در ویندوز جایگزین نمی‌شود
    return {int(r[0]): dict(zip(h, r)) for r in rows[hi + 1:] if r and r[0]}


def upload(c, path):
    with open(path, "rb") as f:
        return c.post("/wosool/runs", files={"file": (Path(path).name, f.read(),
                                                      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})


def wait_sync(c):
    for _ in range(120):
        s = c.get("/wosool/people/sync").json()
        if s["state"] in ("idle", "error"):
            return s
        time.sleep(0.5)
    return s


def main():
    with TestClient(app) as c:
        s = c.post("/auth/setup", json={"full_name": "مالک", "username": "admin", "password": "secret1"}).json()
        c.headers["Authorization"] = "Bearer " + s["token"]
        c.post("/users", json={"full_name": "حسابدار", "username": "fin", "role": "مالی", "password": "secret1"})
        c.post("/users", json={"full_name": "کارشناس", "username": "k", "role": "کارشناس", "password": "secret1"})
        F = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "fin", "password": "secret1"}).json()["token"]}
        K = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "k", "password": "secret1"}).json()["token"]}

        # ---- پردازش ۱: علی (کارشناس ۴)، رضا قرمز، سارا سیرجان؛ قسط تازه‌ی علی و نفر تازه‌ی نیما
        p1 = TMP / "in1.xlsx"
        make_input(p1, [row(1, A, "1405/08/01", coach="کارشناس ۴"), row(2, A, coach="کارشناس ۴"),
                        row(3, R, status="قرمز"), row(4, S, status="نمایندگی ۳", coach="مدیر")],
                   [row(1, A, "1405/08/01"), row(2, A), row(3, R), row(4, S), row(5, N), row(6, A, "1405/10/05")])
        r = upload(c, p1)
        check("پردازش ۱", r.status_code == 200 and r.json()["status"] == "OK", r.text)
        st = r.json()["stats"]
        check("آمار: یک نفر بی‌کارشناس", st.get("no_coach") == 1, st)
        out1 = r.json()
        e = ebi_of(_out_path(1))
        check("موتور: قسط تازه‌ی علی با کارشناس ۴ (منطق قبلی)", e[6]["coach"] == "کارشناس ۴", e[6])
        check("ستون «توضیحات» در main_sheet_ebi", "توضیحات" in e[1], e[1])

        check("کارشناس جذب به وصول دسترسی ندارد", c.get("/wosool/people", headers=K).status_code == 403)
        res = c.get("/wosool/people", params={"q": "14040103001"}, headers=F).json()
        a = res["items"][0] if res["items"] else {}
        check("جست‌وجو با کد موسسه", a.get("name") == A, res)
        check("بدهی و تعداد اقساط", a.get("unpaid_count") == 3 and a.get("unpaid_sum") == 120_000_000 and a.get("coach") == "کارشناس ۴", a)
        check("فهرست کارشناس‌ها و نمایندگی‌ها از اکسل", "کارشناس ۴" in res["coaches"] and "نمایندگی ۳" in res["agencies"], res)
        nc = c.get("/wosool/people/no-coach", headers=F).json()["items"]
        check("فهرست بدون کارشناس: نیما", [x["name"] for x in nc] == [N], nc)

        kN = nc[0]["key"]
        check("حسابداری کارشناس تازه اضافه نمی‌کند", c.post("/wosool/people/assign", headers=F,
              json={"items": [{"key": kN, "coach": "آقای ناشناس"}]}).status_code == 403)
        r = c.post("/wosool/people/assign", headers=F, json={"items": [{"key": kN, "coach": "کارشناس ۴"}]})
        check("تعیین کارشناس نیما (املای یکسان)", r.status_code == 200 and r.json()["assigned"] == 1, r.text)
        sy = wait_sync(c)
        check("آخرین اکسل به‌روز شد", sy["state"] == "idle" and not sy.get("error"), sy)
        e = ebi_of(_out_path(1))
        check("قسط نیما در آخرین اکسل کارشناس گرفت", e[5]["coach"] == "کارشناس ۴", e[5])
        wb = load_workbook(_out_path(1), read_only=True)
        check("شیت «کارشناس ۴» هم نیما را دارد", any(r_ and r_[5] == N for r_ in wb["کارشناس ۴"].iter_rows(values_only=True)))
        check("شیت «اقساط جدید اضافه شده» خالی نشد",
              sum(1 for r_ in wb["اقساط جدید اضافه شده"].iter_rows(values_only=True) if r_ and r_[0]) >= 3)
        wb.close()

        # ---- قرمز / نمایندگی / توضیح
        kR = wp.norm(R)
        check("خروج از قرمز بی‌کارشناس ← ۴۲۲", c.patch(f"/wosool/people/{kR}", headers=F, json={"status": ""}).status_code == 422)
        r = c.patch(f"/wosool/people/{kR}", headers=F, json={"status": "", "coach": "کارشناس ۴", "note": "قسط‌ها را تقسیط کرد"})
        check("رضا از قرمز خارج شد", r.status_code == 200 and r.json()["status"] == "" and r.json()["coach"] == "کارشناس ۴", r.text)
        kA = wp.norm(A)
        r = c.patch(f"/wosool/people/{kA}", headers=F, json={"status": "نمایندگی ۳"})
        check("علی به نمایندگی نمایندگی ۳ ← مدیر", r.status_code == 200 and r.json()["coach"] == "مدیر", r.text)
        check("نمایندگی تازه فقط مدیر", c.patch(f"/wosool/people/{kA}", headers=F, json={"status": "کرمان"}).status_code == 403)
        wait_sync(c)
        e = ebi_of(_out_path(1))
        check("آخرین اکسل: رضا عادی با کارشناس ۴ و توضیح", e[3]["status"] is None and e[3]["coach"] == "کارشناس ۴"
              and str(e[3]["توضیحات"]).endswith("— قسط‌ها را تقسیط کرد"), e[3])
        check("آخرین اکسل: علی نمایندگی ۳", all(e[t]["status"] == "نمایندگی ۳" and e[t]["coach"] == "مدیر" for t in (1, 2, 6)), e)
        r = c.patch(f"/wosool/people/{kA}", headers=F, json={"status": "", "coach": "کارشناس ۴"})
        check("علی برگشت به عادی", r.status_code == 200, r.text)
        wait_sync(c)

        # ---- D-174: اصلاح شماره تماس
        check("شماره‌ی نامعتبر ← ۴۲۲", c.patch(f"/wosool/people/{kN}", headers=F, json={"phone": "12345"}).status_code == 422)
        r = c.patch(f"/wosool/people/{kN}", headers=F, json={"phone": "۰۹۳۵۱۲۳۴۵۶۷"})
        check("شماره‌ی نیما اصلاح شد", r.status_code == 200 and r.json()["phone"] == "09351234567" and r.json()["phone_fixed"], r.text)
        wait_sync(c)
        e = ebi_of(_out_path(1))
        check("شماره در آخرین اکسل (قالب عددیِ ستون telephone)", e[5]["telephone"] == 9351234567, e[5])

        # ---- پردازش ۲: همه‌ی اقساط علی پاس شد (از اکسل می‌رود)؛ قسط تازه‌ی نیما
        p2 = TMP / "in2.xlsx"
        from_output(_out_path(1), p2, [row(3, R), row(4, S), row(5, N), row(7, N, "1405/10/05")])
        r = upload(c, p2)
        check("پردازش ۲", r.status_code == 200 and r.json()["status"] == "OK", r.text)
        e = ebi_of(_out_path(2))
        check("قسط بعدی نیما خودکار با کارشناس ۴", e[7]["coach"] == "کارشناس ۴", e[7])
        check("شماره‌ی اصلاح‌شده در پردازش بعدی ماند (قسط قبلی و تازه)", e[5]["telephone"] == 9351234567 and e[7]["telephone"] == 9351234567, (e[5], e[7]))
        wb = load_workbook(_out_path(2), read_only=True)
        mm = [r_ for r_ in wb["مغایرت بررسی دستی"].iter_rows(values_only=True) if r_ and r_[0] == 5]
        wb.close()
        check("اصلاح عمدیِ شماره «مغایرت» حساب نشد", not mm, mm)
        check("علی از اکسل رفت (پاس شد)", all(t not in e for t in (1, 2, 6)), list(e))
        check("توضیح رضا در پردازش بعدی هم هست", str(e[3]["توضیحات"]).endswith("— قسط‌ها را تقسیط کرد"), e[3])
        a = c.get(f"/wosool/people/{kA}", headers=F).json()
        check("علی: ۰ بدهی، ۳ قسط پرداخت‌شده", a["unpaid_count"] == 0 and a["paid_count"] == 3, a)

        # ---- پردازش ۳: علی دوباره قسط دارد ← کارشناس از حافظه (موتور به‌تنهایی خالی می‌گذاشت)
        p3 = TMP / "in3.xlsx"
        from_output(_out_path(2), p3, [row(3, R), row(4, S), row(5, N), row(7, N, "1405/10/05"), row(8, A, "1405/11/05")])
        r = upload(c, p3)
        check("پردازش ۳", r.status_code == 200 and r.json()["status"] == "OK", r.text)
        e = ebi_of(_out_path(3))
        check("قسط تازه‌ی علی کارشناسِ قبلی‌اش را گرفت (حافظه)", e[8]["coach"] == "کارشناس ۴", e[8])
        check("هیچ قسط غیرقرمزی بی‌کارشناس نیست", all(x["coach"] for x in e.values() if x["status"] != "قرمز"), e)
        check("آمار پردازش ۳: بی‌کارشناس ۰", r.json()["stats"].get("no_coach") == 0, r.json()["stats"])
        h = c.get("/audit", params={"action": "WOSOOL_PERSON_UPDATED"})
        check("تغییرها در گزارش فعالیت", h.status_code == 200 and "WOSOOL_PERSON_UPDATED" in h.text, h.status_code)

        # ---- D-177: سررسیدهای یک تاریخ / بازه
        check("سررسیدها: کارشناس جذب دسترسی ندارد", c.get("/wosool/dues", headers=K).status_code == 403)
        d = c.get("/wosool/dues", headers=F, params={"date_from": "1405/09/05", "date_to": "1405/09/05"}).json()
        check("سررسیدهای یک روز (۵ آذر)", sorted(x["term"] for x in d["items"]) == [3, 4, 5], d["items"])
        check("جمع و قرمز", d["totals"]["amount"] == 120_000_000 and d["totals"]["red"] == 0 and d["totals"]["count"] == 3, d["totals"])
        d = c.get("/wosool/dues", headers=F, params={"date_from": "1405/09/01", "date_to": "1405/11/30", "coach": "کارشناس ۴"}).json()
        check("بازه + فیلتر کارشناس", sorted(x["term"] for x in d["items"]) == [3, 5, 7, 8], d["items"])
        d = c.get("/wosool/dues", headers=F, params={"date_from": "1405/08/01", "date_to": "1405/10/30", "include_paid": "true"}).json()
        check("پرداخت‌شده‌های همان بازه هم (اقساط علی)", sorted(x["term"] for x in d["items"] if x["paid"]) == [1, 2, 6], d["items"])
        check("تاریخ «از» بعد از «تا» ← ۴۲۲", c.get("/wosool/dues", headers=F, params={"date_from": "1405/10/01", "date_to": "1405/09/01"}).status_code == 422)

    print("\nنتیجه:", "همه درست" if not FAILED else f"{len(FAILED)} خطا: {FAILED}")
    return 1 if FAILED else 0


def _out_path(run_id):
    from app.database import SessionLocal
    from app import models
    with SessionLocal() as db:
        return db.get(models.WosoolRun, run_id).output_path


if __name__ == "__main__":
    sys.exit(main())

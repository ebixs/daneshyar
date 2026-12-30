"""
D-198: یک کد پرت (14050103254 از خواندن غلط «140501030254» حسابداری) شمارنده را جهش داد و کد تازه 255 شد؛
و بعد از اصلاح دستی کد، شماره‌ی قرارداد با کد غلط ماند. داده‌ها ساختگی است.

    python -m tests.test_d198
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_198_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["EXCEL_WRITEBACK"] = "0"
os.environ["AUTO_BACKUP"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app import code_master  # noqa: E402
from app.engines import code_engine as ce  # noqa: E402
from app.main import app  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:400])
    if not cond:
        FAILED.append(name)


def main():
    S = ("institute", 1405, "03")
    # ---- موتور شمارنده
    check("عادی: بزرگ‌ترین + ۱", ce.next_counter(["14050103001", "14050203028"], S) == 29)
    check("پرت نادیده: ۲۵۴ وقتی بقیه تا ۰۲۸ هستند ← ۰۲۹",
          ce.next_counter(["14050103001", "14050203028", "14050103254"], S) == 29)
    check("پرت هرگز تکراری داده نمی‌شود", ce.next_counter(["14050103001", "14050103002", "14050103080"], S) == 3
          and ce.next_counter(["14050103001", "14050103002", "14050103003"], S) == 4)
    check("فاصله‌ی معمولی (≤۵۰) پرت نیست", ce.next_counter(["14050103001", "14050103040"], S) == 41)
    check("تک‌کد بالا: بعد از خودش", ce.next_counter(["14050103254"], S) == 255)
    # ---- خواندن حسابداری
    check("کد ۱۲ رقمی خودکار «اصلاح» نمی‌شود", code_master.zero_fix("140501030254", "1405") is None
          and code_master.zero_fix("140402051031", "1404") is None)
    check("کد ۱۰ رقمی (یک صفر کم) هنوز اصلاح می‌شود", code_master.zero_fix("1404013001", "1404") == "14040103001")

    with TestClient(app) as c:
        A = {"Authorization": "Bearer " + c.post("/auth/setup", json={"full_name": "مالک", "username": "admin", "password": "secret1"}).json()["token"]}
        me = c.get("/auth/me", headers=A).json()["id"]

        def new_case(nid, name):
            p = c.post("/people", headers=A, json={"first_name": name, "last_name": "آزمون", "national_id": nid, "gender": "مرد"}).json()
            return c.post("/cases", headers=A, json={"person_id": p["id"], "level": "03", "advisor_id": me}).json()["id"]

        a = new_case("0012345679", "اول")
        c.post(f"/cases/{a}/allocate-code", headers=A, json={"year": 1405, "entry": "01"})
        bad = new_case("0012345830", "پرت")
        c.post(f"/cases/{bad}/allocate-code", headers=A, json={"year": 1405, "entry": "01"})
        r = c.post(f"/cases/{bad}/fix-code", headers=A, json={"code": "14050103254", "reason": "مثل خطای حسابداری"})
        check("کد پرت ثبت شد (شبیه داده‌ی واقعی)", r.status_code == 200, r.text)

        n = new_case("0012345840", "تازه")
        code = c.post(f"/cases/{n}/allocate-code", headers=A, json={"year": 1405, "entry": "02"}).json()["institute_code"]
        # D-211: ۰۰۲ «کد قبلی» پرونده‌ی پرت است و دوباره صادر نمی‌شود؛ ۲۵۴ هم شمارنده را جهش نمی‌دهد
        check("کد تازه ۰۰۳ است (۰۰۲ کد قبلیِ رزرو)، نه ۲۵۵", code == "14050203003", code)

        # ---- قرارداد همراه کد
        k = {"contract_type": "دانشگاهی", "contract_date": "1405/09/05", "total_amount": 400_000_000, "discount": 0,
             "prepay_amount": 100_000_000, "prepay_date": "1405/09/05", "normal_installment": 50_000_000, "installment_day": 5}
        kr = c.post(f"/cases/{n}/contracts", headers=A, json=k)
        check("قرارداد ساخته شد", kr.status_code == 200 and kr.json()["contract_no"] == "003/03/02/1405", kr.text)
        c.post(f"/cases/{n}/fix-code", headers=A, json={"code": "14050203029", "reason": "تست"})
        ks = c.get(f"/cases/{n}/contracts", headers=A).json()
        check("بعد از اصلاح کد، شماره‌ی قرارداد هم اصلاح شد", ks and ks[0]["contract_no"] == "029/03/02/1405", ks and ks[0]["contract_no"])
        g = c.post(f"/cases/{n}/generate/contract/{ks[0]['id']}", headers=A, json={})
        check("فایل Word قرارداد با شماره‌ی درست", g.status_code == 200 and "029-03-02-1405" in str(g.json()), g.text[:300])

    print()
    print("همه موفق ✔" if not FAILED else f"✘ {len(FAILED)} شکست")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

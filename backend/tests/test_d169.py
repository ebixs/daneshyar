"""
D-169: قرارداد اشتباه با همه‌ی اقساطش پاک می‌شود تا درستش از نو ثبت شود — فقط مدیر و دسترسی کل؛ دلیل لازم است و
جزئیات در تاریخچه‌ی پرونده می‌ماند. داده‌ها ساختگی است.

    python -m tests.test_d169
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_169_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["EXCEL_WRITEBACK"] = "0"
os.environ["AUTO_BACKUP"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app import models  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:400])
    if not cond:
        FAILED.append(name)


def H(t):
    return {"Authorization": "Bearer " + t}


def main():
    with TestClient(app) as c:
        A = H(c.post("/auth/setup", json={"full_name": "مالک", "username": "admin", "password": "secret1"}).json()["token"])
        for n, u, r in (("حسابدار", "fin", "مالی"), ("مدیر", "boss", "مدیر"), ("زهرا", "zahra", "کارشناس")):
            c.post("/users", headers=A, json={"full_name": n, "username": u, "role": r, "password": "secret1"})
        F, B, Z = (H(c.post("/auth/login", json={"username": u, "password": "secret1"}).json()["token"]) for u in ("fin", "boss", "zahra"))
        zid = c.get("/auth/me", headers=Z).json()["id"]

        p = c.post("/people", headers=A, json={"first_name": "سحر", "last_name": "آزمون", "national_id": "0012345679", "gender": "زن"}).json()
        cid = c.post("/cases", headers=A, json={"person_id": p["id"], "level": "03", "advisor_id": zid}).json()["id"]
        c.post(f"/cases/{cid}/allocate-code", headers=A, json={"year": 1405, "entry": "01"})
        k = {"contract_type": "دانشگاهی", "contract_date": "1405/08/26", "total_amount": 400_000_000, "discount": 50_000_000,
             "prepay_amount": 150_000_000, "prepay_date": "1405/08/25", "normal_installment": 40_000_000, "installment_day": 25}
        wrong = c.post(f"/cases/{cid}/contracts", headers=F, json=k).json()
        right = c.post(f"/cases/{cid}/contracts", headers=F, json={**k, "total_amount": 450_000_000, "prepay_amount": 15_000_000}).json()
        check("دو قرارداد ثبت شد", len(c.get(f"/cases/{cid}/contracts", headers=A).json()) == 2)

        url = f"/cases/{cid}/contracts/{wrong['id']}"
        check("مالی حذف نمی‌کند", c.delete(url, headers=F, params={"reason": "اشتباه"}).status_code == 403)
        check("کارشناس حذف نمی‌کند", c.delete(url, headers=Z, params={"reason": "اشتباه"}).status_code == 403)
        check("بی‌دلیل حذف نمی‌شود", c.delete(url, headers=B).status_code == 422)
        check("از پرونده‌ی دیگر حذف نمی‌شود", c.delete(f"/cases/{cid + 999}/contracts/{wrong['id']}", headers=B,
                                                       params={"reason": "اشتباه"}).status_code in (403, 404))
        r = c.delete(url, headers=B, params={"reason": "مبلغ اشتباه ثبت شده بود"})
        check("مدیر حذف می‌کند", r.status_code == 200, r.text)
        left = c.get(f"/cases/{cid}/contracts", headers=A).json()
        check("فقط قرارداد درست ماند", [x["id"] for x in left] == [right["id"]], left)
        with SessionLocal() as db:
            n = db.query(models.PaymentPlanRow).filter_by(contract_id=wrong["id"]).count()
        check("اقساط قرارداد حذف‌شده هم پاک شد", n == 0, n)
        hist = c.get(f"/cases/{cid}/history", headers=A).json()
        h = [x for x in hist if x["action"] == "CONTRACT_DELETED"]
        check("حذف در تاریخچه‌ی پرونده با مبلغ و دلیل", h and h[0]["detail"]["total"] == 400_000_000
              and h[0]["detail"]["reason"] == "مبلغ اشتباه ثبت شده بود" and len(h[0]["detail"]["rows"]) >= 2, hist[:2])
        r = c.delete(f"/cases/{cid}/contracts/{right['id']}", headers=A, params={"reason": "از نو"})
        check("دسترسی کل هم حذف می‌کند", r.status_code == 200, r.text)
        check("قرارداد تازه دوباره ثبت می‌شود", c.post(f"/cases/{cid}/contracts", headers=F, json=k).status_code == 200)

    print("\nنتیجه:", "همه درست" if not FAILED else f"{len(FAILED)} خطا: {FAILED}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())

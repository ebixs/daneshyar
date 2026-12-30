"""
D-192: «گزارش کار روزانه» — هر کاربر می‌نویسد، زمان را سرور می‌گذارد؛
مدیر/دسترسی کل/مهندس ناظر همه را می‌بینند، بقیه فقط خودشان؛ ناظر نمی‌نویسد؛ گزارش دیروز ثابت است.
داده‌ها ساختگی است.

    python -m tests.test_d192
"""
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_192_"))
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
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:600])
    if not cond:
        FAILED.append(name)


def main():
    with TestClient(app) as c:
        s = c.post("/auth/setup", json={"full_name": "مالک", "username": "admin", "password": "secret1"}).json()
        A = {"Authorization": "Bearer " + s["token"]}
        H = {}
        for un, role in (("k1", "کارشناس"), ("k2", "کارشناس"), ("modir", "مدیر"), ("nazer", "مهندس_ناظر"), ("mali", "مالی")):
            r = c.post("/users", headers=A, json={"full_name": un, "username": un, "role": role, "password": "secret1"})
            assert r.status_code == 200, r.text
            H[un] = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": un, "password": "secret1"}).json()["token"]}
        H["admin"] = A

        r1 = c.post("/daily-reports", headers=H["k1"], json={"text": "  تماس با ۵ داوطلب\nثبت دو قرارداد  "})
        check("کارشناس گزارش می‌نویسد", r1.status_code == 200, r1.text)
        r1 = r1.json()
        check("متن تمیز ذخیره می‌شود و زمان را سرور می‌گذارد", r1["text"] == "تماس با ۵ داوطلب\nثبت دو قرارداد" and r1["created_at"], r1)
        check("سرور زمان دلخواهِ کاربر را نمی‌پذیرد",
              c.post("/daily-reports", headers=H["k2"], json={"text": "گزارش k2", "created_at": "2020-01-01T00:00:00"}).json()["created_at"][:4] != "2020")
        c.post("/daily-reports", headers=H["modir"], json={"text": "گزارش مدیر"})
        check("گزارش خالی رد می‌شود", c.post("/daily-reports", headers=H["k1"], json={"text": "   "}).status_code == 422)
        check("مهندس ناظر نمی‌نویسد", c.post("/daily-reports", headers=H["nazer"], json={"text": "x"}).status_code == 403)

        def users_seen(who):
            j = c.get("/daily-reports", headers=H[who]).json()
            return j["see_all"], {i["user"] for i in j["items"]}
        check("کارشناس فقط گزارش خودش را می‌بیند", users_seen("k1") == (False, {"k1"}), users_seen("k1"))
        check("مالی (بدون گزارش) هیچ گزارشی نمی‌بیند", users_seen("mali") == (False, set()), users_seen("mali"))
        for who in ("modir", "admin", "nazer"):
            check(f"{who} همه را می‌بیند", users_seen(who) == (True, {"k1", "k2", "modir"}), users_seen(who))
        k1_id = r1["user_id"]
        only = c.get("/daily-reports", headers=H["modir"], params={"user_id": k1_id}).json()["items"]
        check("مدیر بر اساس کاربر فیلتر می‌کند", {i["user"] for i in only} == {"k1"}, only)
        sneaky = c.get("/daily-reports", headers=H["k2"], params={"user_id": k1_id}).json()["items"]
        check("کارشناس با user_id گزارش دیگری را نمی‌بیند", all(i["user"] == "k2" for i in sneaky), sneaky)

        rid = r1["id"]
        check("دیگری نمی‌تواند ویرایش کند", c.put(f"/daily-reports/{rid}", headers=H["k2"], json={"text": "هک"}).status_code == 404)
        check("مدیر هم گزارش دیگری را ویرایش نمی‌کند", c.put(f"/daily-reports/{rid}", headers=H["modir"], json={"text": "هک"}).status_code == 403)
        check("ناظر حذف نمی‌کند", c.delete(f"/daily-reports/{rid}", headers=H["nazer"]).status_code == 403)
        e = c.put(f"/daily-reports/{rid}", headers=H["k1"], json={"text": "تماس با ۶ داوطلب"})
        check("نویسنده همان روز ویرایش می‌کند", e.status_code == 200 and e.json()["updated_at"], e.text)

        db = SessionLocal()
        old = models.DailyReport(user_id=k1_id, text="دیروز", created_at=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=2))
        db.add(old)
        db.commit()
        oid = old.id
        db.close()
        items = c.get("/daily-reports", headers=H["k1"], params={"days": 0}).json()["items"]
        check("گزارش روزهای قبل editable=false", next(i for i in items if i["id"] == oid)["editable"] is False)
        check("گزارش روزهای قبل ویرایش نمی‌شود", c.put(f"/daily-reports/{oid}", headers=H["k1"], json={"text": "x"}).status_code == 409)
        check("گزارش روزهای قبل حذف نمی‌شود", c.delete(f"/daily-reports/{oid}", headers=H["k1"]).status_code == 409)
        today = c.get("/daily-reports", headers=H["k1"], params={"days": 1}).json()["items"]
        check("بازه‌ی «امروز» گزارش دیروز را ندارد", oid not in {i["id"] for i in today} and rid in {i["id"] for i in today}, today)
        check("نویسنده همان روز حذف می‌کند", c.delete(f"/daily-reports/{rid}", headers=H["k1"]).status_code == 200)

    print()
    print("همه موفق ✔" if not FAILED else f"✘ {len(FAILED)} شکست")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

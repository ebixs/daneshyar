"""
D-147: اصلاح کد موسسه‌ی اشتباه — فقط دسترسی کل، با دلیل؛ کد قبلی در تاریخچه، پوشه به نام کد درست.
داده‌ها ساختگی است.

    python -m tests.test_d147
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_147_"))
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
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:500])
    if not cond:
        FAILED.append(name)


def main():
    with TestClient(app) as c:
        A = {"Authorization": "Bearer " + c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()["token"]}
        me = c.get("/auth/me", headers=A).json()["id"]
        c.post("/users", headers=A, json={"full_name": "مدیر", "username": "modir", "role": "مدیر", "password": "secret1"})
        M = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "modir", "password": "secret1"}).json()["token"]}

        def mk(nid, code=None, level="02"):
            p = c.post("/people", headers=A, json={"first_name": "علی", "last_name": nid[-3:], "national_id": nid, "phone_mobile": "0912"}).json()
            cid = c.post("/cases", headers=A, json={"person_id": p["id"], "level": level, "advisor_id": me, "status": "ACTIVE"}).json()["id"]
            if code:
                r = c.post(f"/cases/{cid}/set-code", headers=A, json={"code": code})
                assert r.status_code == 200, r.text
            return cid

        a = mk("0012345911", "14050102011")
        b = mk("0012345920", "14050102012")
        nocode = mk("0012345938")
        r = c.post(f"/cases/{a}/folder", headers=A, params={"folder_path": str(TMP / "Mossese" / "1405" / "02" / "علی 911 14050102011")})
        (TMP / "Mossese" / "1405" / "02" / "علی 911 14050102011" / "مدارک").mkdir(parents=True, exist_ok=True)
        (TMP / "Mossese" / "1405" / "02" / "علی 911 14050102011" / "مدارک" / "x.jpg").write_bytes(b"x")

        fix = lambda cid, H=A, **kw: c.post(f"/cases/{cid}/fix-code", headers=H, json={"reason": "غلط تایپی", **kw})  # noqa: E731
        check("مدیر (غیر دسترسی کل) نمی‌تواند", fix(a, M, code="14050102099").status_code == 403)
        # D-161: دسترسی کل بدون دلیل هم اصلاح می‌کند (این‌جا با دلیل امتحان می‌شود تا تاریخچه چک شود)
        r = fix(a, code="14050102012")
        check("کد شخص دیگر پذیرفته نمی‌شود و صاحبش گفته می‌شود", r.status_code == 409 and "تکراری" in r.text, r.text)
        # D-161: مقطع داخل کد = مقطع قرارداد؛ دسترسی کل با کد دیگرِ مقطع، مقطع پرونده را هم درست می‌کند (در test_d158/d163)
        check("کد نامعتبر", fix(a, code="12345").status_code == 422)
        check("همان کد فعلی", fix(a, code="14050102011").status_code == 409)
        check("پرونده‌ی بی‌کد از اینجا کد نمی‌گیرد", fix(nocode, code="14050102050").status_code == 409)
        r = fix(a, code="14050102099")
        check("اصلاح شد", r.status_code == 200 and r.json()["institute_code"] == "14050102099", r.text)
        with SessionLocal() as db:
            case = db.get(models.Case, a)
            log = db.query(models.AuditLog).filter_by(entity_type="cases", entity_id=a, action="CODE_CORRECTED").first()
            check("کد قبلی و دلیل در تاریخچه", log is not None and log.detail.get("from") == "14050102011" and log.detail.get("reason") == "غلط تایپی", log and log.detail)
            check("پوشه به نام کد درست منتقل شد", case.folder_path and "14050102099" in Path(case.folder_path).name
                  and (Path(case.folder_path) / "مدارک" / "x.jpg").is_file(), case.folder_path)
        # D-211: کد قبلی رزرو می‌ماند (به کس دیگری داده نمی‌شود)؛ فقط با پاک کردن دستیِ «کد قبلی» آزاد می‌شود
        check("کد قبلی رزرو ماند", c.get("/cases/code-owner", headers=A, params={"code": "14050102011"}).json()["taken"] is True)
        check("کد قبلی به پرونده‌ی دیگر داده نمی‌شود", fix(b, code="14050102011").status_code == 409)
        check("پاک کردن دستی کد قبلی", c.delete(f"/cases/{a}/previous-codes", headers=A, params={"code": "14050102011"}).status_code == 200)
        check("کد قبلی آزاد شد", c.get("/cases/code-owner", headers=A, params={"code": "14050102011"}).json()["taken"] is False)
        check("کد دیگری که بود دست نخورد", c.get(f"/cases/{b}", headers=A).json()["institute_code"] == "14050102012")

    print("\nFAILED:" if FAILED else "\nهمه‌ی تست‌ها گذشت.", FAILED or "")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

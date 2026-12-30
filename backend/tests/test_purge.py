"""
تست حذف کامل دانشجو (D-94): فقط مالک سامانه؛ همه‌چیزِ شخص پاک، پوشه به «_حذف‌شده‌ها».

اجرا (از پوشه‌ی backend):
    python -m tests.test_purge
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_purge_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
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


def main():
    with TestClient(app) as c:
        s = c.post("/auth/setup", json={"full_name": "ابراهیم", "username": "owner", "password": "secret1"}).json()
        O = {"Authorization": "Bearer " + s["token"]}
        check("راه‌انداز مالک است", s["user"]["is_owner"] is True and c.get("/auth/me", headers=O).json()["is_owner"])
        c.post("/users", headers=O, json={"full_name": "دسترسی دوم", "username": "admin2", "role": "دسترسی_کل", "password": "secret1"})
        A2 = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "admin2", "password": "secret1"}).json()["token"]}
        me2 = c.get("/auth/me", headers=A2).json()
        check("دسترسی کل دوم مالک نیست", me2["is_owner"] is False)

        p = c.post("/people", headers=O, json={"first_name": "سارا", "last_name": "حذفی", "national_id": "0012345679"}).json()
        other = c.post("/people", headers=O, json={"first_name": "علی", "last_name": "ماندنی", "national_id": "0011111111"}).json()
        case = c.post("/cases", headers=O, json={"person_id": p["id"], "level": "03", "advisor_id": s["user"]["id"], "status": "ACTIVE"}).json()
        c2 = c.post("/cases", headers=O, json={"person_id": other["id"], "level": "03", "advisor_id": s["user"]["id"], "status": "ACTIVE"}).json()
        c.post(f"/cases/{case['id']}/allocate-code", headers=O, json={"year": 1405, "entry": "01"})
        folder = Path(c.post(f"/cases/{case['id']}/create-folder", headers=O).json()["folder_path"])
        (folder / "مدارک دانشجو" / "کارت ملی.jpg").write_bytes(b"jpg")
        c.post(f"/cases/{case['id']}/contracts", headers=O, json={"contract_type": "دانشگاهی", "contract_date": "1405/07/01", "total_amount": 120_000_000,
                                                                  "discount": 0, "prepay_amount": 0, "normal_installment": 10_000_000, "installment_day": 10})
        c.post(f"/cases/{case['id']}/service-periods", headers=O, json={"entry_year": 1405, "entry_term": "مهر", "level": "03", "education_system": "علمی‌کاربردی"})
        per = c.post("/sanjesh/periods", headers=O, json={"title": "سنجش", "season": "مهر"}).json()
        e1 = c.post(f"/sanjesh/periods/{per['id']}/entries", headers=O, json={"full_name": "سارا حذفی", "national_id": "0012345679", "phone": "0912", "level": "03",
                                                                        "advisor_id": s["user"]["id"], "case_id": case["id"], "person_id": p["id"]})
        e2 = c.post(f"/sanjesh/periods/{per['id']}/entries", headers=O, json={"full_name": "علی ماندنی", "national_id": "0011111111", "phone": "0912", "level": "03",
                                                                        "advisor_id": s["user"]["id"]})

        check("ردیف‌های سنجش ساخته شد", e1.status_code == 200 and e2.status_code == 200, (e1.text, e2.text))
        check("دسترسی کل دوم نمی‌تواند حذف کامل کند", c.delete(f"/people/{p['id']}/purge", headers=A2, params={"confirm": "0012345679"}).status_code == 403)
        check("پیش‌نمایش هم فقط برای مالک", c.get(f"/people/{p['id']}/purge-preview", headers=A2).status_code == 403)
        pv = c.get(f"/people/{p['id']}/purge-preview", headers=O).json()
        check("پیش‌نمایش حذف", len(pv["cases"]) == 1 and pv["contracts"] == 1 and pv["sanjesh_entries"] == 1 and len(pv["folders"]) == 1, pv)
        check("کد ملی غلط (اگر فرستاده شود) حذف نمی‌کند", c.delete(f"/people/{p['id']}/purge", headers=O, params={"confirm": "123"}).status_code == 422)
        r = c.delete(f"/people/{p['id']}/purge", headers=O, params={"confirm": "0012345679", "remove_folder": "true"})
        check("حذف کامل", r.status_code == 200 and r.json()["cases"] == 1, r.text)
        check("شخص و پرونده دیگر نیست", c.get(f"/people/{p['id']}", headers=O).status_code == 404 and c.get(f"/cases/{case['id']}", headers=O).status_code == 404)
        with SessionLocal() as db:
            check("قرارداد، اقساط، مدارک، دوره‌ی خدمت پاک شد",
                  db.query(models.Contract).count() == 0 and db.query(models.PaymentPlanRow).count() == 0
                  and db.query(models.Document).filter_by(case_id=case["id"]).count() == 0 and db.query(models.ServicePeriod).count() == 0)
            check("ردیف سنجش همان نفر پاک شد، دیگری ماند", [e.full_name for e in db.query(models.SanjeshEntry)] == ["علی ماندنی"])
            logs = db.query(models.AuditLog).all()
            check("تاریخچه‌ی پرونده پاک شد، فقط یک خط «حذف کامل» بدون کد ملی",
                  not any(l.entity_type == "cases" and l.entity_id == case["id"] for l in logs)
                  and any(l.action == "PERSON_PURGED" and "0012345679" not in str(l.detail) for l in logs))
        check("پوشه به «_حذف‌شده‌ها» رفت", not folder.exists() and any((TMP / "Mossese" / "_حذف‌شده‌ها").rglob("کارت ملی.jpg")))
        check("پرونده‌ی نفر دیگر سالم است", c.get(f"/cases/{c2['id']}", headers=O).status_code == 200)
        # D-101: عکس پروفایل از عکس پرسنلی؛ باز کردن فایل روی همین کامپیوتر
        c.post(f"/cases/{c2['id']}/allocate-code", headers=O, json={"year": 1405, "entry": "01"})
        f2 = Path(c.post(f"/cases/{c2['id']}/create-folder", headers=O).json()["folder_path"])
        check("بدون عکس → 404", c.get(f"/people/{other['id']}/photo", headers=O).status_code == 404)
        (f2 / "مدارک دانشجو").mkdir(exist_ok=True)
        (f2 / "مدارک دانشجو" / "عکس پرسنلی.jpg").write_bytes(b"\xff\xd8photo")
        r = c.get(f"/people/{other['id']}/photo", params={"token": s["token"]})
        check("عکس پرسنلی پوشه = عکس پروفایل", r.status_code == 200 and r.content == b"\xff\xd8photo", r.status_code)
        from app import launcher
        opened = []
        launcher._launch = lambda path: opened.append(path)
        r = c.get(f"/cases/{c2['id']}/files/open", headers=O, params={"path": "مدارک دانشجو/عکس پرسنلی.jpg"})
        check("باز کردن با برنامه‌ی خود فایل (همین کامپیوتر)", r.status_code == 200 and opened and opened[0].name == "عکس پرسنلی.jpg", r.text)
        r = c.get(f"/cases/{c2['id']}/files/open", headers={**O, "X-Forwarded-For": "192.168.1.20"}, params={"path": "مدارک دانشجو/عکس پرسنلی.jpg"})
        check("از کامپیوتر دیگر شبکه: باز نمی‌کند (صفحه خودش نشان می‌دهد)", r.status_code == 409 and len(opened) == 1, r.text)
        check("باز کردن خارج از پوشه ممنوع", c.get(f"/cases/{c2['id']}/files/open", headers=O, params={"path": "../../x"}).status_code == 404)

        # D-101: حذف از صفحه‌ی سنجش (فقط مالک)
        e3 = c.post(f"/sanjesh/periods/{per['id']}/entries", headers=O, json={"full_name": "رضا تنها", "national_id": "0022222222", "phone": "0912", "level": "03",
                                                                        "advisor_id": s["user"]["id"]}).json()
        check("حذف از سنجش برای غیرمالک ممنوع", c.get(f"/sanjesh/entries/{e3['id']}/purge-preview", headers=A2).status_code == 403
              and c.delete(f"/sanjesh/entries/{e3['id']}/purge", headers=A2, params={"confirm": "0022222222"}).status_code == 403)
        pv = c.get(f"/sanjesh/entries/{e3['id']}/purge-preview", headers=O).json()
        check("داوطلب بدون پرونده: فقط همین ردیف", pv["entry_only"] is True, pv)
        r = c.delete(f"/sanjesh/entries/{e3['id']}/purge", headers=O)
        check("ردیف سنجش پاک شد (بدون نیاز به کد ملی، D-103)", r.status_code == 200, r.text)
        pv = c.get(f"/sanjesh/entries/{e2.json()['id']}/purge-preview", headers=O).json()
        check("داوطلب دارای شخص (از روی کد ملی) → حذف کامل همان شخص", pv["entry_only"] is False and len(pv["cases"]) == 1, pv)
        r = c.delete(f"/sanjesh/entries/{e2.json()['id']}/purge", headers=O, params={"confirm": "0011111111", "remove_folder": "true"})
        check("حذف کامل از صفحه‌ی سنجش", r.status_code == 200 and c.get(f"/people/{other['id']}", headers=O).status_code == 404
              and c.get(f"/cases/{c2['id']}", headers=O).status_code == 404, r.text)
        with SessionLocal() as db:
            check("ردیف‌های سنجش خالی شد", db.query(models.SanjeshEntry).count() == 0)
        # D-103: عکس کاربر
        import io as _io
        from PIL import Image as _Im
        buf = _io.BytesIO(); _Im.new("RGB", (300, 500), (200, 50, 50)).save(buf, "PNG")
        r = c.post(f"/users/{s['user']['id']}/photo", headers=O, files={"file": ("me.png", buf.getvalue(), "image/png")})
        check("کاربر عکس خودش را می‌گذارد", r.status_code == 200 and r.json()["photo_v"] > 0, r.text)
        r = c.get(f"/users/{s['user']['id']}/photo", params={"token": s["token"]})
        check("عکس کاربر نشان داده می‌شود (مربع)", r.status_code == 200 and _Im.open(_io.BytesIO(r.content)).size[0] == _Im.open(_io.BytesIO(r.content)).size[1])
        check("عکس نامعتبر رد می‌شود", c.post(f"/users/{s['user']['id']}/photo", headers=O, files={"file": ("x.png", b"notimg", "image/png")}).status_code == 422)
        check("مالک حذف نمی‌شود", c.delete(f"/users/{s['user']['id']}", headers=A2).status_code == 409)
        check("نقش مالک عوض نمی‌شود", c.put(f"/users/{s['user']['id']}", headers=A2, json={"role": "مدیر"}).status_code == 409)

    print()
    if FAILED:
        print("شکست:", FAILED)
        sys.exit(1)
    print("همه‌ی تست‌های حذف کامل موفق بود ✔")


if __name__ == "__main__":
    main()

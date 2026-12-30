"""
D-122: شناسنامه ۴ صفحه (فایلِ «صفحه ۵» قبلی به صفحه‌ی ۴ خالی می‌رود)، جستجوی پرونده‌ها در همه‌ی وضعیت‌ها
و بی‌توجه به نیم‌فاصله، فاصله، ی/ک عربی و ارقام فارسی.

    python -m tests.test_d122
"""
import json
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_122_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:400])
    if not cond:
        FAILED.append(name)


def main():
    from app import models, services
    from app.database import SessionLocal

    with TestClient(app) as c:
        A = {"Authorization": "Bearer " + c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()["token"]}
        me = c.get("/auth/me", headers=A).json()["id"]
        ids = {}
        for first, last, nid, status in (("محمدعلی", "میرزایی", "0012345786", "SANJESH"), ("زهرا", "کریمی‌نژاد", "0012345794", "ACTIVE"),
                                         ("رضا", "قدیمی", "0012345808", "GRADUATED")):
            p = c.post("/people", headers=A, json={"first_name": first, "last_name": last, "national_id": nid, "phone_mobile": "09121234567"}).json()
            r = c.post("/cases", headers=A, json={"person_id": p["id"], "level": "03", "advisor_id": me, "status": "ACTIVE"}).json()
            assert "id" in r, (p, r)
            ids[first] = r["id"]
            with SessionLocal() as db:
                db.get(models.Case, r["id"]).status = status
                db.commit()

        def search(q, **kw):
            return c.get("/cases", headers=A, params={"q": q, **kw}).json()

        r = search("محمدعلی")
        check("جستجو پرونده‌ی «در سنجش» را هم پیدا می‌کند (بدون وضعیت)", r["total"] == 1 and r["items"][0]["status"] == "SANJESH", r)
        check("جستجوی فارغ‌التحصیل", search("قدیمی")["total"] == 1)
        check("نیم‌فاصله/فاصله فرق نمی‌کند", search("کریمی نژاد")["total"] == 1 and search("کریمینژاد")["total"] == 1)
        check("ی/ک عربی فرق نمی‌کند", search("كريمي")["total"] == 1)
        check("ارقام فارسی و فاصله در شماره", search("۰۰۱۲۳۴۵۷۸۶")["total"] == 1 and search("0912 123 4567")["total"] == 3)
        check("فیلتر ستونی با نیم‌فاصله", c.get("/cases", headers=A, params={"cf": json.dumps({"name": "کریمی نژاد"})}).json()["total"] == 1)

        # شناسنامه: ۴ صفحه؛ صفحه‌ی ۵ قدیمی به ۴ می‌رود
        docs = c.get(f"/cases/{ids['زهرا']}/documents", headers=A).json()
        sh = next(d for d in docs if d["doc_type"] == "شناسنامه")
        check("شناسنامه ۵ صفحه (D-124)", sh["page_count"] == 5, sh)
        check("صفحه‌ی ۶ مجاز نیست", c.post(f"/cases/{ids['زهرا']}/documents/{sh['id']}/upload", headers=A, params={"page": 6},
                                               files={"file": ("p.jpg", b"\xff\xd8x", "image/jpeg")}).status_code == 422)
        f5 = TMP / "old5.jpg"
        f5.write_bytes(b"\xff\xd8old5")
        with SessionLocal() as db:
            db.get(models.Document, sh["id"]).pages = {"2": None, "6": str(f5)}
            db.commit()
            n = services.migrate_id_pages(db)
            pages = db.get(models.Document, sh["id"]).pages
        check("مهاجرت: صفحه‌ی بیش از حد ← آخرین صفحه‌ی خالی", n == 1 and pages.get("5") == str(f5) and "6" not in pages, pages)
        check("صفحه توضیحات = ۵", services.page_of("شناسنامه صفحه توضیحات") == 5 and services.page_of("شناسنامه صفحه چهارم") == 4)

    # D-125: دوره‌ی خدمت روی پرونده‌ی «در سنجش» → فعال؛ نظام از دانشگاه
    with TestClient(app) as c:
        A = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "owner", "password": "secret1"}).json()["token"]}
        me = c.get("/auth/me", headers=A).json()["id"]
        c.post("/universities", headers=A, json={"name": "صنایع", "education_system": "علمی‌کاربردی"})
        p = c.post("/people", headers=A, json={"first_name": "تینا", "last_name": "سنجشی", "national_id": "0012345903", "phone_mobile": "0912"}).json()
        cid = c.post("/cases", headers=A, json={"person_id": p["id"], "level": "02", "advisor_id": me}).json()["id"]
        r = c.post(f"/cases/{cid}/service-periods", headers=A, json={"entry_year": 1405, "entry_term": "مهر", "level": "02"})
        check("دوره‌ی خدمتِ «در سنجش» بدون دانشگاه و رشته رد", r.status_code == 422 and "رشته" in r.text, r.text)
        r = c.post(f"/cases/{cid}/service-periods", headers=A, json={"entry_year": 1405, "entry_term": "مهر", "level": "02",
                                                                      "major": "برق", "accepted_university": "صنایع"})
        cs = c.get(f"/cases/{cid}", headers=A).json()
        check("پرونده فعال شد و نظام از دانشگاه آمد", r.status_code == 200 and cs["status"] == "ACTIVE"
              and r.json()["education_system"] == "علمی‌کاربردی", (r.text, cs["status"]))

    print("\n" + ("همه موفق ✔" if not FAILED else f"✘ {len(FAILED)} ناموفق: {FAILED}"))
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

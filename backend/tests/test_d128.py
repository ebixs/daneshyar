"""
D-127/D-128: کارشناس ستادی از روی دانشگاه (تنظیمات ← دانشگاه‌ها)؛ نقش‌ها همان چهار نقش؛ کارشناس فقط دانشجوهای خودش؛
فقط مدیر/دسترسی کل برای دیگری ثبت‌نام و برای پرونده‌ی موجود کد صادر می‌کند؛ توضیح ردیف سنجش؛ دانشگاه سنجش فقط از فهرست.

    python -m tests.test_d128
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_128_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["EXCEL_WRITEBACK"] = "0"
os.environ["AUTO_BACKUP"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:400])
    if not cond:
        FAILED.append(name)


def main():
    with TestClient(app) as c:
        A = {"Authorization": "Bearer " + c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()["token"]}
        mk = lambda name, role, **kw: c.post("/users", headers=A, json={"full_name": name, "username": name, "role": role, "password": "secret1", **kw}).json()  # noqa: E731
        k1, k2 = mk("jazb1", "کارشناس"), mk("jazb2", "کارشناس")
        st = mk("setadi", "کارشناس")  # D-128: کارشناس ستادی نقش نیست؛ کارشناسی است که دانشگاهی به او سپرده شده
        fin = mk("mali", "مالی")
        check("نقش «کارشناس_ستادی» دیگر نیست", c.post("/users", headers=A, json={"full_name": "x", "username": "xx", "role": "کارشناس_ستادی",
                                                                                   "password": "secret1"}).status_code == 422)
        unis = {}
        for n, uni in (("صنایع", "علمی‌کاربردی"), ("برج آوران", "غیرانتفاعی")):
            unis[n] = c.post("/universities", headers=A, json={"name": n, "education_system": uni}).json()
        r = c.put(f"/universities/{unis['صنایع']['id']}", headers=A, json={"name": "صنایع", "education_system": "علمی‌کاربردی", "staff_officer_id": st["id"]})
        check("کارشناس ستادیِ دانشگاه در تنظیمات ← دانشگاه‌ها", r.status_code == 200 and r.json()["staff_officer_name"] == "setadi", r.text)
        tok = lambda u: {"Authorization": "Bearer " + c.post("/auth/login", json={"username": u, "password": "secret1"}).json()["token"]}  # noqa: E731
        K1, K2, ST, FIN = tok("jazb1"), tok("jazb2"), tok("setadi"), tok("mali")

        def new_case(name, nid, adv, uni=None, H=A):
            p = c.post("/people", headers=H, json={"first_name": name, "last_name": "تست", "national_id": nid, "phone_mobile": "0912"}).json()
            cid = c.post("/cases", headers=H, json={"person_id": p["id"], "level": "02", "advisor_id": adv, "status": "ACTIVE"}).json()["id"]
            if uni:
                c.post(f"/cases/{cid}/service-periods", headers=A, json={"entry_year": 1405, "entry_term": "مهر", "level": "02",
                                                                          "major": "برق", "accepted_university": uni})
            return p["id"], cid

        p1, c1 = new_case("اول", "0012345911", k1["id"], "صنایع")
        p2, c2 = new_case("دوم", "0012345920", k2["id"], "برج آوران")
        p3, c3 = new_case("سوم", "0012345938", k2["id"], "صنایع")
        check("مدیر/دسترسی کل برای کارشناس دیگر ثبت‌نام می‌کند", c1 and c2)
        pk = c.post("/people", headers=K1, json={"first_name": "x", "last_name": "y", "national_id": "0012345970", "phone_mobile": "0912"}).json()
        r = c.post("/cases", headers=K1, json={"person_id": pk["id"], "level": "02", "advisor_id": k2["id"]})
        check("کارشناس برای کارشناس دیگر ثبت‌نام نمی‌کند (D-128)", r.status_code == 403, r.text)
        r = c.post("/cases", headers=K1, json={"person_id": pk["id"], "level": "02", "advisor_id": k1["id"]})
        ck = r.json()["id"]
        check("کارشناس در ثبت‌نام تازه‌ی خودش کد صادر می‌کند", c.post(f"/cases/{ck}/allocate-code", headers=K1, json={"year": 1405, "entry": "01"}).status_code == 200)
        M = 1_000_000
        kc = {"contract_type": "دانشگاهی", "contract_date": "1405/04/10", "total_amount": 100 * M, "prepay_amount": 10 * M,
              "prepay_date": "1405/04/10", "normal_installment": 30 * M, "installment_day": 5}
        r = c.post(f"/cases/{c3}/contracts", headers=A, json=kc)
        check("بدون کد موسسه قرارداد نوشته نمی‌شود (حتی مدیر)", r.status_code == 409 and "کد" in r.text, r.text)
        check("کارشناس برای پرونده‌ی موجود دیگری کد صادر نمی‌کند", c.post(f"/cases/{c3}/allocate-code", headers=ST, json={"year": 1405, "entry": "01"}).status_code == 403)

        ids = lambda H: {it["id"] for it in c.get("/cases", headers=H, params={"page_size": 100}).json()["items"]} - {ck}  # noqa: E731
        check("کارشناس جذب فقط دانشجوهای خودش را می‌بیند", ids(K1) == {c1} and ids(K2) == {c2, c3}, (ids(K1), ids(K2)))
        check("پرونده‌ی دیگری: ۴۰۳ (دیدن)", c.get(f"/cases/{c2}", headers=K1).status_code == 403
              and c.get(f"/cases/{c2}/documents", headers=K1).status_code == 403 and c.get(f"/people/{p2}", headers=K1).status_code == 403)
        check("کارشناس ستادی همه‌ی دانشجوهای «صنایع» را می‌بیند", ids(ST) == {c1, c3}, ids(ST))
        check("پرونده‌ی صنایع خودکار به ستادی سپرده شد", c.get(f"/cases/{c1}", headers=A).json()["staff_officer_id"] == st["id"]
              and c.get(f"/cases/{c2}", headers=A).json()["staff_officer_id"] is None)
        check("مالی همه را می‌بیند (پیش‌فرض)", {c1, c2, c3} <= ids(FIN))

        # ستادی: ویرایش اطلاعات فردی، مدارک، کارشناس جذب
        check("ستادی اطلاعات فردی را ویرایش می‌کند", c.patch(f"/people/{p3}", headers=ST, json={"father_name": "پدر"}).status_code == 200)
        doc = next(d for d in c.get(f"/cases/{c3}/documents", headers=ST).json() if d["doc_type"] == "کارت ملی")
        r = c.post(f"/cases/{c3}/documents/{doc['id']}/upload", headers=ST, files={"file": ("k.jpg", b"\xff\xd8k", "image/jpeg")})
        check("ستادی مدرک بارگذاری می‌کند", r.status_code == 200, r.text)
        r = c.patch(f"/cases/{c3}", headers=ST, json={"advisor_id": k1["id"]})
        check("ستادی کارشناس جذب را عوض می‌کند", r.status_code == 200 and r.json()["advisor_id"] == k1["id"], r.text)
        check("حالا کارشناس جذب تازه آن را می‌بیند", c3 in ids(K1) and c3 not in ids(K2))
        check("ستادی پرونده‌ی برج آوران را نمی‌بیند/تغییر نمی‌دهد", c.get(f"/cases/{c2}", headers=ST).status_code == 403
              and c.patch(f"/people/{p2}", headers=ST, json={"father_name": "x"}).status_code == 403)
        check("کارشناس جذب پرونده‌ی دیگری را تغییر نمی‌دهد", c.patch(f"/cases/{c2}", headers=K1, json={"advisor_id": k1["id"]}).status_code == 403)
        check("کارشناس غیرفعال/ناموجود به‌عنوان کارشناس جذب رد", c.patch(f"/cases/{c1}", headers=A, json={"advisor_id": 9999}).status_code == 422)

        # سنجش
        per = c.post("/sanjesh/periods", headers=A, json={"title": "سنجش مهر", "season": "مهر"}).json()
        mk_e = lambda name, nid, adv, uni=None: c.post(f"/sanjesh/periods/{per['id']}/entries", headers=A, json={  # noqa: E731
            "full_name": name, "national_id": nid, "phone": "0912", "level": "02", "advisor_id": adv, "university": uni}).json()
        e1 = mk_e("داوطلب یک", "0012345946", k1["id"])
        e2 = mk_e("داوطلب دو", "0012345954", k2["id"], "صنایع")
        r = c.post(f"/sanjesh/periods/{per['id']}/entries", headers=A, json={"full_name": "z", "national_id": "0012345989", "phone": "0912",
                                                                     "level": "02", "advisor_id": k1["id"], "university": "علمی کاربردی تهران"})
        check("سنجش: دانشگاهِ خارج از فهرست رد (D-128)", r.status_code == 422, r.text)
        r = c.post(f"/sanjesh/periods/{per['id']}/entries", headers=K1, json={"full_name": "z", "national_id": "0012345989", "phone": "0912",
                                                                      "level": "02", "advisor_id": k2["id"]})
        check("سنجش: کارشناس برای کارشناس دیگر داوطلب ثبت نمی‌کند", r.status_code == 403, r.text)
        names = lambda H: {e["full_name"] for e in c.get(f"/sanjesh/periods/{per['id']}/entries", headers=H).json()}  # noqa: E731
        check("سنجش: کارشناس جذب فقط داوطلب‌های خودش", names(K1) == {"داوطلب یک"} and names(K2) == {"داوطلب دو"}, (names(K1), names(K2)))
        check("سنجش: ستادی داوطلب‌های دانشگاه خودش", names(ST) == {"داوطلب دو"}, names(ST))
        check("سنجش: ستادی ردیف را ویرایش می‌کند", c.patch(f"/sanjesh/entries/{e2['id']}", headers=ST, json={"tracking_no": "77"}).status_code == 200)
        check("سنجش: کارشناس ردیف دیگری را ویرایش نمی‌کند", c.patch(f"/sanjesh/entries/{e2['id']}", headers=K1, json={"tracking_no": "1"}).status_code == 403
              and c.post(f"/sanjesh/entries/{e1['id']}/result", headers=K2, params={"result": "مجاز"}).status_code == 403)
        r = c.put(f"/sanjesh/entries/{e1['id']}/note", headers=K1, json={"note": "پیگیری فردا"})
        check("توضیح ردیف (ابر): کارشناس خودش می‌نویسد", r.status_code == 200 and r.json()["note"] == "پیگیری فردا" and r.json()["note_by"] == "jazb1", r.text)
        check("توضیح: کارشناس دیگر نمی‌نویسد", c.put(f"/sanjesh/entries/{e1['id']}/note", headers=K2, json={"note": "x"}).status_code == 403)
        row = next(e for e in c.get(f"/sanjesh/periods/{per['id']}/entries", headers=FIN).json() if e["id"] == e1["id"])
        check("توضیح: مالی می‌خواند", row["note"] == "پیگیری فردا", row)

        # داشبورد و گزارش
        d = c.get("/dashboard/summary", headers=K1).json()
        check("داشبورد کارشناس فقط دانشجوهای خودش", d["cases"]["active"] >= 2 and d.get("no_university") is None and [a["name"] for a in d["advisors"]] in ([], ["jazb1"]), d["cases"])
        check("خروجی اکسل پرونده‌ها برای کارشناس (فقط خودش)", c.get("/reports/cases.xlsx", headers=K1).status_code == 200)

        # تنظیمات: دسترسی «دیدن همه» برای یک کارشناس
        r = c.put(f"/users/{k1['id']}", headers=A, json={"permissions": {"view_all": True}})
        check("دسترسی کل «دیدن همه» را برای یک کارشناس روشن می‌کند", r.status_code == 200 and {c1, c2, c3} <= ids(tok("jazb1")), r.text)
        check("ولی تغییر همچنان فقط پرونده‌ی خودش", c.patch(f"/people/{p2}", headers=tok("jazb1"), json={"father_name": "x"}).status_code == 403)
        perms = c.get("/auth/permissions", headers=ST).json()
        check("جدول دسترسی‌ها همان ۴ نقش", perms["roles"] == ["کارشناس", "مالی", "مدیر", "دسترسی_کل"], perms["roles"])
        # آلارم دسترسی کل: پرونده‌ی بدون دانشگاه
        p5 = c.post("/people", headers=A, json={"first_name": "بی", "last_name": "دانشگاه", "national_id": "0012345997", "phone_mobile": "0912"}).json()
        c5 = c.post("/cases", headers=A, json={"person_id": p5["id"], "level": "02", "advisor_id": k1["id"], "status": "ACTIVE"}).json()["id"]
        d = c.get("/dashboard/summary", headers=A).json()
        check("داشبورد دسترسی کل: آلارم بدون دانشگاه", (d.get("no_university") or {}).get("cases", 0) >= 1, d.get("no_university"))
        lst = c.get("/cases", headers=A, params={"no_university": True, "page_size": 100}).json()
        check("فیلتر «بدون دانشگاه»", c5 in {it["id"] for it in lst["items"]} and c1 not in {it["id"] for it in lst["items"]})
        # دانشگاه کارشناس ستادی را عوض کرد ← همه‌ی دانشجوهایش
        r = c.put(f"/universities/{unis['صنایع']['id']}", headers=A, json={"name": "صنایع", "education_system": "علمی‌کاربردی", "staff_officer_id": k2["id"]})
        check("عوض شدن کارشناس ستادیِ دانشگاه روی همه‌ی دانشجوهایش", r.json().get("assigned", 0) >= 2
              and c.get(f"/cases/{c1}", headers=A).json()["staff_officer_id"] == k2["id"], r.text)

    # مهاجرت از D-127: نقش «کارشناس_ستادی» و دانشگاه‌های روی کاربر
    from app import models, services
    from app.database import SessionLocal
    with SessionLocal() as db:
        u = db.query(models.User).filter_by(username="jazb1").first()
        u.role, u.universities = "کارشناس_ستادی", ["برج آوران"]
        db.commit()
        services.migrate_staff_role(db)
        u = db.query(models.User).filter_by(username="jazb1").first()
        uni = db.query(models.University).filter_by(name="برج آوران").first()
        check("مهاجرت D-127: نقش کارشناس و دانشگاه به خود دانشگاه رفت", u.role == "کارشناس" and not u.universities
              and uni.staff_officer_id == u.id, (u.role, u.universities, uni.staff_officer_id))

    print("\n" + ("همه موفق ✔" if not FAILED else f"✘ {len(FAILED)} ناموفق: {FAILED}"))
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

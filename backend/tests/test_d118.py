"""
D-118: شناسنامه چندصفحه‌ای (D-122: ۴ صفحه)، ترم‌های ارشد، شماره شناسنامه و سال تولد، چند پیش‌پرداخت + هزینه سنجش.

    python -m tests.test_d118
"""
import json
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_118_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

FAILED = []
M = 1_000_000


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:400])
    if not cond:
        FAILED.append(name)


def main():
    from app import models, services
    from app.database import SessionLocal

    check("سال تولد از تاریخ", services.birth_year_of("1380/05/12") == "1380" and services.birth_year_of("۱۳۷۹") == "1379"
          and services.birth_year_of("13800512") == "1380" and services.birth_year_of("abc") is None)
    check("شماره صفحه از نام فایل", services.page_of("شناسنامه صفحه ۳") == 3 and services.page_of("شناسنامه") == 1
          and services.page_of("شناسنامه صفحه ۲ (2)") == 2)

    with TestClient(app) as c:
        A = {"Authorization": "Bearer " + c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()["token"]}
        me = c.get("/auth/me", headers=A).json()["id"]

        # ---- سال تولد در همه‌ی پرونده‌ها
        p = c.post("/people", headers=A, json={"first_name": "سارا", "last_name": "تست", "national_id": "0012345691",
                                                "phone_mobile": "0912", "birth_date": "1381/02/03", "id_number": "4455"}).json()
        cid = c.post("/cases", headers=A, json={"person_id": p["id"], "level": "03", "advisor_id": me, "status": "ACTIVE"}).json()["id"]
        lst = c.get("/cases", headers=A).json()
        it = next(i for i in lst["items"] if i["id"] == cid)
        check("ستون سال تولد در پرونده‌ها", it.get("birth_year") == "1381", it)
        check("فیلتر ستونی سال تولد", "1381" in lst["col_options"].get("birth", [])
              and c.get("/cases", headers=A, params={"cf": json.dumps({"birth": "=1381"})}).json()["total"] == 1)

        # ---- شناسنامه چندصفحه‌ای (D-122: ۴ صفحه)
        docs = c.get(f"/cases/{cid}/documents", headers=A).json()
        sh = next(d for d in docs if d["doc_type"] == "شناسنامه")
        other = next(d for d in docs if d["doc_type"] == "کارت ملی")
        check("شناسنامه ۵ صفحه دارد، بقیه یک", sh["page_count"] == 5 and other["page_count"] == 1, (sh, other))
        for page in (1, 3):
            r = c.post(f"/cases/{cid}/documents/{sh['id']}/upload", headers=A, params={"page": page},
                       files={"file": (f"p{page}.jpg", b"\xff\xd8page%d" % page, "image/jpeg")})
        check("بارگذاری صفحه ۱ و ۳", r.status_code == 200 and r.json()["uploaded_pages"] == [1, 3] and r.json()["status"] == "UPLOADED", r.text)
        f3 = c.get(f"/cases/{cid}/documents/{sh['id']}/file", headers=A, params={"page": 3})
        check("دیدن صفحه ۳", f3.status_code == 200 and f3.content == b"\xff\xd8page3", f3.status_code)
        check("صفحه‌ی بارگذاری‌نشده ← ۴۰۴", c.get(f"/cases/{cid}/documents/{sh['id']}/file", headers=A, params={"page": 2}).status_code == 404)
        check("صفحه‌ی ۶ مجاز نیست", c.post(f"/cases/{cid}/documents/{sh['id']}/upload", headers=A, params={"page": 6},
                                            files={"file": ("p.jpg", b"\xff\xd8x", "image/jpeg")}).status_code == 422)
        check("کارت ملی صفحه‌ی ۲ ندارد", c.post(f"/cases/{cid}/documents/{other['id']}/upload", headers=A, params={"page": 2},
                                                files={"file": ("p.jpg", b"\xff\xd8x", "image/jpeg")}).status_code == 422)
        with SessionLocal() as db:
            d = db.get(models.Document, sh["id"])
            names = [Path(d.page_path(n)).name for n in (1, 3)]
        check("نام فایل‌ها «شناسنامه صفحه N»", names[0].startswith("شناسنامه صفحه ۱") and names[1].startswith("شناسنامه صفحه ۳"), names)
        # فایلی که دستی در پوشه گذاشته شده
        folder = Path(c.get(f"/cases/{cid}", headers=A).json()["folder_path"])
        (folder / "مدارک دانشجو" / "شناسنامه صفحه ۵.jpg").write_bytes(b"\xff\xd8p5")
        c.post(f"/cases/{cid}/documents/sync-checklist", headers=A)
        sh2 = next(d for d in c.get(f"/cases/{cid}/documents", headers=A).json() if d["doc_type"] == "شناسنامه")
        check("صفحه‌ی ۵ از پوشه پیدا شد", sh2["uploaded_pages"] == [1, 3, 5], sh2)

        # ---- ترم‌های ارشد
        p4 = c.post("/people", headers=A, json={"first_name": "ارشد", "last_name": "تست", "national_id": "0012345701", "phone_mobile": "0912"}).json()
        c4 = c.post("/cases", headers=A, json={"person_id": p4["id"], "level": "04", "advisor_id": me, "status": "ACTIVE"}).json()["id"]
        sp4 = c.post(f"/cases/{c4}/service-periods", headers=A, json={"entry_year": 1405, "entry_term": "مهر", "level": "04"}).json()
        labels = [t["term_label"] for t in c.get(f"/service-periods/{sp4['id']}/terms", headers=A).json()]
        check("ارشد: ترم ۱ تا ۳، تابستان، پایان‌نامه", labels == ["ترم۱", "ترم۲", "ترم۳", "تابستان", "پایان‌نامه"], labels)
        r = c.put(f"/service-periods/{sp4['id']}/terms/پایان‌نامه", headers=A, json={"unit_selection_status": "انجام‌شد"})
        check("ثبت پایان‌نامه", r.status_code == 200 and r.json()["term_label"] == "پایان‌نامه", r.text)
        check("ارشد ترم ۴ ندارد", c.put(f"/service-periods/{sp4['id']}/terms/ترم۴", headers=A, json={"unit_selection_status": "انجام‌شد"}).status_code == 422)
        sp3 = c.post(f"/cases/{cid}/service-periods", headers=A, json={"entry_year": 1405, "entry_term": "مهر", "level": "03"}).json()
        labels3 = [t["term_label"] for t in c.get(f"/service-periods/{sp3['id']}/terms", headers=A).json()]
        check("بقیه‌ی مقاطع همان شش ترم", labels3 == ["ترم۱", "ترم۲", "ترم۳", "ترم۴", "تابستان۱", "تابستان۲"], labels3)
        with SessionLocal() as db:
            db.add(models.TermRecord(service_period_id=sp4["id"], term_label="تابستان۱", unit_selection_status="انجام‌شد"))
            db.commit()
            moved = services.migrate_arshad_terms(db)
        labels = {t["term_label"]: t["unit_selection_status"] for t in c.get(f"/service-periods/{sp4['id']}/terms", headers=A).json()}
        check("ارشد قدیمی: تابستان ۱ ← تابستان", moved == 1 and labels.get("تابستان") == "انجام‌شد", (moved, labels))

        # ---- سنجش: شماره شناسنامه و سال تولد
        per = c.post("/sanjesh/periods", headers=A, json={"title": "سنجش مهر", "season": "مهر"}).json()
        e = c.post(f"/sanjesh/periods/{per['id']}/entries", headers=A, json={"full_name": "داوطلب", "national_id": "0012345702", "phone": "0912",
                                                                     "level": "02", "advisor_id": me, "id_number": "123", "birth_year": "۱۳۸۲"}).json()
        check("ردیف سنجش: شناسنامه و سال تولد", e.get("id_number") == "123" and e.get("birth_year") == "1382", e)
        check("سال تولد نامعتبر", c.patch(f"/sanjesh/entries/{e['id']}", headers=A, json={"birth_year": "82"}).status_code == 422)
        e2 = c.post(f"/sanjesh/periods/{per['id']}/entries", headers=A, json={"full_name": "سارا تست", "national_id": "0012345691", "phone": "0912",
                                                                      "level": "03", "advisor_id": me, "person_id": p["id"]}).json()
        check("اگر ردیف ندارد از شخص", e2.get("id_number") == "4455" and e2.get("birth_year") == "1381", e2)
        x = c.get(f"/reports/sanjesh/{per['id']}.xlsx", headers=A)
        check("خروجی اکسل سنجش", x.status_code == 200)

        # ---- چند پیش‌پرداخت + هزینه سنجش
        req = {"contract_type": "دانشگاهی", "contract_date": "1405/01/10", "total_amount": 100 * M, "discount": 0,
               "prepay_amount": 10 * M, "prepay_date": "1405/01/10", "normal_installment": 13 * M, "installment_day": 5,
               "extra_payments": [{"title": "پیش‌پرداخت دوم", "amount": 20 * M, "date": "1405/02/05"},
                                  {"title": "هزینه سنجش", "amount": 5 * M, "date": "1405/02/20"}]}
        pv = c.post("/installments/preview", headers=A, json=req)
        js = pv.json()
        check("مانده = کل − پیش‌پرداخت‌ها (هزینه سنجش جدا، D-119)", pv.status_code == 200 and js["remaining"] == 70 * M and js["count"] == 6, js)
        check("هزینه سنجش جدا گزارش شد", [x["title"] for x in js.get("separate", [])] == ["هزینه سنجش"], js.get("separate"))
        check("اولین قسط یک ماه بعد از آخرین پرداخت", js.get("first_due") == "1405/03/05", js.get("first_due"))
        titles = [r["title"] for r in js["rows"] if r["kind"] == "prepay"]
        check("عنوان پرداخت‌ها", titles == ["پیش‌پرداخت", "پیش‌پرداخت دوم"], titles)
        bad = dict(req, extra_payments=[{"title": "پیش‌پرداخت دوم", "amount": 95 * M, "date": "1405/02/20"}])
        check("پرداخت‌ها بیشتر از مبلغ ← خطا", c.post("/installments/preview", headers=A, json=bad).status_code == 422)
        only_extra = dict(req, prepay_amount=0, prepay_date=None)
        js2 = c.post("/installments/preview", headers=A, json=only_extra).json()
        check("بدون پیش‌پرداخت اول هم کار می‌کند", js2.get("remaining") == 80 * M and js2.get("first_due") == "1405/03/05", js2)
        old = {k: v for k, v in req.items() if k != "extra_payments"}
        js3 = c.post("/installments/preview", headers=A, json=old).json()
        check("روال قبلی (یک پیش‌پرداخت) دست نخورده", js3["remaining"] == 90 * M and js3["first_due"] == "1405/02/05", js3)

        code = c.post(f"/cases/{cid}/allocate-code", headers=A, json={"year": 1405, "entry": "01"}).json()
        check("کد", bool(code.get("institute_code")), code)
        f3 = c.get(f"/cases/{cid}/documents/{sh['id']}/file", headers=A, params={"page": 3})
        check("بعد از جابه‌جایی پوشه با کد، صفحه‌ی ۳ هنوز باز می‌شود", f3.status_code == 200 and f3.content == b"\xff\xd8page3", f3.status_code)
        k = c.post(f"/cases/{cid}/contracts", headers=A, json=req)
        kj = k.json()
        pre = [r for r in kj.get("payment_plan_rows", []) if r["kind"] == "prepay"]
        check("قرارداد با دو پیش‌پرداخت + هزینه سنجش جدا ذخیره شد", k.status_code == 200 and kj["prepay_amount"] == 30 * M and len(pre) == 2
              and {r["title"] for r in pre} == {"پیش‌پرداخت", "پیش‌پرداخت دوم"} and len(kj["extra_payments"]) == 2
              and [x["separate"] for x in kj["extra_payments"]] == [False, True], k.text)
        inst = [r for r in kj.get("payment_plan_rows", []) if r["kind"] == "installment"]
        check("جمع اقساط = ۷۰ میلیون", sum(r["amount"] for r in inst) == 70 * M, inst)
        g = c.post(f"/cases/{cid}/generate/contract/{kj['id']}", headers=A, json={"major": "حسابداری"})
        check("ساخت قرارداد Word با چند پرداخت", g.status_code == 200, g.text)
        if g.status_code == 200:
            from docx import Document
            folder = Path(c.get(f"/cases/{cid}", headers=A).json()["folder_path"])  # بعد از کد، پوشه جابه‌جا شده
            docx = next(folder.rglob("قرارداد*.docx"), None)
            dd = Document(docx) if docx else None
            text = ("\n".join(cell.text for t in dd.tables for row in t.rows for cell in row.cells) + "\n".join(p.text for p in dd.paragraphs)) if dd else ""
            check("فیش: عنوان هزینه سنجش", "هزینه سنجش" in text and "پیش‌پرداخت دوم" in text, text[:300])
        rep = c.get("/reports/installments.xlsx", headers=A)
        check("گزارش اقساط", rep.status_code == 200)

    print("\n" + ("همه موفق ✔" if not FAILED else f"✘ {len(FAILED)} ناموفق: {FAILED}"))
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

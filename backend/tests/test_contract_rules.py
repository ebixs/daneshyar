"""
D-112: خدمات فقط طبق قرارداد؛ مقطع جدید = پرونده و کد جدید (قبلی فارغ‌التحصیل)؛ ورود به خدمات بدون دانشگاه و رشته ممنوع؛ اکسل کنسلی/راکد.

    python -m tests.test_contract_rules
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_cr_"))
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
    with TestClient(app) as c:
        s = c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()
        A = {"Authorization": "Bearer " + s["token"]}
        me = c.get("/auth/me", headers=A).json()["id"]
        p = c.post("/people", headers=A, json={"first_name": "امید", "last_name": "کاردان", "national_id": "0012345679", "phone_mobile": "0912"}).json()
        case = c.post("/cases", headers=A, json={"person_id": p["id"], "level": "02", "advisor_id": me}).json()
        c.post(f"/cases/{case['id']}/allocate-code", headers=A, json={"year": 1405, "entry": "01"})
        per = c.post("/sanjesh/periods", headers=A, json={"title": "سنجش مهر", "season": "مهر"}).json()
        e = c.post(f"/sanjesh/periods/{per['id']}/entries", headers=A, json={"full_name": "امید کاردان", "national_id": "0012345679", "phone": "0912",
                                                                     "level": "02", "advisor_id": me, "case_id": case["id"], "person_id": p["id"]}).json()
        c.post(f"/sanjesh/entries/{e['id']}/result", headers=A, params={"result": "مجاز"})
        r = c.post(f"/sanjesh/entries/{e['id']}/to-services", headers=A, json={"entry_year": 1405, "entry_term": "مهر"})
        check("بدون دانشگاه و رشته به خدمات نمی‌رود", r.status_code == 422 and "دانشگاه" in r.text and "رشته" in r.text, r.text)
        r = c.post(f"/sanjesh/entries/{e['id']}/to-services", headers=A, json={"entry_year": 1405, "entry_term": "مهر", "major": "حسابداری", "accepted_university": "صنایع"})
        check("با دانشگاه و رشته منتقل شد", r.status_code == 200, r.text)
        r = c.post(f"/cases/{case['id']}/service-periods", headers=A, json={"entry_year": 1407, "entry_term": "مهر", "level": "03"})
        check("قرارداد کاردانی، کارشناسی را پوشش نمی‌دهد", r.status_code == 409 and "کد موسسه‌ی جدید" in r.text, r.text)

        r = c.post("/cases", headers=A, json={"person_id": p["id"], "level": "03", "advisor_id": me})
        check("پرونده‌ی جدید بدون اعلام فارغ‌التحصیلی قبلی رد می‌شود", r.status_code == 409, r.text)
        r = c.post("/cases", headers=A, json={"person_id": p["id"], "level": "03", "advisor_id": me, "close_previous": True})
        check("پرونده‌ی جدید (کارشناسی) ساخته شد", r.status_code == 200, r.text)
        old = c.get(f"/cases/{case['id']}", headers=A).json()
        sps = c.get(f"/cases/{case['id']}/service-periods", headers=A).json()
        check("پرونده‌ی قبلی فارغ‌التحصیل و دوره‌اش بسته", old["status"] == "GRADUATED" and all(x["status"] == "فارغ‌التحصیل" for x in sps), (old["status"], sps))
        new = c.post(f"/cases/{r.json()['id']}/allocate-code", headers=A, json={"year": 1407, "entry": "01"}).json()
        check("کد موسسه‌ی جدید", new.get("institute_code") and new["institute_code"] != old["institute_code"], new)

        for sp in ("cancel", "dormant"):
            x = c.get("/reports/withdrawals.xlsx", headers=A, params={"space": sp})
            check(f"اکسل {sp}", x.status_code == 200 and x.content[:2] == b"PK", x.status_code)
    print()
    if FAILED:
        print("شکست:", FAILED)
        sys.exit(1)
    print("همه موفق ✔")


if __name__ == "__main__":
    main()

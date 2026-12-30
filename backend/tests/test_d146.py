"""
D-146: آمار هر لیست سنجش. داده‌ها ساختگی است.

    python -m tests.test_d146
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_146_"))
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
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:600])
    if not cond:
        FAILED.append(name)


def main():
    with TestClient(app) as c:
        A = {"Authorization": "Bearer " + c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()["token"]}
        me = c.get("/auth/me", headers=A).json()["id"]
        c.post("/users", headers=A, json={"full_name": "other", "username": "other", "role": "کارشناس", "password": "secret1"})
        O = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "other", "password": "secret1"}).json()["token"]}
        c.post("/universities", headers=A, json={"name": "صنایع", "education_system": "علمی‌کاربردی"})
        c.post("/universities", headers=A, json={"name": "ایوانکی", "education_system": "غیرانتفاعی"})
        per = c.post("/sanjesh/periods", headers=A, json={"title": "سنجش مهر ۱۴۰۵", "season": "مهر"}).json()
        nids = iter(["0012345911", "0012345920", "0012345938", "0012345946", "0012345954"])

        def ent(level, system, **kw):
            return c.post(f"/sanjesh/periods/{per['id']}/entries", headers=A, json={
                "full_name": "داوطلب", "national_id": next(nids), "phone": "0912", "level": level, "advisor_id": me,
                "education_system": system, "registration_status": "انجام_شد", **kw}).json()

        res = lambda e, **kw: c.post(f"/sanjesh/entries/{e['id']}/result", headers=A, params=kw)  # noqa: E731
        a = ent("02", "علمی‌کاربردی")
        res(a, result="مجاز", accepted_university="صنایع")
        b = ent("02", "غیرانتفاعی", university="ایوانکی")
        res(b, result="غیرمجاز")
        ent("03", "علمی‌کاربردی", registration_status="در_انتظار")
        d = ent("03", "هردو")
        res(d, result2="مردود")
        res(d, result="مجاز", accepted_university="صنایع", side="ak")

        s = c.get(f"/sanjesh/periods/{per['id']}/stats", headers=A).json()
        check("تعداد کل", s["total"] == 4, s)
        check("نتیجه‌ها: ۲ قبول، ۱ رد، ۱ بدون نتیجه", s["results"] == {"passed": 2, "failed": 1, "pending": 1}, s["results"])
        check("نرخ قبولی = قبول از نتیجه‌دارها", s["pass_rate"] == 67, s["pass_rate"])
        check("ثبت‌نام", s["registration"]["انجام_شد"] == 3 and s["registration"]["در_انتظار"] == 1, s["registration"])
        lv = {x["key"]: x for x in s["by_level"]}
        check("به تفکیک مقطع", lv["02"]["total"] == 2 and lv["02"]["passed"] == 1 and lv["03"]["total"] == 2, lv)
        sy = {x["key"]: x for x in s["by_system"]}
        check("«هردو» در هر نظام جدا با نتیجه‌ی همان نظام", sy["علمی‌کاربردی"]["total"] == 3 and sy["علمی‌کاربردی"]["passed"] == 2
              and sy["غیرانتفاعی"]["total"] == 2 and sy["غیرانتفاعی"]["failed"] == 2 and s["both_systems"] == 1, sy)
        un = {x["key"]: x for x in s["by_university"]}
        check("به تفکیک دانشگاه (قبولی یا انتخابی)", un["صنایع"]["passed"] == 2 and un["ایوانکی"]["total"] == 1, un)
        check("کاربر بی‌ربط آمار خالی می‌بیند", c.get(f"/sanjesh/periods/{per['id']}/stats", headers=O).json()["total"] == 0)
        check("لیست ناموجود ← ۴۰۴", c.get("/sanjesh/periods/9999/stats", headers=A).status_code == 404)

    print("\nFAILED:" if FAILED else "\nهمه‌ی تست‌ها گذشت.", FAILED or "")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

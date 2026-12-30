"""
D-143: نظام «هردو» در سنجش = دو ثبت‌نام جدا: شماره پیگیری، شماره پرونده و رشته‌ی غیرانتفاعی (ستون‌های اصلی)
و علمی‌کاربردی (*_ak) جدا ثبت می‌شوند و با اعلام نتایج از دست نمی‌روند. داده‌ها ساختگی است.

    python -m tests.test_d143
"""
import io
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_143_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["EXCEL_WRITEBACK"] = "0"
os.environ["AUTO_BACKUP"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import load_workbook  # noqa: E402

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
        c.post("/universities", headers=A, json={"name": "صنایع", "education_system": "علمی‌کاربردی"})
        c.post("/universities", headers=A, json={"name": "ایوانکی", "education_system": "غیرانتفاعی"})
        per = c.post("/sanjesh/periods", headers=A, json={"title": "سنجش مهر ۱۴۰۵", "season": "مهر"}).json()
        p = c.post("/people", headers=A, json={"first_name": "سارا", "last_name": "دونظام", "national_id": "0012345911", "phone_mobile": "0912"}).json()
        case = c.post("/cases", headers=A, json={"person_id": p["id"], "level": "02", "advisor_id": me}).json()
        r = c.post(f"/sanjesh/periods/{per['id']}/entries", headers=A, json={
            "full_name": "سارا دونظام", "national_id": "0012345911", "phone": "0912", "level": "02", "advisor_id": me,
            "person_id": p["id"], "case_id": case["id"], "education_system": "هردو", "registration_status": "انجام_شد",
            "majors": ["حسابداری"], "tracking_no": "111", "file_no": "211",
            "majors_ak": ["کامپیوتر", "برق"], "tracking_no_ak": "999", "file_no_ak": "299"})
        e = r.json()
        check("ردیف «هردو» با دو ثبت‌نام ساخته شد", r.status_code == 200 and (e["tracking_no"], e["file_no"], e["tracking_no_ak"], e["file_no_ak"])
              == ("111", "211", "999", "299") and e["majors_ak"] == ["کامپیوتر", "برق"], r.text)
        r = c.patch(f"/sanjesh/entries/{e['id']}", headers=A, json={"file_no_ak": "300"})
        check("ویرایش فقط یک خانه‌ی علمی‌کاربردی", r.status_code == 200 and r.json()["file_no_ak"] == "300" and r.json()["file_no"] == "211", r.text)

        # آلارم ۴۲ ساعته: برای «هردو» هر دو شماره لازم است
        soon = (datetime.now() + timedelta(hours=10)).strftime("%Y-%m-%dT%H:%M:%S")
        c.patch(f"/sanjesh/periods/{per['id']}", headers=A, json={"results_announce_at": soon})
        alarm_ids = lambda: {x["id"] for x in c.get("/sanjesh/alarms", headers=A).json()}  # noqa: E731
        check("هر دو شماره هست ← آلارم ندارد", e["id"] not in alarm_ids())
        c.patch(f"/sanjesh/entries/{e['id']}", headers=A, json={"tracking_no_ak": ""})
        check("شماره پیگیری علمی‌کاربردی خالی ← آلارم", e["id"] in alarm_ids())
        c.patch(f"/sanjesh/entries/{e['id']}", headers=A, json={"tracking_no_ak": "999"})

        # اعلام نتیجه: اطلاعات دو ثبت‌نام می‌ماند
        r = c.post(f"/sanjesh/entries/{e['id']}/result", headers=A, params={"result": "مجاز", "accepted_university": "صنایع", "side": "ak"})
        j = r.json()
        check("بعد از نتیجه هر دو ثبت‌نام سر جایشان", r.status_code == 200 and (j["tracking_no"], j["tracking_no_ak"], j["file_no_ak"]) == ("111", "999", "300"), r.text)
        x = c.get("/reports/sanjesh/%d.xlsx" % per["id"], headers=A)
        ws = load_workbook(io.BytesIO(x.content)).active
        rows = [[cell.value for cell in row] for row in ws.iter_rows()]
        head = next(r for r in rows if r and "شماره پرونده سنجش (علمی‌کاربردی)" in r)
        data = next(r for r in rows if r and "سارا دونظام" in r)
        check("خروجی اکسل ستون‌های علمی‌کاربردی دارد", data[head.index("شماره پرونده سنجش (علمی‌کاربردی)")] == "300"
              and data[head.index("شماره پیگیری سنجش (علمی‌کاربردی)")] == "999" and data[head.index("شماره پرونده سنجش")] == "211", data)
        # انتقال به خدمات: دانشگاه قبولی علمی‌کاربردی ← رشته از ثبت‌نام علمی‌کاربردی
        r = c.post(f"/sanjesh/entries/{e['id']}/to-services", headers=A, json={"entry_year": 1405, "entry_term": "مهر"})
        sp = c.get(f"/cases/{case['id']}/service-periods", headers=A).json()
        check("انتقال: رشته و نظام از ثبت‌نام علمی‌کاربردی", r.status_code == 200 and sp and sp[-1]["major"] == "کامپیوتر"
              and sp[-1]["education_system"] == "علمی‌کاربردی" and sp[-1]["accepted_university"] == "صنایع", (r.text, sp))
        w = c.get("/cases/whereis", headers=A, params={"q": "999"}).json()
        check("جستجو با شماره پیگیری علمی‌کاربردی", w and w[0]["national_id"] == "0012345911", w)

        # از «هردو» به «علمی‌کاربردی»: اطلاعات علمی‌کاربردی به ستون‌های اصلی می‌آید
        p2 = c.post("/people", headers=A, json={"first_name": "نیما", "last_name": "تست", "national_id": "0012345920", "phone_mobile": "0912"}).json()
        e2 = c.post(f"/sanjesh/periods/{per['id']}/entries", headers=A, json={
            "full_name": "نیما تست", "national_id": "0012345920", "phone": "0912", "level": "02", "advisor_id": me, "person_id": p2["id"],
            "education_system": "هردو", "majors": ["حقوق"], "tracking_no": "1", "file_no": "2", "majors_ak": ["برق"], "tracking_no_ak": "8", "file_no_ak": "9"}).json()
        r = c.patch(f"/sanjesh/entries/{e2['id']}", headers=A, json={"education_system": "علمی‌کاربردی"})
        j = r.json()
        check("تغییر به علمی‌کاربردی: شماره‌ها و رشته‌ی علمی‌کاربردی اصلی شد", r.status_code == 200 and (j["tracking_no"], j["file_no"], j["majors"])
              == ("8", "9", ["برق"]), r.text)
        r = c.patch(f"/sanjesh/entries/{e2['id']}", headers=A, json={"education_system": "غیرانتفاعی"})
        check("تغییر نظام بدون «هردو» داده را پاک نمی‌کند", r.status_code == 200 and r.json()["tracking_no"] == "8", r.text)

    print("\nFAILED:" if FAILED else "\nهمه‌ی تست‌ها گذشت.", FAILED or "")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

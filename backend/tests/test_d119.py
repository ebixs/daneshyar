"""
D-119: هزینه سنجش جدا از قرارداد، انتخاب ماه شروع اقساط، شناسایی مدارک داخل پوشه‌ها، قانون نام‌گذاری قرارداد،
ورود شیت‌های «کنسل ها و حذفی ها» و «پرونده های راکد» اکسل موسسه.

    python -m tests.test_d119
"""
import io
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_119_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import Workbook  # noqa: E402

from app.main import app  # noqa: E402

FAILED = []
M = 1_000_000


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:500])
    if not cond:
        FAILED.append(name)


def old_withdrawals_table():
    """دیتابیس نسخه‌های قبل: person_id اجباری بود."""
    from sqlalchemy import text

    from app.database import Base, engine, relax_not_null
    Base.metadata.create_all(bind=engine)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE withdrawals"))
        conn.execute(text("CREATE TABLE withdrawals (id INTEGER PRIMARY KEY, kind VARCHAR NOT NULL, space VARCHAR, source VARCHAR NOT NULL,"
                          " person_id INTEGER NOT NULL, case_id INTEGER, entry_id INTEGER, reason TEXT NOT NULL, status VARCHAR NOT NULL)"))
        conn.execute(text("INSERT INTO withdrawals (id, kind, space, source, person_id, reason, status) VALUES (7, 'کنسلی', 'cancel', 'services', 1, 'قدیمی', 'REJECTED')"))
    changed = relax_not_null("withdrawals", "person_id")
    with engine.begin() as conn:
        row = conn.execute(text("SELECT id, reason FROM withdrawals")).fetchall()
        conn.execute(text("INSERT INTO withdrawals (kind, space, source, reason, status) VALUES ('کنسلی', 'cancel', 'services', 'بی‌شخص', 'REJECTED')"))
        conn.execute(text("DELETE FROM withdrawals"))
    check("دیتابیس قدیمی: person_id اختیاری شد و داده ماند", changed and row == [(7, "قدیمی")], (changed, row))
    check("بار دوم کاری نمی‌کند", relax_not_null("withdrawals", "person_id") is False)


def workbook() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "لیست سنجش مهر 1405"
    ws.append(["نام و نام خانوادگی", "کد ملی", "شماره تماس", "مقطع", "رشته", "شماره پیگیری", "کارشناس"])
    ws.append(["مریم سنجشی", "0012345719", "09120000001", "کاردانی", "حسابداری", "111", "خانم الف"])
    ws.append(["نادر ماندگار", "0012345727", "09120000002", "کاردانی", "عمران", "112", "خانم الف"])
    c = wb.create_sheet("کنسل ها و حذفی ها")
    c.append(["کنسلی / انصرافی"])
    c.append(["نام و نام خانوادگی", "کد موسسه", "رشته ", "تماس", "کد ملی", "شماره پرونده", "شماره شناسنامه", "از لیست", "مقطع", "توضیح",
              "تاریخ ثبت", "سال تولد", "کارشناس", "خدمت قبلی"])
    c.append(["مریم سنجشی", None, "حسابداری", "9120000001", "0012345719", "5655086", "459", "لیست سنجش مهر", "کاردانی", "انصراف داد",
              "1405/07/25", "1380", "خانم الف", None])
    d = wb.create_sheet("پرونده های راکد")
    d.append(["لیست  پرونده های راکد شده"])
    d.append(["نام ، نام خانوادگی", "کد موسسه", "کد ملی", "سال تولد", "خدمت قبلی", "رشته", "تماس", "شماره پرونده", "شماره شناسنامه",
              "از لیست", "مقطع", "تاریخ ثبت", "کارشناس", "توضیح"])
    d.append(["خشایار بی‌کد", None, None, None, "کاردانی", "عمران", "9000000103", None, None, None, None, None, "موسسه", "سرباز شده"])
    d.append(["نادر ماندگار", None, "0012345727", "1373", "کاردانی", "عمران", "9120000002", None, None, None, None, "1405/06/01", "موسسه", "مشکل مالی"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def main():
    from app import services
    old_withdrawals_table()

    check("صفحه با عدد حرفی", services.page_of("شناسنامه صفحه دوم") == 2 and services.page_of("شناسنامه صفحه اول") == 1
          and services.page_of("شناسنامه صفحه توضیحات") == 5 and services.page_of("شناسنامه ص۳") == 3)
    cf = services.classify_case_file
    check("قانون نام‌گذاری قرارداد", cf("قرارداد/قرارداد امضا شده.jpg") == "قرارداد امضاشده" and cf("قرارداد امضا شده.pdf") == "قرارداد امضاشده"
          and cf("قرارداد/قرارداد 14050103001.docx") == "قرارداد امضانشده" and cf("قرارداد.pdf") == "قرارداد امضانشده"
          and cf("قرارداد امضا نشده.pdf") == "قرارداد امضانشده" and cf("فرم ثبت نام/فرم ثبت نام امضا شده.jpg") == "فرم ثبت‌نام امضاشده"
          and cf("مدارک دانشجو/کارت ملی.jpg") is None,
          [cf(x) for x in ("قرارداد/قرارداد امضا شده.jpg", "قرارداد/قرارداد 14050103001.docx", "قرارداد امضا نشده.pdf")])
    check("نام مدرک هر جای نام فایل", services.match_doc_type("اسکن کارت ملی علی", ["کارت ملی", "عکس پرسنلی"]) == "کارت ملی"
          and services.match_doc_type("عکس کارت ملی", ["کارت ملی", "عکس پرسنلی"]) == "کارت ملی")

    with TestClient(app) as c:
        A = {"Authorization": "Bearer " + c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()["token"]}
        me = c.get("/auth/me", headers=A).json()["id"]

        # ---- شروع اقساط و هزینه سنجش جدا
        base = {"contract_type": "دانشگاهی", "contract_date": "1405/04/10", "total_amount": 100 * M, "prepay_amount": 10 * M,
                "prepay_date": "1405/04/10", "normal_installment": 30 * M, "installment_day": 5}
        firsts = {k: c.post("/installments/preview", headers=A, json=dict(base, first_offset=k)).json().get("first_due") for k in (0, 1, 2)}
        check("اولین قسط: همین ماه / ماه بعد / دو ماه بعد", firsts == {0: "1405/04/05", 1: "1405/05/05", 2: "1405/06/05"}, firsts)
        check("پیش‌فرض همان یک ماه بعد", c.post("/installments/preview", headers=A, json=base).json()["first_due"] == "1405/05/05")
        check("بیش از ۱۲ ماه رد", c.post("/installments/preview", headers=A, json=dict(base, first_offset=13)).status_code == 422)
        fee = dict(base, extra_payments=[{"title": "هزینه سنجش", "amount": 3 * M, "date": "1405/04/20"}])
        js = c.post("/installments/preview", headers=A, json=fee).json()
        check("هزینه سنجش از مبلغ قرارداد کم نمی‌شود و تاریخ مبنا را عوض نمی‌کند",
              js["remaining"] == 90 * M and js["first_due"] == "1405/05/05" and js["separate"][0]["separate"] is True
              and not any(r.get("title") == "هزینه سنجش" for r in js["rows"]), js)

        # ---- شناسایی مدارک داخل پوشه‌ها
        p = c.post("/people", headers=A, json={"first_name": "علی", "last_name": "پوشه", "national_id": "0012345735", "phone_mobile": "0912"}).json()
        cid = c.post("/cases", headers=A, json={"person_id": p["id"], "level": "03", "advisor_id": me, "status": "ACTIVE"}).json()["id"]
        code = c.post(f"/cases/{cid}/allocate-code", headers=A, json={"year": 1405, "entry": "01"}).json()["institute_code"]
        # پوشه‌ای که دستی (خارج از سامانه) ساخته شده و به پرونده وصل نیست
        folder = TMP / "Mossese" / "1405" / "کارشناسی" / f"علی پوشه {code}"
        (folder / "مدارک دانشجو" / "شناسنامه").mkdir(parents=True)
        (folder / "قرارداد").mkdir()
        files = {"مدارک دانشجو/اسکن کارت ملی علی.JPG": b"\xff\xd8a", "مدارک دانشجو/شناسنامه صفحه اول.jpg": b"\xff\xd8s1",
                 "مدارک دانشجو/شناسنامه صفحه دوم.jpg": b"\xff\xd8s2", "مدارک دانشجو/شناسنامه/3.jpg": b"\xff\xd8s3",
                 "عکس پرسنلی.jfif": b"\xff\xd8p", "قرارداد/قرارداد امضا شده.jpg": b"\xff\xd8k", "قرارداد/قرارداد.docx": b"PK",
                 "مدارک دانشجو/IMG_0001.jpg": b"\xff\xd8x"}
        for rel, data in files.items():
            (folder / rel).write_bytes(data)
        pre = c.post("/archive/scan-documents", headers=A, data={"apply": "false"}).json()
        mine = {(x["doc_type"], x["page"]) for x in pre["items"] if x["case_id"] == cid}
        check("پیش‌نمایش: پوشه‌ی وصل‌نشده پیدا و مدارک شناخته شد", pre["linked_count"] >= 1 and mine == {
            ("کارت ملی", 1), ("شناسنامه", 1), ("شناسنامه", 2), ("شناسنامه", 3), ("عکس پرسنلی", 1)}, pre)
        check("پیش‌نمایش: قرارداد امضاشده/امضانشده", {(x["kind"], x["file"]) for x in pre["other"] if x["case_id"] == cid} == {
            ("قرارداد امضاشده", "قرارداد/قرارداد امضا شده.jpg"), ("قرارداد امضانشده", "قرارداد/قرارداد.docx")}, pre["other"])
        check("پیش‌نمایش: فایل ناشناخته با دلیل", any(x["file"].endswith("IMG_0001.jpg") and x["why"] for x in pre["unknown"]), pre["unknown"])
        check("پیش‌نمایش چیزی ذخیره نکرد", not c.get(f"/cases/{cid}", headers=A).json().get("folder_path") or
              all(d["status"] == "MISSING" for d in c.get(f"/cases/{cid}/documents", headers=A).json()))
        ap = c.post("/archive/scan-documents", headers=A, data={"apply": "true"}).json()
        docs = {d["doc_type"]: d for d in c.get(f"/cases/{cid}/documents", headers=A).json()}
        check("ثبت: پوشه وصل و مدارک بارگذاری‌شده", ap["applied"] and c.get(f"/cases/{cid}", headers=A).json()["folder_path"] == str(folder)
              and docs["کارت ملی"]["status"] == "UPLOADED" and docs["شناسنامه"]["uploaded_pages"] == [1, 2, 3], docs.get("شناسنامه"))
        f3 = c.get(f"/cases/{cid}/documents/{docs['شناسنامه']['id']}/file", headers=A, params={"page": 3})
        check("مشاهده‌ی صفحه‌ی پیدا‌شده", f3.status_code == 200 and f3.content == b"\xff\xd8s3")
        again = c.post("/archive/scan-documents", headers=A, data={"apply": "false"}).json()
        check("بار دوم چیز تازه‌ای نیست", not [x for x in again["items"] if x["case_id"] == cid], again["items"])
        lst = c.get(f"/cases/{cid}/files", headers=A).json()["files"]
        kinds = {f["name"]: f["kind"] for f in lst}
        check("پوشه‌ی پرونده: نوع قرارداد", kinds.get("قرارداد امضا شده.jpg") == "قرارداد امضاشده" and kinds.get("قرارداد.docx") == "قرارداد امضانشده", kinds)

        # ---- کنسلی‌ها و راکدهای اکسل
        data = workbook()
        up = lambda apply: c.post("/reports/import", headers=A, data={"apply": "true" if apply else "false"},
                                  files=[("files", ("موسسه.xlsx", data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))])
        r = up(False).json()
        types = {s["sheet"]: s["type"] for s in r["sheets"]}
        check("شیت‌های کنسلی و راکد شناخته شدند (نه سنجش)", types.get("کنسل ها و حذفی ها") == "کنسلی‌ها و حذفی‌ها"
              and types.get("پرونده های راکد") == "راکدها" and r["counts"].get("دوره‌ی سنجش", 0) == 1, r["sheets"])
        r = up(True).json()
        check("ورود: ۱ کنسلی و ۲ راکد", r["counts"].get("کنسلی از اکسل") == 1 and r["counts"].get("راکد از اکسل") == 2, r["counts"])
        cancel = c.get("/withdrawals", headers=A, params={"space": "cancel"}).json()
        m = next((x for x in cancel if x["full_name"] == "مریم سنجشی"), {})
        check("کنسلی: همه‌ی ستون‌های اکسل", m.get("imported") and m.get("kind") == "انصراف" and m.get("file_no") == "5655086"
              and m.get("id_number") == "459" and m.get("birth_year") == "1380" and m.get("from_list") == "لیست سنجش مهر"
              and m.get("withdraw_date") == "1405/07/25" and m.get("advisor") == "خانم الف" and m.get("major") == "حسابداری", m)
        per = c.get("/sanjesh/periods", headers=A).json()[0]
        names = [e["full_name"] for e in c.get(f"/sanjesh/periods/{per['id']}/entries", headers=A).json()]
        check("کنسلی و راکد از لیست سنجش برداشته شدند", "مریم سنجشی" not in names and "نادر ماندگار" not in names, names)
        dorm = c.get("/withdrawals", headers=A, params={"space": "dormant"}).json()
        k = next((x for x in dorm if x["full_name"].startswith("خشایار")), {})
        n = next((x for x in dorm if x["full_name"] == "نادر ماندگار"), {})
        check("راکد بی‌کد ملی هم در فهرست هست", k.get("kind") == "سربازی" and k.get("prev_service") == "کاردانی" and k.get("person_id") is None, k)
        check("راکد با کد ملی: دلیل مالی و سال تولد", n.get("kind") == "مالی" and n.get("birth_year") == "1373" and n.get("person_id"), n)
        r = c.post(f"/withdrawals/{k['id']}/restore", headers=A, json={"reason": "برگشت تست", "target": "sanjesh", "sanjesh_period_id": per["id"]})
        check("برگشت ردیف بی‌کد ملی: پیام روشن", r.status_code == 409 and "کد ملی" in r.text, r.text)
        r = c.post(f"/withdrawals/{m['id']}/restore", headers=A, json={"reason": "برگشت تست", "target": "sanjesh", "sanjesh_period_id": per["id"],
                                                                  "level": "02", "majors": ["حسابداری"]})
        check("برگشت کنسلی اکسل به سنجش", r.status_code == 200, r.text)
        r = up(True).json()
        check("ورود دوباره تکراری نمی‌سازد", not r["counts"].get("کنسلی از اکسل") and r["counts"].get("به‌روزرسانی ردیف کنسلی/راکد") == 3, r["counts"])
        x = c.get("/reports/withdrawals.xlsx", headers=A, params={"space": "dormant"})
        check("خروجی اکسل راکدها", x.status_code == 200)

    print("\n" + ("همه موفق ✔" if not FAILED else f"✘ {len(FAILED)} ناموفق: {FAILED}"))
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

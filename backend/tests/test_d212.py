"""
D-212: تاریخچه‌ی توضیح‌های وصول — هر توضیح یک ردیف با زمان و نویسنده، قبلی‌ها می‌مانند، برچسب و تاریخ قول پرداخت،
اصلاح/حذف فقط با «دسترسی کل» (متن اصلی و ردِ اصلاح می‌ماند)، فقط آخرین توضیح در ستون «توضیحات» اکسل،
اکسلِ بارگذاری‌شده تاریخچه را پاک نمی‌کند، و توضیحِ قدیمی «قبل از تاریخچه» منتقل می‌شود. داده‌ها ساختگی است.

    python -m tests.test_d212
"""
import sys

from tests.test_d171 import (A, FAILED, R, TMP, _out_path, check, ebi_of, from_output, make_input, row,  # noqa: E402
                             upload, wait_sync)
from fastapi.testclient import TestClient  # noqa: E402

from app import models  # noqa: E402
from app import wosool_people as wp  # noqa: E402
from app.main import app  # noqa: E402


def main():
    with TestClient(app) as c:
        s = c.post("/auth/setup", json={"full_name": "مالک", "username": "admin", "password": "secret1"}).json()
        c.headers["Authorization"] = "Bearer " + s["token"]
        c.post("/users", json={"full_name": "حسابدار", "username": "fin", "role": "مالی", "password": "secret1"})
        c.post("/users", json={"full_name": "مدیر وصول", "username": "mgr", "role": "مدیر", "password": "secret1"})
        tok = lambda u: {"Authorization": "Bearer " + c.post("/auth/login", json={"username": u, "password": "secret1"}).json()["token"]}
        F, M = tok("fin"), tok("mgr")

        p1 = TMP / "n1.xlsx"
        make_input(p1, [row(1, A, coach="کارشناس ۴"), row(3, R, status="قرمز")], [row(1, A), row(3, R)])
        check("پردازش ۱", upload(c, p1).json().get("status") == "OK")
        kA, kR = wp.norm(A), wp.norm(R)

        # ---- انتقال توضیح قدیمی («قبل از تاریخچه»)
        from app.database import SessionLocal
        with SessionLocal() as db:
            pr = db.query(models.WosoolPerson).filter_by(name_key=kR).one()
            pr.note = "توضیح قدیمی رضا"
            db.commit()
            check("انتقال: یک ردیف", wp.migrate_notes(db) == 1)
            check("انتقال دوباره چیزی اضافه نمی‌کند", wp.migrate_notes(db) == 0)
        d = c.get(f"/wosool/people/{kR}", headers=F).json()
        check("ردیف «قبل از تاریخچه»", len(d["notes"]) == 1 and d["notes"][0]["source_label"] == "قبل از تاریخچه"
              and d["notes"][0]["text"] == "توضیح قدیمی رضا", d["notes"])
        check("حسابدار دسترسی کل نیست", d["notes_admin"] is False and "قول پرداخت داد" in d["note_tags"], d.get("notes_admin"))

        # ---- ثبت توضیح تازه با برچسب
        check("برچسب نامعتبر ← ۴۲۲", c.post(f"/wosool/people/{kA}/notes", headers=F, json={"text": "x", "tag": "چرت"}).status_code == 422)
        check("بی‌متن و بی‌برچسب ← ۴۲۲", c.post(f"/wosool/people/{kA}/notes", headers=F, json={"text": "  "}).status_code == 422)
        check("تاریخ قول نامعتبر ← ۴۲۲", c.post(f"/wosool/people/{kA}/notes", headers=F,
              json={"text": "x", "tag": "قول پرداخت داد", "promise_date": "فردا"}).status_code == 422)
        r = c.post(f"/wosool/people/{kA}/notes", headers=F, json={"text": "جواب نداد، فردا دوباره", "tag": "جواب نداد"})
        check("توضیح ۱ ثبت شد", r.status_code == 200 and len(r.json()["notes"]) == 1, r.text)
        r = c.post(f"/wosool/people/{kA}/notes", headers=F,
                   json={"text": "گفت می‌ریزد", "tag": "قول پرداخت داد", "promise_date": "۱۴۰۵/۱۰/۵"})
        n = r.json()["notes"]
        check("توضیح ۲: تازه‌ترین بالا، قبلی ماند", r.status_code == 200 and len(n) == 2 and n[0]["text"] == "گفت می‌ریزد"
              and n[1]["text"] == "جواب نداد، فردا دوباره", n)
        check("نویسنده، زمان، برچسب و تاریخ قول", n[0]["by"] == "حسابدار" and len(n[0]["at"]) == 16
              and n[0]["tag"] == "قول پرداخت داد" and n[0]["promise_date"] == "1405/10/05", n[0])
        check("ستون خلاصه = آخرین توضیح با تاریخ", r.json()["note"].endswith("— قول پرداخت داد (تا 1405/10/05): گفت می‌ریزد")
              and r.json()["note"].startswith(n[0]["at"]), r.json()["note"])
        wait_sync(c)
        e = ebi_of(_out_path(1))
        check("اکسل: فقط آخرین توضیح", str(e[1]["توضیحات"]).endswith("گفت می‌ریزد") and "جواب نداد،" not in str(e[1]["توضیحات"]), e[1])

        # ---- اصلاح / حذف فقط دسترسی کل
        nid = n[0]["id"]
        check("حسابدار اصلاح نمی‌کند", c.patch(f"/wosool/people/{kA}/notes/{nid}", headers=F, json={"text": "y"}).status_code == 403)
        check("مدیر هم اصلاح نمی‌کند", c.patch(f"/wosool/people/{kA}/notes/{nid}", headers=M, json={"text": "y"}).status_code == 403)
        check("حسابدار حذف نمی‌کند", c.delete(f"/wosool/people/{kA}/notes/{nid}", headers=F).status_code == 403)
        check("PATCH قدیمی هم توضیح را پاک نمی‌کند", c.patch(f"/wosool/people/{kA}", headers=F, json={"note": ""}).json()["notes"].__len__() == 2)
        r = c.patch(f"/wosool/people/{kA}/notes/{nid}", json={"text": "گفت تا آخر ماه می‌ریزد", "tag": "قول پرداخت داد", "promise_date": "1405/10/30"})
        x = r.json()["notes"][0]
        check("دسترسی کل اصلاح کرد؛ متن اصلی و ردِ اصلاح ماند", r.status_code == 200 and x["text"] == "گفت تا آخر ماه می‌ریزد"
              and x["original_text"] == "گفت می‌ریزد" and x["edited"] and x["edited_by"] == "مالک" and x["by"] == "حسابدار", x)
        check("خلاصه بعد از اصلاح", r.json()["note"].endswith("(تا 1405/10/30): گفت تا آخر ماه می‌ریزد"), r.json()["note"])
        r = c.delete(f"/wosool/people/{kA}/notes/{nid}")
        n = r.json()["notes"]
        check("حذف: ردیف با «حذف شد توسط» می‌ماند", r.status_code == 200 and n[0]["deleted"] and n[0]["deleted_by"] == "مالک"
              and n[0]["text"] == "", n[0])
        check("بعد از حذف، خلاصه = توضیح قبلی", r.json()["note"].endswith("جواب نداد: جواب نداد، فردا دوباره"), r.json()["note"])
        check("حذف دوباره ← ۴۰۴", c.delete(f"/wosool/people/{kA}/notes/{nid}").status_code == 404)
        check("توضیح نفر دیگر با این کلید ← ۴۰۴", c.delete(f"/wosool/people/{kR}/notes/{n[1]['id']}").status_code == 404)
        h = c.get("/audit", params={"action": "WOSOOL_NOTE_DELETED"})
        check("حذف در گزارش فعالیت با متن", h.status_code == 200 and "گفت تا آخر ماه" in h.text, h.status_code)
        wait_sync(c)

        # ---- پردازش بعدی: اکسل تاریخچه را پاک نمی‌کند؛ توضیحِ تازه‌ی دستیِ اکسل ← ردیف «از اکسل»
        p2 = TMP / "n2.xlsx"
        from_output(_out_path(1), p2, [row(1, A), row(3, R)])
        from openpyxl import load_workbook
        wb = load_workbook(p2)
        ws = wb["main_sheet_ebi"]
        hr = next(i for i in range(1, ws.max_row + 1) if "term" in [cl.value for cl in ws[i]])
        hdr = [cl.value for cl in ws[hr]]
        nc, tc = hdr.index("توضیحات") + 1, hdr.index("term") + 1
        for rr in range(hr + 1, ws.max_row + 1):
            if ws.cell(rr, tc).value == 1:
                ws.cell(rr, nc).value = None  # کسی در اکسل خالی کرد
            if ws.cell(rr, tc).value == 3:
                ws.cell(rr, nc).value = "تماس گرفتم از اکسل"
        wb.save(p2)
        check("پردازش ۲", upload(c, p2).json().get("status") == "OK")
        a = c.get(f"/wosool/people/{kA}", headers=F).json()
        check("خالی شدن در اکسل تاریخچه را پاک نکرد", len(a["notes"]) == 2 and a["note"].endswith("جواب نداد، فردا دوباره"), a["notes"])
        rr_ = c.get(f"/wosool/people/{kR}", headers=F).json()
        check("توضیح تازه‌ی اکسل ← ردیف «از اکسل»، قبلی ماند", len(rr_["notes"]) == 2 and rr_["notes"][0]["source"] == "excel"
              and rr_["notes"][0]["text"] == "تماس گرفتم از اکسل" and rr_["notes"][1]["source"] == "legacy", rr_["notes"])
        e = ebi_of(_out_path(2))
        check("اکسل خروجی ۲: آخرین توضیح علی برگشت", str(e[1]["توضیحات"]).endswith("جواب نداد، فردا دوباره"), e[1])

    print("\nنتیجه:", "همه درست" if not FAILED else f"{len(FAILED)} خطا: {FAILED}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())

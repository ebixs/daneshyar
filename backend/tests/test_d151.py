"""
D-151: انتقال ردیف سنجش به یک دوره‌ی سنجش دیگر (ادغام با ردیف موجود). داده‌ها ساختگی است.

    python -m tests.test_d146
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_151_"))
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

        def user(u):
            uid = c.post("/users", headers=A, json={"full_name": u, "username": u, "role": "کارشناس", "password": "secret1"}).json()["id"]
            return uid, {"Authorization": "Bearer " + c.post("/auth/login", json={"username": u, "password": "secret1"}).json()["token"]}
        adv_id, ADV = user("advisor")
        staff_id, STAFF = user("staff")
        other_id, OTHER = user("otherstaff")
        c.post("/universities", headers=A, json={"name": "صنایع", "education_system": "علمی‌کاربردی", "staff_officer_id": staff_id})
        c.post("/universities", headers=A, json={"name": "ایوانکی", "education_system": "غیرانتفاعی", "staff_officer_id": other_id})
        p1 = c.post("/sanjesh/periods", headers=A, json={"title": "سنجش مهر ۱۴۰۵", "season": "مهر"}).json()
        p2 = c.post("/sanjesh/periods", headers=A, json={"title": "سنجش بهمن ۱۴۰۵", "season": "بهمن"}).json()

        def ent(pid, nid, **kw):
            body = {"full_name": "داوطلب تست", "national_id": nid, "phone": "09121234567", "level": "02", "advisor_id": adv_id,
                    "education_system": "علمی‌کاربردی", "registration_status": "انجام_شد", **kw}
            return c.post(f"/sanjesh/periods/{pid}/entries", headers=A, json=body).json()

        a = ent(p1["id"], "0012345911", majors=["حسابداری"], university="صنایع", tracking_no="111", file_no="222")
        c.post(f"/sanjesh/entries/{a['id']}/result", headers=A, params={"result": "غیرمجاز"})

        rows = {e["id"]: e for e in c.get(f"/sanjesh/periods/{p1['id']}/entries", headers=STAFF).json()}
        check("کارشناس ستادیِ دانشگاه اجازه دارد", rows[a["id"]]["can_move_next"] is True, rows.get(a["id"]))
        rows = {e["id"]: e for e in c.get(f"/sanjesh/periods/{p1['id']}/entries", headers=ADV).json()}
        check("کارشناس جذبِ همین داوطلب اجازه دارد", rows[a["id"]]["can_move_next"] is True)
        _, ADV2 = user("advisor2")
        r = c.post(f"/sanjesh/entries/{a['id']}/move-next", headers=ADV2, json={"period_id": p2["id"]})
        check("کارشناس جذبِ دیگر ← ۴۰۳", r.status_code == 403, r.status_code)
        r = c.post(f"/sanjesh/entries/{a['id']}/move-next", headers=OTHER, json={"period_id": p2["id"]})
        check("کارشناس ستادیِ دانشگاه دیگر ← ۴۰۳", r.status_code == 403, r.status_code)
        r = c.post(f"/sanjesh/entries/{a['id']}/move-next", headers=STAFF, json={"period_id": p1["id"]})
        check("همان دوره ← ۴۰۹", r.status_code == 409, r.status_code)

        r = c.post(f"/sanjesh/entries/{a['id']}/move-next", headers=STAFF, json={"period_id": p2["id"]})
        check("انتقال انجام شد", r.status_code == 200, r.text[:300])
        n = r.json()
        check("ردیف تازه در دوره‌ی مقصد", n["period_id"] == p2["id"] and n["merged"] is False and n["national_id"] == "0012345911")
        check("نام، رشته، کارشناس و دانشگاه منتقل شد", n["full_name"] == "داوطلب تست" and n["majors"] == ["حسابداری"]
              and n["advisor_id"] == adv_id and n["university"] == "صنایع", n)
        check("نتیجه، شماره‌ی پیگیری و پرونده نیامد؛ ثبت‌نام در انتظار", n["result"] is None and not n["tracking_no"] and not n["file_no"]
              and n["registration_status"] == "در_انتظار", n)
        src = next(e for e in c.get(f"/sanjesh/periods/{p1['id']}/entries", headers=A).json() if e["id"] == a["id"])
        check("ردیف قبلی با نتیجه‌اش ماند و برچسب سنجش بعدی گرفت", src["result"] == "غیرمجاز" and src["moved_to_period_id"] == p2["id"]
              and src["moved_to_title"] == "سنجش بهمن ۱۴۰۵", src)

        # D-208: ردیف منتقل‌شده جزء آمار و خروجی لیست قبلی نیست؛ لغو انتقال برش می‌گرداند
        st = lambda p: c.get(f"/sanjesh/periods/{p['id']}/stats", headers=A).json()  # noqa: E731
        check("از آمار لیست قبلی کم شد", st(p1)["total"] == 0 and st(p1)["moved"] == 1 and st(p1)["results"]["failed"] == 0, st(p1))
        check("در آمار لیست بعدی آمد", st(p2)["total"] == 1 and st(p2)["moved"] == 0, st(p2))
        check("لغو انتقال: کارشناس دیگر ← ۴۰۳", c.post(f"/sanjesh/entries/{a['id']}/undo-move", headers=ADV2).status_code == 403)
        check("لغو انتقال", c.post(f"/sanjesh/entries/{a['id']}/undo-move", headers=STAFF).status_code == 200 and st(p1)["total"] == 1)
        check("لغو دوباره ← ۴۰۴", c.post(f"/sanjesh/entries/{a['id']}/undo-move", headers=A).status_code == 404)
        c.post(f"/sanjesh/entries/{a['id']}/move-next", headers=A, json={"period_id": p2["id"]})
        c.post(f"/sanjesh/entries/{n['id']}/move-next", headers=A, json={"period_id": p1["id"]})
        check("برگشت به لیست اول: آنجا شمرده می‌شود و در دومی نه", st(p1)["total"] == 1 and st(p2)["total"] == 0, (st(p1), st(p2)))
        c.post(f"/sanjesh/entries/{a['id']}/move-next", headers=A, json={"period_id": p2["id"]})
        tmp = c.post("/sanjesh/periods", headers=A, json={"title": "سنجش موقت", "season": "مهر"}).json()
        t = ent(p1["id"], "0012345938")
        c.post(f"/sanjesh/entries/{t['id']}/move-next", headers=A, json={"period_id": tmp["id"]})
        c.delete(f"/sanjesh/periods/{tmp['id']}", headers=A)
        back = next(e for e in c.get(f"/sanjesh/periods/{p1['id']}/entries", headers=A).json() if e["id"] == t["id"])
        check("حذف لیست مقصد: شخص به لیست قبلی برگشت", back["moved_to_period_id"] is None, back)

        # ادغام: شخص از قبل در مقصد هست (ناقص)
        b = ent(p1["id"], "0012345920", majors=["کامپیوتر"], phone="09351112233", id_number="555")
        b2 = ent(p2["id"], "0012345920", full_name="داوطلب دوم", phone="09120000000", tracking_no="999")
        r = c.post(f"/sanjesh/entries/{b['id']}/move-next", headers=A, json={"period_id": p2["id"]})
        m = r.json()
        check("روی همان ردیف موجود نشست", r.status_code == 200 and m["id"] == b2["id"] and m["merged"] is True, r.text[:300])
        check("خانه‌های خالی پر شد، پرها دست نخورد", m["majors"] == ["کامپیوتر"] and m["id_number"] == "555"
              and m["phone"] == "09120000000" and m["tracking_no"] == "999" and m["full_name"] == "داوطلب دوم", m)
        cnt = sum(1 for e in c.get(f"/sanjesh/periods/{p2['id']}/entries", headers=A).json() if e["national_id"] == "0012345920")
        check("ردیف تکراری ساخته نشد", cnt == 1, cnt)
        r = c.post(f"/sanjesh/entries/{b['id']}/move-next", headers=A, json={"period_id": p2["id"]})
        check("انتقال دوباره (ردیف کامل) هم روی همان می‌نشیند", r.status_code == 200 and r.json()["id"] == b2["id"])

        # ارشد: مقطع خالی می‌شود
        p3 = c.post("/sanjesh/periods", headers=A, json={"title": "ارشد ۱۴۰۶", "season": "سالانه_ارشد"}).json()
        r = c.post(f"/sanjesh/entries/{a['id']}/move-next", headers=A, json={"period_id": p3["id"]})
        check("انتقال به لیست ارشد", r.status_code == 200 and r.json()["level"] is None, r.text[:200])
        check("دوره‌ی ناموجود ← ۴۰۴", c.post(f"/sanjesh/entries/{a['id']}/move-next", headers=A, json={"period_id": 9999}).status_code == 404)

    print("\nFAILED:" if FAILED else "\nهمه‌ی تست‌ها گذشت.", FAILED or "")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

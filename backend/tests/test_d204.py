"""
D-204: سوابق تحصیلیِ لازم برای هر مقطع — سیکل/دیپلم/کاردانی/کارشناسی؛ تقاضانامه‌ی ارشد و ناپیوسته پر می‌شوند،
۰۵ بعد از کاردانی تقاضانامه‌ی ناپیوسته می‌گیرد، فرم دیپلم سیکل نشان می‌دهد، فارغ‌التحصیلی کاردانی خانه‌های کاردانی را پر می‌کند،
«اصلاح داده» کسری را نشان می‌دهد. داده‌ها ساختگی است.

    python -m tests.test_d204
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_204_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["EXCEL_WRITEBACK"] = "0"
os.environ["AUTO_BACKUP"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from docx import Document  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import models, services  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.engines import edu_engine as ee  # noqa: E402
from app.main import app  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:400])
    if not cond:
        FAILED.append(name)


def doc_text(path):
    d = Document(str(path))
    return " ".join(p.text for p in d.paragraphs) + " " + " ".join(t.text or "" for t in d.element.body.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"))


def main():
    # قاعده‌ها
    check("دیپلم/مهارت ← سیکل", ee.required_degrees("01") == ["sikl"] and ee.required_degrees("07") == ["sikl"])
    check("کاردانی/پیوسته ← دیپلم", ee.required_degrees("02") == ["diploma"] and ee.required_degrees("06") == ["diploma"])
    check("ناپیوسته ← کاردانی", ee.required_degrees("03") == ["kardani"])
    check("ارشد با پیوسته ← فقط کارشناسی", ee.required_degrees("04", {"bsc_type": "پیوسته"}) == ["bsc"])
    check("ارشد با ناپیوسته ← کاردانی و کارشناسی", ee.required_degrees("04", {"bsc_type": "ناپیوسته"}) == ["kardani", "bsc"])
    check("کسری", ee.missing({"kardani_major": "حسابداری"}, ["kardani"]) == {"kardani": ["تاریخ اخذ", "معدل", "محل اخذ"]})
    check("آخرین مدرک خودکار", ee.latest({"diploma_field": "ریاضی", "bsc_type": "ناپیوسته", "bsc_major": "حقوق"}) == "کارشناسی ناپیوسته")

    with TestClient(app) as c:
        s = c.post("/auth/setup", json={"full_name": "مدیر", "username": "admin", "password": "secret1"}).json()
        c.headers["Authorization"] = "Bearer " + s["token"]
        me = s["user"]["id"]

        def new_case(nid, level, edu, system="ندارد"):
            p = c.post("/people", json={"first_name": "سارا", "last_name": "نمونه" + nid[-2:], "national_id": nid, "education_info": edu}).json()
            cid = c.post("/cases", json={"person_id": p["id"], "level": level, "education_system": system, "advisor_id": me}).json()["id"]
            return p["id"], cid

        # ارشد، کارشناسی ناپیوسته
        edu = {"kardani_major": "حسابداری", "kardani_date": "1399/06", "kardani_gpa": "15.20", "kardani_place": "علمی‌کاربردی ۲۵",
               "kardani_code": "۲۱۱ حسابداری", "bsc_type": "ناپیوسته", "bsc_major": "حقوق", "bsc_date": "1402/04", "bsc_gpa": "16.75",
               "bsc_place": "پیام نور"}
        _, cid = new_case("0012345678", "04", edu)
        r = c.post(f"/cases/{cid}/generate/registration-form", json={})
        check("تقاضانامه‌ی ارشد ساخته شد", r.status_code == 200, r.text)
        folder = Path(c.get(f"/cases/{cid}").json()["folder_path"])
        t = doc_text(folder / r.json()["docx"])
        for want in ("۱۳۹۹", "۱۴۰۲", "۷۵", "۱۶", "۲۱۱", "حسابداری"):
            check(f"ارشد: «{want}» در فرم", want in t, t[:200])

        # D-210: هر مقدار داخل مربع خودش، هیچ کادرِ پرشده‌ای وارونه نیست، شماره‌ی خط‌دار برعکس نمی‌شود
        from docx import Document
        from app.engines import form_engine as fe
        bx = {}
        for a in Document(str(folder / r.json()["docx"])).element.body.iter(fe.WP + "anchor"):
            n = a.find(fe.WP + "docPr").get("name")
            t2 = "".join(x.text or "" for x in a.iter(f"{{{fe.W}}}t"))
            if n.startswith("FIELD:") and t2:
                bx[n[6:]] = t2
                check(f"کادر {n[6:]} وارونه نیست", not any(x.get("flipV") or x.get("rot") for x in a.iter(fe.A + "xfrm")))
        check("ارشد: خانه‌های تحصیلی داخل مربع", {k: bx.get(k) for k in ("kardani_y", "kardani_m", "bsc_y", "bsc_m", "gpa_whole", "gpa_frac", "kardani_code", "last_major")}
              == {"kardani_y": "۱۳۹۹", "kardani_m": "۶", "bsc_y": "۱۴۰۲", "bsc_m": "۴", "gpa_whole": "۱۶", "gpa_frac": "۷۵", "kardani_code": "۲۱۱", "last_major": "حسابداری"}, bx)
        runs = fe._runs("پلاک ۱۲/۳، واحد ۴", 20)
        check("«۱۲/۳» run جدای چپ‌به‌راست", any("۱۲/۳<" in x and "w:rtl" not in x for x in runs.split("<w:r>")), runs)

        # ۰۵ بعد از کاردانی ← تقاضانامه‌ی ناپیوسته
        pid, cid = new_case("9900000064", "05", {"diploma_field": "ریاضی فیزیک", "kardani_major": "کامپیوتر", "kardani_date": "1404/04",
                                                 "kardani_gpa": "17.10"}, "علمی‌کاربردی")
        with SessionLocal() as db:
            db.add(models.ServicePeriod(case_id=cid, level="02", entry_year=1402, entry_term="مهر", status="فارغ‌التحصیل",
                                        education_system="علمی‌کاربردی", major="کامپیوتر"))
            db.commit()
            check("۰۵ بعد از کاردانی = مرحله‌ی ۰۳", ee.stage_level(db.get(models.Case, cid)) == "03")
        r = c.post(f"/cases/{cid}/generate/registration-form", json={})
        folder = Path(c.get(f"/cases/{cid}").json()["folder_path"])
        t = doc_text(folder / r.json()["docx"])
        check("۰۵ مرحله‌ی دوم: تقاضانامه‌ی ناپیوسته", "ناپیوسته" in t, t[:300])
        check("ناپیوسته: تاریخ و معدل کاردانی", "۱۴۰۴" in t and "۱۷" in t and "کامپیوتر" in t, t[:300])

        # دیپلم ← سیکل در فرم موسسه
        _, cid = new_case("1640336555", "01", {"sikl_date": "1398/03", "sikl_gpa": "18.25", "sikl_place": "مدرسه‌ی نمونه"})
        r = c.post(f"/cases/{cid}/generate/registration-form", json={})
        folder = Path(c.get(f"/cases/{cid}").json()["folder_path"])
        t = doc_text(folder / r.json()["docx"])
        check("فرم دیپلم: سیکل", "سیکل" in t and "مدرسه‌ی نمونه" in t and "رشته‌ی دیپلم" not in t, t[:300])

        # فارغ‌التحصیلی کاردانی ← خانه‌های کاردانی
        with SessionLocal() as db:
            case = db.get(models.Case, cid)
            sp = models.ServicePeriod(case_id=cid, level="02", entry_year=1402, entry_term="مهر", status="فارغ‌التحصیل",
                                      education_system="علمی‌کاربردی", major="حسابداری", accepted_university="واحد ۲۵")
            db.add(sp)
            db.flush()
            case.person.education_info = {"kardani_gpa": "14.00"}
            services.record_degree(db, case, sp, "1404/06/31")
            db.commit()
            e = db.get(models.Case, cid).person.education_info
        check("فارغ‌التحصیلی: رشته/دانشگاه/تاریخ کاردانی پر شد", e.get("kardani_major") == "حسابداری" and e.get("kardani_place") == "واحد ۲۵"
              and e.get("kardani_date") == "1404/06", e)
        check("فارغ‌التحصیلی: مقدار دستی دست نخورد", e.get("kardani_gpa") == "14.00", e)

        dq = c.get("/data-quality").json()
        rows = dq["sections"].get("edu_missing", [])
        check("اصلاح داده: سوابق تحصیلی ناقص", any("دیپلم" in (x["detail"] or "") or "کاردانی" in (x["detail"] or "") for x in rows)
              and "edu_missing" in dq["counts"], rows[:3])

    print("\nنتیجه:", "همه درست" if not FAILED else f"{len(FAILED)} خطا: {FAILED}")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

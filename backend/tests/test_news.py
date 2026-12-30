"""
تست اطلاعیه‌های سنجش (D-82) بدون اینترنت: صفحه‌های سایت با HTML ساختگی جایگزین می‌شوند.

اجرا (از پوشه‌ی backend):
    python -m tests.test_news
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_news_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"  # در تست، پایش پس‌زمینه خاموش
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app import news_service  # noqa: E402
from app.main import app  # noqa: E402
from app.services import today_jalali  # noqa: E402

Y, M, D = today_jalali()
SOON = f"{Y:04d}/{M:02d}/{min(D + 3, 29) if D <= 26 else D:02d}"  # چند روز بعد (همان ماه)

HOME_V1 = f"""<html><body><ul>
<li><a href="/fa-IR/sanjesh/4936/news/view/2001/11370/Staging">تمديد مهلت ثبت‌نام آزمون کاردانی به کارشناسی ناپیوسته سال {Y}</a> {Y}/{M:02d}/{D:02d}</li>
<li><a href="/fa-IR/sanjesh/4936/news/view/2002/11370/Staging">اطلاعیه آزمون وکالت مرکز وکلا سال {Y}</a></li>
<li><a href="/fa-IR/sanjesh/4936/page/contact">تماس با سازمان سنجش آموزش کشور</a></li>
</ul></body></html>"""
HOME_V2 = HOME_V1.replace("</ul>", f"""<li><a href="/fa-IR/sanjesh/4936/news/view/2003/11370/Staging">زمان اعلام نتایج آزمون کارشناسی ارشد ناپیوسته سال {Y}</a></li></ul>""")
DETAIL = {
    "2001": f"<html><body><nav>منو</nav><h1>تمدید مهلت ثبت نام آزمون کاردانی به کارشناسی ناپیوسته سال {Y}</h1><p>مهلت ثبت‌نام تا {SOON} تمدید شد.</p></body></html>",
    "2002": "<html><body><h1>اطلاعیه وکالت</h1></body></html>",
    "2003": "<html><body><h1>زمان اعلام نتایج</h1><p>نتایج اواخر ماه اعلام می‌شود.</p></body></html>",
}
STATE = {"home": HOME_V1, "fail": False}


def fake_fetch(url: str) -> str:
    if STATE["fail"]:
        raise OSError("connection refused")
    for k, v in DETAIL.items():
        if f"/view/{k}/" in url:
            return v
    return STATE["home"]


FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else extra)
    if not cond:
        FAILED.append(name)


def main():
    news_service.fetch_html = fake_fetch
    with TestClient(app) as c:
        s = c.post("/auth/setup", json={"full_name": "مدیر سامانه", "username": "admin", "password": "secret1"}).json()
        c.headers["Authorization"] = "Bearer " + s["token"]
        src = c.get("/news/sources").json()
        check("منبع‌های پیش‌فرض: صفحه‌های آزمون سنجش + علمی‌کاربردی (D-100، D-195)",
              len(src) == 6 and "sanjesh.org/fa-IR/sanjesh/4926/" in src[0]["url"] and any("uast.ac.ir" in x["url"] for x in src), src)
        for x in src[1:]:  # بقیه‌ی تست فقط با صفحه‌ی ساختگی سنجش
            c.patch(f"/news/sources/{x['id']}", json={"enabled": False})

        r = c.post("/news/refresh").json()
        check("بررسی اول: ۲ خبر تازه", r["new"] == 2, r)
        lst = c.get("/news", params={"filter": "all"}).json()
        check("D-195: وکالت در «کنار گذاشته‌شده»", c.get("/news", params={"filter": "hidden"}).json()["total"] == 1)
        check("همه‌ی خبرها", lst["total"] == 2, lst)
        rel = c.get("/news").json()
        check("فقط مرتبط‌ها (وکالت حذف)", rel["total"] == 1 and "کاردانی" in rel["items"][0]["title"], rel)
        it = rel["items"][0]
        check("برچسب تمدید + مقطع ۰۳", "تمدید" in it["topics"] and it["levels"] == ["03"] and it["urgent"], it)
        check("مهلت از متن صفحه‌ی خبر", it["key_date"] == SOON and it["days_left"] is not None, it)
        check("تاریخ انتشار از کنار لینک", it["published_date"] == f"{Y}/{M:02d}/{D:02d}", it)

        r = c.post("/news/refresh").json()
        check("بررسی دوباره: تکراری ذخیره نمی‌شود", r["new"] == 0, r)
        STATE["home"] = HOME_V2
        r = c.post("/news/refresh").json()
        check("خبر جدید سایت پیدا شد", r["new"] == 1, r)

        s = c.get("/news/summary").json()
        check("خلاصه: ۲ مهم خوانده‌نشده", s["unread_important"] == 2 and s["unread_urgent"] == 2, s)
        check("خلاصه: مهلت پیشِ رو", any(u["key_date"] == SOON for u in s["upcoming"]), s["upcoming"])
        check("آخرین بررسی موفق ثبت شد", s["last_ok_at"] is not None and not s["errors"], s)

        nid = s["important"][0]["id"]
        check("خوانده شد", c.post(f"/news/{nid}/read").json()["read_at"] is not None)
        check("یک مهم خوانده‌نشده ماند", c.get("/news/summary").json()["unread_important"] == 1)
        check("ارشد با فیلتر مقطع", c.get("/news", params={"level": "04"}).json()["total"] == 1)
        check("جستجو", c.get("/news", params={"q": "تمديد"}).json()["total"] == 1)

        STATE["fail"] = True
        r = c.post("/news/refresh").json()
        check("قطع اینترنت: خطا ثبت می‌شود، سامانه نمی‌افتد", r["results"][0]["ok"] is False)
        s = c.get("/news/summary").json()
        check("خطا در خلاصه دیده می‌شود", len(s["errors"]) == 1 and "connection" in s["errors"][0]["error"], s)
        STATE["fail"] = False

        r = c.post("/news/sources", json={"name": "سایت تست", "url": "https://example.ir/", "item_pattern": "([bad"})
        check("الگوی خراب رد می‌شود", r.status_code == 422, r.text)
        r = c.post("/news/sources", json={"name": "سایت تست", "url": "https://example.ir/", "enabled": False})
        check("منبع دوم اضافه شد", r.status_code == 200, r.text)
        check("خاموش/روشن منبع", c.patch(f"/news/sources/{r.json()['id']}", json={"enabled": True}).json()["enabled"] is True)
        check("همه خوانده شد", c.post("/news/read-all").json()["marked"] >= 1)

        per = c.post("/sanjesh/periods", json={"title": "لیست سنجش بهمن", "season": "بهمن"}).json()
        p2 = c.patch(f"/sanjesh/periods/{per['id']}", json={"results_announce_at": "2026-11-01T10:00:00"})
        check("تمدید/جابه‌جایی زمان اعلام نتایج", p2.status_code == 200 and p2.json()["results_announce_at"].startswith("2026-11-01"), p2.text)

    print()
    if FAILED:
        print("شکست:", FAILED)
        sys.exit(1)
    print("همه‌ی تست‌های اطلاعیه موفق بود ✔")


if __name__ == "__main__":
    main()

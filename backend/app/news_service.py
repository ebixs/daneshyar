"""
پایش آنلاین اطلاعیه‌های سازمان سنجش (D-82).

Backend روی کامپیوتر موسسه (داخل ایران) اجرا می‌شود و خودش صفحه‌های منبع را
می‌خواند؛ سایت سنجش معمولاً از خارج ایران باز نمی‌شود، پس این کار باید همین‌جا
انجام شود.

- هر NEWS_POLL_MINUTES دقیقه (پیش‌فرض ۳۰؛ ۰ = خاموش) یک بار در پس‌زمینه.
- دکمه‌ی «بررسی همین حالا» در سامانه (POST /news/refresh).
- برای خبرهای تازه، صفحه‌ی خود خبر هم خوانده می‌شود تا تاریخ‌ها (مثلاً مهلت
  تمدیدشده) و چند خط متن پیدا شود (حداکثر NEWS_DETAIL_LIMIT خبر در هر دور).

تنظیمات محیطی:
  NEWS_POLL_MINUTES   فاصله‌ی بررسی خودکار (دقیقه)، پیش‌فرض 30
  NEWS_DETAIL_LIMIT   سقف خواندن صفحه‌ی خبرهای تازه در هر دور، پیش‌فرض 15
  NEWS_INSECURE_SSL   1 = گواهی SSL سایت بررسی نشود (اگر گواهی سایت مشکل داشت)
  HTTPS_PROXY         اگر اینترنت موسسه از پراکسی می‌گذرد (خودکار خوانده می‌شود)
"""
from __future__ import annotations

import logging
import os
import re
import ssl
import threading
import time
import urllib.request
from datetime import datetime
from html.parser import HTMLParser

from sqlalchemy.orm import Session

from . import models, services
from .engines import news_engine as ne

log = logging.getLogger("news")

SANJESH = "https://www.sanjesh.org/fa-IR/sanjesh/"
# D-195: صفحه‌ی اول سنجش فقط منو بود (۳ لینک بی‌ربط)؛ اطلاعیه‌های واقعی در صفحه‌ی هر آزمون است.
# «hint»: آزمونِ همان صفحه — خبر آن صفحه لازم نیست اسم دوره را در عنوان تکرار کند.
# سراسری hint ندارد: از آن فقط خبرهای غیرانتفاعی / پذیرش با سوابق تحصیلی (به عنوان) می‌آید.
DEFAULT_SOURCES = [
    {"name": "سنجش — کاردانی به کارشناسی ناپیوسته", "url": SANJESH + "4926/", "hint": "کاردانی به کارشناسی ناپیوسته"},
    {"name": "سنجش — دانشگاه جامع علمی‌کاربردی", "url": SANJESH + "4928/", "hint": "علمی کاربردی"},
    {"name": "سنجش — کاردانی ملی مهارت و موسسات غیردولتی", "url": SANJESH + "4927/", "hint": "کاردانی غیردولتی"},
    {"name": "سنجش — کارشناسی ارشد", "url": SANJESH + "4925/", "hint": "کارشناسی ارشد"},
    {"name": "سنجش — سراسری (فقط غیرانتفاعی و سوابق تحصیلی)", "url": SANJESH + "4924/", "hint": ""},
    {"name": "دانشگاه جامع علمی‌کاربردی", "url": "https://www.uast.ac.ir/", "hint": ""},  # D-100
]
OLD_HOME = "https://www.sanjesh.org/"
HINTS = {s["url"]: s["hint"] for s in DEFAULT_SOURCES}

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
TIMEOUT = 25
_lock = threading.Lock()  # دو بررسی هم‌زمان (دکمه + زمان‌بندی) روی هم نیفتند


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


# ---------------------------------------------------------------- شبکه

def fetch_html(url: str) -> str:
    ctx = ssl.create_default_context()
    if os.getenv("NEWS_INSECURE_SSL") == "1":
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "fa-IR,fa;q=0.9"})
    with urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx) as r:
        raw = r.read(3_000_000)
        charset = r.headers.get_content_charset()
    if not charset:
        m = re.search(rb'charset=["\']?([\w-]+)', raw[:3000], re.IGNORECASE)
        charset = m.group(1).decode() if m else "utf-8"
    try:
        return raw.decode(charset, errors="strict")
    except (LookupError, UnicodeDecodeError):
        for enc in ("utf-8", "windows-1256"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", errors="replace")


class _TextOnly(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self._skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "nav", "header", "footer", "title"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "nav", "header", "footer", "title"):
            self._skip = max(0, self._skip - 1)

    def handle_data(self, data):
        if not self._skip and data.strip():
            self.parts.append(data)


# D-195: تاریخ‌های قالب سایت (تاریخ امروز در سربرگ، «آخرین بروزرسانی سایت» در پانویس) مهلت خبر نیستند
_WEEKDAYS = "شنبه|یکشنبه|دوشنبه|سه شنبه|چهارشنبه|پنجشنبه|پنج شنبه|جمعه"
_CHROME = [
    re.compile(r"(?:" + _WEEKDAYS + r")\s*[,،]?\s*[\d۰-۹]{1,2}\s*(?:" + "|".join(ne.MONTHS) + r")\s*[\d۰-۹]{4}"),
    re.compile(r"آخرین (?:بروزرسانی|به روزرسانی|بروز رسانی)[^\d۰-۹]{0,20}[\d۰-۹/:\s]{8,20}"),
    re.compile(r"آمار بازدید.*$"),
]


def _strip_chrome(text: str) -> str:
    for rx in _CHROME:
        text = rx.sub(" ", text)
    return text


def _squash(s: str) -> str:
    return re.sub(r"[\s\-–]+", "", s)


def page_text(html: str, title: str) -> str:
    """متن اصلی صفحه‌ی خبر: از جایی که عنوان خبر آمده به بعد، حداکثر ۱۵۰۰ نویسه (بدون تاریخ‌های قالب سایت)."""
    p = _TextOnly()
    p.feed(html)
    text = _strip_chrome(ne.norm(" ".join(p.parts)))
    full = ne.norm(title)
    # عنوان در صفحه ممکن است با فاصله/خط‌تیره‌ی کمی متفاوت آمده باشد («علمی- کاربردی» / «علمی - کاربردی»)
    squashed, pos = [], []
    for i, ch in enumerate(text):
        if not (ch.isspace() or ch in "-–"):
            squashed.append(ch)
            pos.append(i)
    sq, key = "".join(squashed), _squash(full)
    for n in (len(key), 40, 25):
        k = key[:n]
        j = sq.find(k) if k else -1
        if j >= 0:
            end = pos[j + len(k) - 1] + 1
            return text[end:].strip(" :-–.")[:1500]
    return text[:1500]


# ---------------------------------------------------------------- ذخیره

def seed_sources(db: Session) -> None:
    """منبع‌های پیش‌فرض؛ منبع تازه به دیتابیس قدیمی هم اضافه می‌شود.
    D-195: وقتی صفحه‌های آزمون‌های سنجش اضافه می‌شوند، صفحه‌ی اول سنجش (فقط منو) خاموش می‌شود."""
    have = {u for (u,) in db.query(models.NewsSource.url).all()}
    added = False
    for s in DEFAULT_SOURCES:
        if s["url"] not in have:
            db.add(models.NewsSource(name=s["name"], url=s["url"], enabled=True))
            added = added or s["url"].startswith(SANJESH)
    if added:
        for src in db.query(models.NewsSource).filter_by(url=OLD_HOME, enabled=True):
            src.enabled = False
    db.commit()
    reclassify_all(db)


def reclassify_all(db: Session) -> int:
    """D-195: قاعده‌ی «لازم» روی خبرهای قبلی هم (مثلاً ۱۵۰ خبر روابط‌عمومی علمی‌کاربردی کنار می‌روند)."""
    today = services.today_jalali_str()
    urls = {s.id: s.url for s in db.query(models.NewsSource)}
    n = 0
    for item in db.query(models.NewsItem):
        before = (item.relevant, item.important, item.urgent)
        _apply_classification(item, today, HINTS.get(urls.get(item.source_id), ""))
        n += before != (item.relevant, item.important, item.urgent)
    db.commit()
    return n


_META_DATE = re.compile(r"تاریخ\s*:\s*(1[34]\d{2})/(\d{1,2})/(\d{1,2})")  # «ساعت : … تاریخ : 1405/09/04 کد خبر»


def _apply_classification(item: models.NewsItem, today: str, hint: str = "") -> None:
    text = _strip_chrome(ne.to_en_digits(ne.norm(item.summary or "")))  # D-195: خلاصه‌های قدیمی تاریخ سربرگ سایت را داشتند
    m = _META_DATE.search(text)
    if m:  # تاریخ انتشار خبر است، نه مهلت
        if not item.published_date:
            item.published_date = f"{int(m.group(1)):04d}/{int(m.group(2)):02d}/{int(m.group(3)):02d}"
        text = _META_DATE.sub(" ", text)
    c = ne.classify(item.title, text, hint)
    item.topics, item.exams, item.levels = c.topics, c.exams, c.levels
    item.relevant, item.important, item.urgent = c.relevant, c.important, c.urgent
    year = int(today[:4])
    dates = ne.find_dates(f"{item.title} {text}", year)
    item.dates = dates
    item.key_date = ne.pick_key_date(dates, today)


def check_source(db: Session, source: models.NewsSource, fetch=None, detail_limit: int | None = None) -> dict:
    """یک منبع را بررسی می‌کند؛ خبرهای تازه را ذخیره و تعدادشان را برمی‌گرداند."""
    fetch = fetch or fetch_html
    detail_limit = _int_env("NEWS_DETAIL_LIMIT", 15) if detail_limit is None else detail_limit
    now = services.now_tehran().replace(tzinfo=None)
    today = services.today_jalali_str()
    source.last_checked_at = now
    try:
        html = fetch(source.url)
        raw = ne.extract_items(html, source.url, source.item_pattern or None)
        if not raw:  # D-100: فهرست با جاوااسکریپت ساخته می‌شود؟ RSS خود سایت
            for feed in ne.rss_links(html, source.url)[:2]:
                try:
                    raw = ne.extract_feed(fetch(feed), source.url)
                except Exception as fe:
                    log.info("news feed %s failed: %s", feed, fe)
                if raw:
                    break
        if not raw:
            links = html.lower().count("<a ")
            raise ValueError(f"صفحه باز شد ولی خبری در آن پیدا نشد ({links} لینک). "
                             "اگر سایت آدرس تازه‌ای برای فهرست اطلاعیه‌ها دارد، همان را در «منبع‌ها» بگذارید")
    except Exception as e:  # شبکه/SSL/… — خطا ذخیره و نمایش داده می‌شود، سامانه نمی‌خوابد
        source.last_error = f"{type(e).__name__}: {e}"[:500]
        db.commit()
        log.warning("news source %s failed: %s", source.url, source.last_error)
        return {"source": source.name, "ok": False, "error": source.last_error, "found": 0, "new": 0}

    known = {u for (u,) in db.query(models.NewsItem.url).filter(models.NewsItem.url.in_([r.url for r in raw])).all()}
    new_items = []
    for r in raw:
        if r.url in known:
            continue
        item = models.NewsItem(source_id=source.id, url=r.url, title=r.title, first_seen_at=now)
        found = ne.find_dates(r.context, int(today[:4]))
        item.published_date = found[0] if found and found[0] <= today else None
        _apply_classification(item, today, HINTS.get(source.url, ""))
        db.add(item)
        new_items.append(item)

    # صفحه‌ی خود خبرهای تازه: تاریخ مهلت/اعلام و چند خط متن (اول مهم‌ها)
    for item in sorted((i for i in new_items if i.relevant), key=lambda i: (not i.urgent, not i.important))[:detail_limit]:
        try:
            item.summary = page_text(fetch(item.url), item.title)
            _apply_classification(item, today, HINTS.get(source.url, ""))
        except Exception as e:
            log.info("news detail %s failed: %s", item.url, e)

    source.last_ok_at = now
    source.last_error = None
    source.last_found = len(raw)
    db.commit()
    return {"source": source.name, "ok": True, "error": None, "found": len(raw), "new": len(new_items)}


def check_all(db: Session, fetch=None) -> list[dict]:
    with _lock:
        sources = db.query(models.NewsSource).filter_by(enabled=True).all()
        return [check_source(db, s, fetch) for s in sources]


def refresh_key_dates(db: Session) -> None:
    """هر روز «نزدیک‌ترین تاریخ پیشِ رو» دوباره حساب می‌شود (تاریخ گذشته → بعدی)."""
    today = services.today_jalali_str()
    for item in db.query(models.NewsItem).filter(models.NewsItem.key_date.is_not(None), models.NewsItem.key_date < today):
        item.key_date = ne.pick_key_date(item.dates or [], today)
    db.commit()


# ---------------------------------------------------------------- پس‌زمینه

def start_poller(session_factory) -> threading.Thread | None:
    minutes = _int_env("NEWS_POLL_MINUTES", 30)
    if minutes <= 0:
        return None

    def loop():
        time.sleep(5)  # بگذار سرور کامل بالا بیاید
        while True:
            try:
                with session_factory() as db:
                    check_all(db)
                    refresh_key_dates(db)
            except Exception:  # هرگز ترد را نکش
                log.exception("news poll failed")
            time.sleep(minutes * 60)

    t = threading.Thread(target=loop, name="sanjesh-news", daemon=True)
    t.start()
    return t



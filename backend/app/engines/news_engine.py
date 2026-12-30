"""
موتور اطلاعیه‌های سنجش (D-82) — منطق خالص، بدون شبکه و دیتابیس.

  - extract_items(html, base_url, item_pattern): از HTML یک صفحه‌ی فهرست اخبار،
    لینک‌های خبر را با عنوانشان بیرون می‌کشد. به ساختار دقیق سایت وابسته نیست:
    هر <a> که آدرسش با الگوی خبر جور باشد و متن معنادار داشته باشد، خبر است.
  - classify(title, text): برچسب موضوع (تمدید، نتایج، ثبت‌نام، …)، آزمون‌های
    مرتبط با موسسه و «مهم» بودن.
  - find_dates / pick_key_date / days_until: تاریخ‌های شمسی داخل متن خبر و نزدیک‌ترین
    تاریخ پیشِ رو (مثلاً «مهلت ثبت‌نام تا ۲۵ مهر» → ۱۴۰۵/۰۷/۲۵).

اجرای خودآزمایی:  python -m app.engines.news_engine
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, urlunsplit

# ---------------------------------------------------------------- متن

_FA_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_CHARS = str.maketrans({"ي": "ی", "ك": "ک", "‌": " ", " ": " ", "ـ": ""})


def norm(text: str) -> str:
    """ی/ک عربی، نیم‌فاصله و فاصله‌های اضافه را یکدست می‌کند؛ ارقام دست نمی‌خورند."""
    return " ".join((text or "").translate(_CHARS).split())


def to_en_digits(text: str) -> str:
    return (text or "").translate(_FA_DIGITS)


# ---------------------------------------------------------------- استخراج لینک‌ها

DEFAULT_ITEM_PATTERN = (r"/news/view/|[?&]newsid=|/news/\d+|print\.aspx\?id=\d+|shownews"
                        # D-100: سایت تازه‌ی سنجش و دانشگاه جامع علمی‌کاربردی و سایت‌های خبری رایج
                        r"|/news/|/akhbar|/khabar|/notice|/notif|/elan|/announcement|/ettelaieh|/etelaie|/post/|/posts/"
                        r"|newsdetail|/fa/news|[?&](id|nid|pid|itemid)=\d+")
# اگر الگوی آدرس چیزی پیدا نکرد: لینک‌های داخل سایت با عنوان بلند که این کلمه‌ها را دارند هم خبرند
NEWS_WORDS = ("اطلاعیه", "ثبت نام", "ثبتنام", "نتایج", "نتیجه", "آزمون", "پذیرش", "تمدید", "انتخاب رشته", "کاردانی",
              "کارشناسی", "کنکور", "داوطلب", "ظرفیت", "کارت ورود", "مهلت", "اعلام", "دفترچه")
MIN_TITLE_LEN = 12

_SKIP_TITLES = {"ادامه مطلب", "بیشتر", "مشاهده", "ادامه", "اطلاعات بیشتر", "آرشیو", "آرشیو اخبار", "همه اخبار"}


@dataclass
class RawItem:
    url: str
    title: str
    context: str = ""  # متن اطراف لینک (مثلاً تاریخ کنار عنوان)


@dataclass
class _Anchor:
    href: str
    text: list[str] = field(default_factory=list)
    title_attr: str = ""


class _LinkParser(HTMLParser):
    """همه‌ی <a href> ها با متنشان + متن بلوک دربرگیرنده (li/tr/div/article)."""

    BLOCKS = {"li", "tr", "article", "div", "p", "td", "section"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.anchors: list[tuple[_Anchor, int]] = []
        self._open: list[_Anchor] = []
        self._block_stack: list[list[str]] = [[]]
        self._block_of_anchor: dict[int, list[str]] = {}
        self._skip = 0  # داخل script/style

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style", "noscript"):
            self._skip += 1
        elif tag in self.BLOCKS:
            self._block_stack.append([])
        elif tag == "a" and a.get("href"):
            anchor = _Anchor(href=a["href"], title_attr=a.get("title") or "")
            self._open.append(anchor)
            self.anchors.append((anchor, id(self._block_stack[-1])))
            self._block_of_anchor[id(anchor)] = self._block_stack[-1]

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self._skip = max(0, self._skip - 1)
        elif tag in self.BLOCKS and len(self._block_stack) > 1:
            done = self._block_stack.pop()
            self._block_stack[-1].extend(done)  # متن بلوک بچه در بلوک پدر هم هست
        elif tag == "a" and self._open:
            self._open.pop()

    def handle_data(self, data):
        if self._skip:
            return
        if self._open:
            self._open[-1].text.append(data)
        self._block_stack[-1].append(data)

    def context_of(self, anchor: _Anchor) -> str:
        return norm(" ".join(self._block_of_anchor.get(id(anchor), [])))[:400]


def canonical_url(url: str) -> str:
    """برای تشخیص تکراری: بدون fragment، بدون / انتهایی، host با حروف کوچک."""
    p = urlsplit(url.strip())
    path = p.path.rstrip("/") or "/"
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), path, p.query, ""))


def extract_items(html: str, base_url: str, item_pattern: str | None = None, same_site: bool = True) -> list[RawItem]:
    """لینک‌های خبر یک صفحه، به ترتیب ظاهر شدن و بدون تکرار."""
    rx = re.compile(item_pattern or DEFAULT_ITEM_PATTERN, re.IGNORECASE)
    base_host = urlsplit(base_url).netloc.lower().removeprefix("www.")
    parser = _LinkParser()
    parser.feed(html or "")
    parser.close()

    seen: dict[str, RawItem] = {}
    loose: dict[str, RawItem] = {}  # بدون الگوی آدرس، فقط با کلمه‌ی خبری در عنوان
    for anchor, _ in parser.anchors:
        href = anchor.href.strip()
        if href.startswith(("javascript:", "mailto:", "tel:", "#")):
            continue
        url = canonical_url(urljoin(base_url, href))
        host = urlsplit(url).netloc.lower().removeprefix("www.")
        if same_site and not (host == base_host or host.endswith("." + base_host)):
            continue
        title = norm(" ".join(anchor.text)) or norm(anchor.title_attr)
        if len(title) < MIN_TITLE_LEN or title in _SKIP_TITLES:
            # عنوان کوتاه («ادامه مطلب») اگر قبلاً عنوان بهتری داشته، نگه داشته می‌شود
            continue
        target = seen if rx.search(url) else loose
        if target is loose and (len(title) < 20 or not any(w in title for w in NEWS_WORDS)):
            continue
        if url in target and len(target[url].title) >= len(title):
            continue
        target[url] = RawItem(url=url, title=title[:500], context=parser.context_of(anchor))
    if item_pattern is None and not seen:
        for u, it in loose.items():
            seen.setdefault(u, it)
    return list(seen.values())


_RSS_LINK = re.compile(r'<link[^>]+type=["\']application/(?:rss|atom)\+xml["\'][^>]*>', re.IGNORECASE)


def rss_links(html: str, base_url: str) -> list[str]:
    """آدرس RSS/Atom که صفحه خودش معرفی کرده (برای سایت‌هایی که فهرست خبرشان با جاوااسکریپت ساخته می‌شود)."""
    out = []
    for tag in _RSS_LINK.findall(html or ""):
        m = re.search(r'href=["\']([^"\']+)["\']', tag, re.IGNORECASE)
        if m:
            out.append(urljoin(base_url, m.group(1)))
    return out


def extract_feed(xml: str, base_url: str) -> list[RawItem]:
    """خبرهای RSS/Atom (عنوان، لینک، تاریخ)."""
    import xml.etree.ElementTree as ET

    try:
        root = ET.fromstring(xml.encode("utf-8") if isinstance(xml, str) else xml)
    except ET.ParseError:
        return []
    items = []
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        title = link = date = ""
        for ch in el:
            t = ch.tag.split("}")[-1]
            if t == "title":
                title = norm("".join(ch.itertext()))
            elif t == "link":
                link = (ch.text or ch.get("href") or "").strip()
            elif t in ("pubDate", "published", "updated", "date"):
                date = (ch.text or "").strip()
        if title and link:
            items.append(RawItem(url=canonical_url(urljoin(base_url, link)), title=title[:500], context=date))
    return items


# ---------------------------------------------------------------- دسته‌بندی

# موضوع خبر: (برچسب، الگوها). ترتیب مهم نیست؛ یک خبر چند برچسب می‌تواند داشته باشد.
TOPICS: list[tuple[str, tuple[str, ...]]] = [
    ("تمدید", ("تمدید",)),
    ("نتایج", ("نتایج", "نتیجه", "اسامی پذیرفته", "پذیرفته شدگان", "کارنامه")),
    ("ثبت‌نام", ("ثبت نام", "ثبتنام")),
    ("انتخاب رشته", ("انتخاب رشته",)),
    ("کارت ورود", ("کارت ورود", "کارت شرکت")),
    ("برگزاری آزمون", ("زمان برگزاری", "برگزاری آزمون", "زمان آزمون")),
    ("ویرایش اطلاعات", ("ویرایش", "اصلاح اطلاعات")),
    ("ظرفیت تکمیلی", ("ظرفیت تکمیلی", "ظرفیت مانده", "پذیرش مجدد")),
    ("دفترچه", ("دفترچه", "راهنمای ثبت نام", "راهنمای انتخاب رشته")),
]
URGENT_TOPICS = {"تمدید", "نتایج"}
IMPORTANT_TOPICS = URGENT_TOPICS | {"ثبت‌نام", "انتخاب رشته", "ظرفیت تکمیلی", "کارت ورود", "برگزاری آزمون"}

# آزمون‌های مرتبط با موسسه → مقطع داخلی (D-07). «کاردانی به کارشناسی ناپیوسته» نام
# آزمون سازمان سنجش است (ورود به کارشناسی ناپیوسته)، نه نام پرونده‌های ما.
EXAMS: list[tuple[str, str, tuple[str, ...]]] = [
    ("کارشناسی ناپیوسته", "03", ("کاردانی به کارشناسی", "کارشناسی ناپیوسته")),
    ("کارشناسی ارشد", "04", ("کارشناسی ارشد", "ارشد ناپیوسته")),
    ("کاردانی", "02", ("کاردانی نظام جدید", "کاردانی فنی", "کاردانی پیوسته", "دوره های کاردانی", "دوره کاردانی", "مقطع کاردانی")),
    ("سراسری / کارشناسی پیوسته", "06", ("آزمون سراسری", "کنکور سراسری", "سراسری", "کارشناسی پیوسته", "صرفا بر اساس سوابق", "صرفاً بر اساس سوابق")),
    ("فنی و حرفه‌ای / علمی‌کاربردی", "", ("فنی و حرفه ای", "علمی کاربردی", "علمی-کاربردی")),
    ("دانشگاه آزاد / غیرانتفاعی", "", ("غیرانتفاعی", "غیر انتفاعی", "دانشگاه آزاد")),
]
# خبرهایی که برای موسسه ربط ندارند (اگر هیچ آزمون مرتبطی هم در متن نباشد)
UNRELATED = ("وکالت", "قضات", "استخدام", "کارشناسان رسمی", "دکتری", "دستیاری", "پزشکی", "زبان انگلیسی", "تافل", "آزمون زبان", "المپیاد")


# D-195: فقط خبرهای لازم برای کارشناس‌ها — «مرتبط» یعنی عنوانِ خبر هر دو را داشته باشد:
#   (الف) کاری از روند پذیرش (ثبت‌نام، تمدید، مهلت، نتایج، انتخاب رشته، کارنامه، پذیرفته‌شدگان، …)
#   (ب) یکی از دوره‌های موسسه (کاردانی، ناپیوسته، علمی‌کاربردی، غیرانتفاعی/غیردولتی، ارشد، پذیرش با سوابق تحصیلی)
# و هیچ‌کدام از موضوع‌های بی‌ربط (دکتری، استخدام، المپیاد، تجلیل، تفاهم‌نامه، …) را نداشته باشد.
# فقط عنوان ملاک است: متن خبرهای خبری/روابط‌عمومی هم پر از «ثبت نام» و «نتیجه» است.
ACTIONS = ("ثبت نام", "ثبتنام", "نتایج", "نتیجه", "اسامی", "پذیرفته", "کارنامه", "انتخاب رشته", "تمدید", "مهلت",
           "کارت ورود", "کارت شرکت", "زمان برگزاری", "برگزاری آزمون", "زمان آزمون", "ظرفیت تکمیلی", "ظرفیت مانده",
           "پذیرش مجدد", "دفترچه", "معرفی شدگان", "معرفی شده", "ویرایش", "رشته محل", "مصاحبه")
TARGETS = ("کاردانی", "ناپیوسته", "کارشناسی حرفه ای", "مهندسی فناوری", "علمی کاربردی", "غیرانتفاعی", "غیر انتفاعی",
           "غیردولتی", "غیر دولتی", "کارشناسی ارشد", "سوابق تحصیلی", "کارشناسی پیوسته")
EXCLUDE = ("دکتری", "دکترای", "استخدام", "وکالت", "قضات", "کارشناسان رسمی", "دستیاری", "المپیاد", "خوارزمی", "مدال",
           "تجلیل", "گزارش تصویری", "رتبه های برتر", "فهرست دروس", "کتاب های منبع", "تفاهم نامه", "مسابقات", "مقاله",
           "نمایشگاه", "جشنواره", "همایش", "دیدار", "شهید", "زبان انگلیسی", "تافل", "آزمون زبان", "دانش آموزی")


def is_needed(title: str, hint: str = "") -> bool:
    """D-195: خبر برای کارشناس‌ها لازم است؟ hint = آزمونِ منبع (صفحه‌ی همان آزمون در سایت سنجش)."""
    t = " ".join(norm(title).replace("-", " ").replace("‌", " ").split())
    if _has(t, EXCLUDE) or not _has(t, ACTIONS):
        return False
    return _has(t, TARGETS) or bool(hint)


@dataclass
class Classification:
    topics: list[str]
    exams: list[str]
    levels: list[str]
    relevant: bool
    important: bool
    urgent: bool


def _has(text: str, words) -> bool:
    return any(w in text for w in words)


def classify(title: str, text: str = "", hint: str = "") -> Classification:
    t = norm(f"{title} {text}")
    # «کاردانی به کارشناسی» نباید برچسب «کاردانی» خالی هم بگیرد
    topics = [label for label, words in TOPICS if _has(t, words)]
    exams, levels = [], []
    t_no_naps = t.replace("کاردانی به کارشناسی", "")  # آزمون ناپیوسته، نه آزمون کاردانی
    for label, level, words in EXAMS:
        if _has(t_no_naps if level == "02" else t, words):
            exams.append(label)
            if level:
                levels.append(level)
    if "کارشناسی ناپیوسته" in exams and "سراسری / کارشناسی پیوسته" in exams and "سراسری" not in t.replace("کاردانی به کارشناسی", ""):
        exams.remove("سراسری / کارشناسی پیوسته")
        levels = [l for l in levels if l != "06"]
    relevant = is_needed(title, hint)  # D-195: سخت‌گیرانه، فقط از روی عنوان
    important = relevant and bool(set(topics) & IMPORTANT_TOPICS)
    urgent = relevant and bool(set(topics) & URGENT_TOPICS)
    return Classification(topics, exams, sorted(set(levels)), relevant, important, urgent)


# ---------------------------------------------------------------- تاریخ‌ها

MONTHS = {
    "فروردین": 1, "اردیبهشت": 2, "خرداد": 3, "تیر": 4, "مرداد": 5, "امرداد": 5, "شهریور": 6,
    "مهر": 7, "آبان": 8, "آذر": 9, "دی": 10, "بهمن": 11, "اسفند": 12,
}
_NUMERIC = re.compile(r"(1[34]\d{2})\s*[/\-.]\s*(\d{1,2})\s*[/\-.]\s*(\d{1,2})")
_TEXTUAL = re.compile(r"(\d{1,2})\s*(?:ام)?\s*(" + "|".join(MONTHS) + r")(?:\s*ماه)?(?:\s*(?:سال)?\s*(1[34]\d{2}))?")


def _valid(y: int, m: int, d: int) -> bool:
    return 1300 <= y <= 1499 and 1 <= m <= 12 and 1 <= d <= (31 if m <= 6 else 30)


def find_dates(text: str, default_year: int) -> list[str]:
    """همه‌ی تاریخ‌های شمسی متن، به شکل YYYY/MM/DD (بدون تکرار، به ترتیب ظاهر)."""
    t = to_en_digits(norm(text))
    out: list[str] = []
    for m in _NUMERIC.finditer(t):
        y, mo, d = map(int, m.groups())
        if _valid(y, mo, d):
            out.append(f"{y:04d}/{mo:02d}/{d:02d}")
    for m in _TEXTUAL.finditer(t):
        d, month, y = int(m.group(1)), MONTHS[m.group(2)], int(m.group(3) or default_year)
        if _valid(y, month, d):
            out.append(f"{y:04d}/{month:02d}/{d:02d}")
    return list(dict.fromkeys(out))


def pick_key_date(dates: list[str], today: str) -> str | None:
    """نزدیک‌ترین تاریخ امروز یا بعد از آن (مهلت/زمان پیشِ رو)؛ اگر نبود None."""
    upcoming = sorted(d for d in dates if d >= today)
    return upcoming[0] if upcoming else None


def jalali_to_gregorian(jy: int, jm: int, jd: int) -> tuple[int, int, int]:
    """تبدیل استاندارد شمسی → میلادی (بدون کتابخانه‌ی جانبی)."""
    jy += 1595
    days = -355668 + 365 * jy + (jy // 33) * 8 + ((jy % 33) + 3) // 4 + jd + ((jm - 1) * 31 if jm < 7 else (jm - 7) * 30 + 186)
    gy = 400 * (days // 146097)
    days %= 146097
    if days > 36524:
        days -= 1
        gy += 100 * (days // 36524)
        days %= 36524
        if days >= 365:
            days += 1
    gy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        gy += (days - 1) // 365
        days = (days - 1) % 365
    gd = days + 1
    leap = (gy % 4 == 0 and gy % 100 != 0) or gy % 400 == 0
    month_days = [0, 31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    gm = 0
    for gm in range(1, 13):
        if gd <= month_days[gm]:
            break
        gd -= month_days[gm]
    return gy, gm, gd


def days_until(jalali: str, today: str) -> int:
    from datetime import date

    a = date(*jalali_to_gregorian(*map(int, jalali.split("/"))))
    b = date(*jalali_to_gregorian(*map(int, today.split("/"))))
    return (a - b).days


# ---------------------------------------------------------------- خودآزمایی

def _selftest() -> None:
    html = """
    <html><head><style>.a{}</style><script>var x='<a href="/news/view/1">x</a>';</script></head><body>
      <ul>
        <li><a href="/fa-IR/sanjesh/4936/news/view/15001/11370/Staging">تمديد مهلت ثبت‌نام آزمون کاردانی به کارشناسی ناپیوسته سال ۱۴۰۵ تا ۲۵ مهر</a>
            <span>۱۴۰۵/۰۷/۲۰</span></li>
        <li><a href="/fa-IR/sanjesh/4936/news/view/15001/11370/Staging#top">ادامه مطلب</a></li>
        <li><a href="https://www.sanjesh.org/fa-IR/sanjesh/4936/news/view/15002/11370/Staging/">اطلاعیه اعلام نتایج آزمون وکالت سال ۱۴۰۵</a></li>
        <li><a href="/fa-IR/sanjesh/4936/page/about">درباره سازمان سنجش آموزش کشور</a></li>
        <li><a href="https://example.com/news/view/9">خبر سایت دیگر با عنوان طولانی</a></li>
        <li><a href="/fa-IR/sanjesh/4936/news/view/15003/11370/Staging">اعلام نتايج نهايي آزمون کارشناسي ارشد ناپيوسته سال ۱۴۰۵</a> 1405/07/18</li>
      </ul>
    </body></html>"""
    items = extract_items(html, "https://www.sanjesh.org/")
    assert [i.url.rsplit("/", 3)[-3] for i in items] == ["15001", "15002", "15003"], items
    assert items[0].title.startswith("تمدید مهلت ثبت نام")  # ي→ی و نیم‌فاصله یکدست شد
    assert "1405/07/20" in to_en_digits(items[0].context)

    c = classify(items[0].title)
    assert "تمدید" in c.topics and "ثبت‌نام" in c.topics and c.levels == ["03"] and c.urgent and c.important, c
    assert "سراسری / کارشناسی پیوسته" not in c.exams
    c = classify("تمدید ثبت نام", "پذیرش دانشجو در دوره های کاردانی به کارشناسی ناپیوسته")
    assert c.exams == ["کارشناسی ناپیوسته"], c
    c = classify(items[1].title)
    assert not c.relevant and not c.important, c  # وکالت ربطی به موسسه ندارد
    c = classify(items[2].title)
    assert c.levels == ["04"] and "نتایج" in c.topics and c.urgent
    c = classify("زمان برگزاری آزمون سراسری سال ۱۴۰۶")
    assert c.levels == ["06"] and not c.relevant  # D-195: سراسریِ عمومی لازم نیست (فقط غیرانتفاعی/سوابق تحصیلی)
    c = classify("زمان برگزاری آزمون سراسری ویژه پذیرش صرفاً بر اساس سوابق تحصیلی")
    assert c.relevant and c.important and not c.urgent, c
    c = classify("پیام تبریک رئیس سازمان به مناسبت روز معلم")
    assert not c.relevant and not c.important  # D-195: خبر عمومی دیگر نمایش داده نمی‌شود

    ds = find_dates("مهلت ثبت‌نام تا ۲۵ مهر ماه تمدید شد؛ نتایج ۱۴۰۵/۰۸/۰۳ اعلام می‌شود. ۳۱ مهر نامعتبر نیست", 1405)
    assert ds == ["1405/08/03", "1405/07/25"], ds
    assert find_dates("۳۱ مهر", 1405) == []  # مهر ۳۰ روزه است
    assert pick_key_date(ds, "1405/07/21") == "1405/07/25"
    assert pick_key_date(["1405/01/01"], "1405/07/21") is None
    assert jalali_to_gregorian(1405, 7, 21) == (2026, 10, 13)
    assert jalali_to_gregorian(1403, 12, 30) == (2025, 3, 20)
    assert days_until("1405/07/25", "1405/07/21") == 4
    assert days_until("1406/01/01", "1405/12/29") == 1
    print("همه‌ی خودآزمایی‌های موتور اطلاعیه موفق بود ✔")




def _selftest_loose() -> None:
    html = ('<a href="/fa/a1">اطلاعیه ثبت نام پذیرش بدون آزمون دوره‌های کاردانی ۱۴۰۵</a>'
            '<a href="/fa/about">درباره دانشگاه جامع علمی کاربردی</a><a href="https://x.com/z">اطلاعیه ثبت نام سایت دیگر خیلی طولانی</a>')
    items = extract_items(html, "https://www.uast.ac.ir/")
    assert [i.url for i in items] == ["https://www.uast.ac.ir/fa/a1"], items
    feed = ('<rss><channel><item><title>تمدید مهلت ثبت نام کاردانی</title><link>https://www.uast.ac.ir/fa/n/5</link>'
            '<pubDate>Sat, 18 Oct 2026</pubDate></item></channel></rss>')
    assert extract_feed(feed, "https://www.uast.ac.ir/")[0].title == "تمدید مهلت ثبت نام کاردانی"
    assert rss_links('<link rel="alternate" type="application/rss+xml" href="/rss">', "https://a.ir/") == ["https://a.ir/rss"]


if __name__ == "__main__":
    _selftest_loose()
    _selftest()

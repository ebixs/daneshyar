"""
عیب‌یابی اطلاعیه‌های سنجش روی کامپیوتر موسسه (D-82).

    python -m app.news_probe                  # سایت سنجش
    python -m app.news_probe https://...      # هر آدرس دیگر

نشان می‌دهد سایت باز شد یا نه، چند خبر شناخته شد و چه لینک‌هایی کنار گذاشته شدند.
خروجی را برای توسعه‌دهنده بفرستید تا اگر ساختار سایت عوض شده، الگو تنظیم شود.
"""
import re
import sys
from collections import Counter
from urllib.parse import urljoin, urlsplit

from .engines import news_engine as ne
from .news_service import DEFAULT_SOURCES, fetch_html


def probe(url: str) -> None:
    print(f"== {url}")
    try:
        html = fetch_html(url)
    except Exception as e:
        print(f"   ✘ باز نشد: {type(e).__name__}: {e}")
        print("   اگر خطای SSL است:  set NEWS_INSECURE_SSL=1  (ویندوز)  یا  export NEWS_INSECURE_SSL=1")
        return
    print(f"   ✔ باز شد — {len(html):,} نویسه")
    items = ne.extract_items(html, url)
    print(f"   خبرهای شناخته‌شده با الگوی پیش‌فرض: {len(items)}")
    for it in items[:15]:
        c = ne.classify(it.title)
        tag = "★" if c.important else ("·" if c.relevant else "-")
        print(f"   {tag} {it.title[:90]}\n       {it.url}")
    hrefs = re.findall(r'href=["\']([^"\']+)["\']', html, re.IGNORECASE)
    host = urlsplit(url).netloc
    paths = Counter()
    for h in hrefs:
        u = urljoin(url, h)
        if urlsplit(u).netloc.endswith(host.removeprefix("www.")):
            parts = [p for p in urlsplit(u).path.split("/") if p]
            paths["/".join(re.sub(r"\d+", "N", p) for p in parts[:5])] += 1
    print("   الگوهای پرتکرار لینک‌های داخلی سایت (برای تنظیم الگو):")
    for p, n in paths.most_common(12):
        print(f"     {n:4d}  /{p}")


if __name__ == "__main__":
    for u in sys.argv[1:] or [s["url"] for s in DEFAULT_SOURCES]:
        probe(u)

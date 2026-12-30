"""
D-204: سوابق تحصیلیِ لازم برای هر مقطع. مدرک‌ها کلیدهای تخت در people.education_info هستند (دیپلم همان کلیدهای قبلی):

    سیکل     sikl_date, sikl_gpa, sikl_place
    دیپلم    diploma_field, diploma_date, gpa, diploma_place (+ diploma_system, diploma_code)
    کاردانی  kardani_major, kardani_date, kardani_gpa, kardani_place, kardani_code
    کارشناسی bsc_type (پیوسته/ناپیوسته), bsc_major, bsc_date, bsc_gpa, bsc_place

مدرک لازم بر اساس مرحله‌ی فعلی پرونده: دیپلم/مهارت ← سیکل؛ کاردانی/پیوسته ← دیپلم؛ ۰۵ ← دیپلم (و بعد از کاردانی، کاردانی)؛
کارشناسی ناپیوسته ← کاردانی؛ ارشد ← کارشناسی، و اگر ناپیوسته بوده کاردانی هم.
همین قاعده در frontend/src/lib/education.js هم هست؛ هر دو با هم عوض شوند.
"""
from typing import Optional

DEGREES = {
    "sikl": ("سیکل", [("date", "sikl_date", "تاریخ اخذ"), ("gpa", "sikl_gpa", "معدل"), ("place", "sikl_place", "محل اخذ")]),
    "diploma": ("دیپلم", [("major", "diploma_field", "رشته"), ("date", "diploma_date", "تاریخ اخذ"), ("gpa", "gpa", "معدل"),
                          ("place", "diploma_place", "محل اخذ")]),
    "kardani": ("کاردانی", [("major", "kardani_major", "رشته"), ("date", "kardani_date", "تاریخ اخذ"), ("gpa", "kardani_gpa", "معدل"),
                            ("place", "kardani_place", "محل اخذ"), ("code", "kardani_code", "کد و عنوان مدرک")]),
    "bsc": ("کارشناسی", [("type", "bsc_type", "پیوسته / ناپیوسته"), ("major", "bsc_major", "رشته"), ("date", "bsc_date", "تاریخ اخذ"),
                         ("gpa", "bsc_gpa", "معدل"), ("place", "bsc_place", "محل اخذ")]),
}
ORDER = ("sikl", "diploma", "kardani", "bsc")
# خانه‌هایی که «کسری» حساب می‌شوند (کد مدرک کاردانی اختیاری است)
REQUIRED = {"sikl": ("date", "gpa", "place"), "diploma": ("major", "date", "gpa"),
            "kardani": ("major", "date", "gpa", "place"), "bsc": ("type", "major", "date", "gpa", "place")}


def key(deg: str, field: str) -> Optional[str]:
    return next((k for f, k, _ in DEGREES[deg][1] if f == field), None)


def value(edu: Optional[dict], deg: str, field: str) -> str:
    k = key(deg, field)
    return str((edu or {}).get(k) or "").strip() if k else ""


def stage_level(case) -> str:
    """مرحله‌ی فعلیِ قرارداد: ۰۵ بعد از کاردانی (دوره‌ی کارشناسی دارد یا کاردانی‌اش فارغ‌التحصیل است) = ۰۳."""
    if case.level != "05":
        return case.level
    periods = list(getattr(case, "service_periods", None) or [])
    if any(sp.level in ("03", "06") for sp in periods) or any(sp.level == "02" and sp.status == "فارغ‌التحصیل" for sp in periods):
        return "03"
    return "02"


def required_degrees(stage: str, edu: Optional[dict] = None) -> list[str]:
    if stage in ("01", "07"):
        return ["sikl"]
    if stage in ("02", "05", "06"):
        return ["diploma"]
    if stage == "03":
        return ["kardani"]
    if stage == "04":
        return ["kardani", "bsc"] if value(edu, "bsc", "type") == "ناپیوسته" else ["bsc"]
    return []


def missing(edu: Optional[dict], degrees: list[str]) -> dict:
    """{مدرک: [عنوان خانه‌های خالی]} فقط برای مدرک‌هایی که کسری دارند."""
    out = {}
    for d in degrees:
        gaps = [label for f, _, label in DEGREES[d][1] if f in REQUIRED[d] and not value(edu, d, f)]
        if gaps:
            out[d] = gaps
    return out


def latest(edu: Optional[dict]) -> Optional[str]:
    """بالاترین مدرکی که رشته یا تاریخش ثبت شده؛ وگرنه همان last_degree قدیمی."""
    for d in reversed(ORDER):
        if any(value(edu, d, f) for f in ("major", "date")):
            return DEGREES[d][0] + (f" {value(edu, 'bsc', 'type')}" if d == "bsc" and value(edu, "bsc", "type") else "")
    return (edu or {}).get("last_degree") or None


def fill_from_graduation(edu: dict, level: str, major: Optional[str], place: Optional[str], date: Optional[str]) -> dict:
    """D-149 + D-204: فارغ‌التحصیلی پیش ما خانه‌های خالیِ همان مدرک را پر می‌کند (چیزی که دستی ثبت شده دست نمی‌خورد)."""
    deg = {"01": "diploma", "07": None, "02": "kardani", "03": "bsc", "06": "bsc"}.get(level)
    if not deg:
        return edu
    ym = "/".join((date or "").split("/")[:2]) if date else ""
    vals = {"major": major, "place": place, "date": ym}
    if deg == "bsc":
        vals["type"] = "پیوسته" if level == "06" else "ناپیوسته"
    out = dict(edu)
    for f, v in vals.items():
        k = key(deg, f)
        if k and v and not out.get(k):
            out[k] = v
    return out

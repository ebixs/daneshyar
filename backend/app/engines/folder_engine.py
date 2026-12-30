"""
موتور پوشه (هسته‌ی Local Agent) — پیاده‌سازی FILE_STRUCTURE.md

فقط با کتابخانه‌ی استاندارد پایتون نوشته شده تا بدون نصب چیزی قابل تست باشد.

ساختار:
  <ROOT>/<سال>/<نام‌مقطع> <کد۲رقمی>/<نام‌کامل> <کد کامل>/{فرم ثبت نام, قرارداد, مدارک ...}
  <ROOT>/<سال>/نمایندگی ها/<نام نمایندگی> <کد۲رقمی>/<نام‌مقطع> <کد۲رقمی>/<نام‌کامل> <کد کامل>/...
  <ROOT>/<سال>/فارغ التحصیل ها/<نام‌کامل> <کد کامل>/   (کپیِ کامل، D-33)
  <ROOT>/<سال>/کنسلی ها/<نام‌کامل> <کد کامل>/          (انتقال کامل + فصخ نامه، D-34)

قواعد ایمنی:
  - هیچ‌وقت روی پوشه‌ی موجود بازنویسی نمی‌کند (FolderExists)
  - نام‌ها از نویسه‌های ممنوع ویندوز پاک می‌شوند
  - هیچ مسیری بیرون از ROOT ساخته/خوانده نمی‌شود (جلوگیری از path traversal)
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

LEVEL_NAMES = {
    "01": "دیپلم",
    "02": "کاردانی",
    "03": "کارشناسی",
    "04": "کارشناسی ارشد",
    "05": "کاردانی،کارشناسی",  # D-80 (قبلاً «کاردانی و کارشناسی»)
    "06": "کارشناسی پیوسته",
    "07": "مهارت",
}
# زیر این مقاطع، «دانش‌آموز» است نه «دانشجو» (طبق نمونه‌ی ZIP)
SCHOOL_LEVELS = ("01", "07")

AGENCIES_DIR = "نمایندگی ها"
GRADUATES_DIR = "فارغ التحصیل ها"
CANCELLED_DIR = "کنسلی ها"
DORMANT_DIR = "راکد ها"  # D-120: پوشه‌ی کامل پرونده‌ی راکد به <سال>/راکد ها
RESCISSION_DIR = "فصخ نامه"
SUBDIR_REGISTRATION = "فرم ثبت نام"
SUBDIR_CONTRACT = "قرارداد"

_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class FolderError(Exception):
    """خطای عمومی موتور پوشه."""


class FolderExists(FolderError):
    """پوشه‌ی مقصد از قبل وجود دارد؛ هرگز بازنویسی نمی‌شود."""


class FolderMissing(FolderError):
    """پوشه‌ی مبدأ پیدا نشد."""


# ---------------------------------------------------------------- نام‌ها
def clean_name(text: str) -> str:
    """نام را برای استفاده در مسیر ویندوز امن می‌کند و فاصله‌ها را یکدست (یکی) می‌کند."""
    t = _FORBIDDEN.sub(" ", str(text))
    t = " ".join(t.split()).strip(" .")  # ویندوز نام تمام‌شده به نقطه/فاصله را نمی‌پذیرد
    if not t:
        raise FolderError("نام خالی یا نامعتبر")
    return t


def level_folder_name(level: str) -> str:
    if level not in LEVEL_NAMES:
        raise FolderError(f"مقطع نامعتبر: {level!r}")
    return f"{LEVEL_NAMES[level]} {level}"


def docs_subdir_name(level: str) -> str:
    return "مدارک دانش آموز" if level in SCHOOL_LEVELS else "مدارک دانشجو"


def person_folder_name(first_name: str, last_name: str, code: str) -> str:
    return f"{clean_name(first_name)} {clean_name(last_name)} {clean_name(code)}"


def year_from_code(code: str) -> int:
    """کد ۱۱رقمی مؤسسه: ۴ رقم اول سال؛ کد ۱۰رقمی نمایندگی: ۳ رقم اول (۴۰۵ → ۱۴۰۵)."""
    c = str(code).strip()
    if not c.isdigit():
        raise FolderError(f"کد نامعتبر: {code!r}")
    if len(c) == 11:
        return int(c[:4])
    if len(c) == 10:
        return 1000 + int(c[:3])
    raise FolderError(f"طول کد باید ۱۰ یا ۱۱ رقم باشد: {code!r}")


# ---------------------------------------------------------------- مسیرها
def _safe(root: Path, p: Path) -> Path:
    """مطمئن می‌شود مسیر نهایی داخل ROOT است."""
    root_r = root.resolve()
    p_r = p.resolve()
    if root_r != p_r and root_r not in p_r.parents:
        raise FolderError(f"مسیر بیرون از ریشه مجاز نیست: {p}")
    return p


def case_folder_path(
    root: Path | str,
    *,
    first_name: str,
    last_name: str,
    code: str,
    level: str,
    agency_name: str | None = None,
    agency_code: str | None = None,
) -> Path:
    """مسیر پوشه‌ی فرد؛ اگر agency_name/agency_code داده شود، مسیر نمایندگی است."""
    root = Path(root)
    base = root / str(year_from_code(code))
    if agency_name is not None or agency_code is not None:
        if not (agency_name and agency_code):
            raise FolderError("برای پرونده‌ی نمایندگی، هم نام و هم کد نمایندگی لازم است")
        base = base / AGENCIES_DIR / f"{clean_name(agency_name)} {clean_name(agency_code)}"
    p = base / level_folder_name(level) / person_folder_name(first_name, last_name, code)
    return _safe(root, p)


# ---------------------------------------------------------------- ساخت پوشه‌ی پرونده (مرحله‌ی ۵ WORKFLOW)
def create_case_folder(root: Path | str, **kwargs) -> Path:
    """
    پوشه‌ی فرد + سه زیرپوشه‌ی خالی را می‌سازد و مسیر را برمی‌گرداند.
    ورودی‌ها همان case_folder_path است.
    """
    level = kwargs["level"]
    path = case_folder_path(root, **kwargs)
    if path.exists():
        raise FolderExists(f"پوشه از قبل وجود دارد: {path}")
    path.mkdir(parents=True, exist_ok=False)
    for sub in (SUBDIR_REGISTRATION, SUBDIR_CONTRACT, docs_subdir_name(level)):
        (path / sub).mkdir()
    return path


# ---------------------------------------------------------------- پوشه‌ی پرونده‌های قدیمی (D-92)
def legacy_folder_path(
    root: Path | str,
    *,
    first_name: str,
    last_name: str,
    level: str,
    year: int | None,
    code: str | None = None,
    national_id: str | None = None,
    agency_name: str | None = None,
    agency_code: str | None = None,
    cancelled: bool = False,
) -> Path:
    """
    پوشه‌ی پرونده‌ی قدیمی. با کد: همان مسیر استاندارد (یا «کنسلی ها»ی سال کد).
    بدون کد (پرونده‌های ۱۴۰۲ تا ۱۴۰۴ که کد ندارند): سال ورود / مقطع / «نام (کد ملی …)».
    """
    root = Path(root)
    if code:
        if cancelled:
            return _safe(root, root / str(year_from_code(code)) / CANCELLED_DIR / person_folder_name(first_name, last_name, code))
        return case_folder_path(root, first_name=first_name, last_name=last_name, code=code, level=level,
                                agency_name=agency_name, agency_code=agency_code)
    base = root / (str(year) if year else "بدون سال")
    name = f"{clean_name(first_name)} {clean_name(last_name)} (کد ملی {clean_name(national_id or 'نامعلوم')})"
    if cancelled:
        return _safe(root, base / CANCELLED_DIR / name)
    if agency_name and agency_code:
        base = base / AGENCIES_DIR / f"{clean_name(agency_name)} {clean_name(agency_code)}"
    return _safe(root, base / level_folder_name(level) / name)


def ensure_case_folder(path: Path, level: str) -> bool:
    """پوشه و سه زیرپوشه را می‌سازد اگر نباشند؛ هیچ فایلی را عوض نمی‌کند. True یعنی تازه ساخته شد."""
    created = not path.exists()
    path.mkdir(parents=True, exist_ok=True)
    for sub in (SUBDIR_REGISTRATION, SUBDIR_CONTRACT, docs_subdir_name(level)):
        (path / sub).mkdir(exist_ok=True)
    return created


# ---------------------------------------------------------------- فارغ‌التحصیلی (کپی، D-33)
def graduate_copy(root: Path | str, case_folder: Path | str, year: int) -> Path:
    """کپیِ کامل پوشه‌ی فرد به <ROOT>/<year>/فارغ التحصیل ها/؛ نسخه‌ی اصلی دست‌نخورده می‌ماند."""
    root, src = Path(root), Path(case_folder)
    _safe(root, src)
    if not src.is_dir():
        raise FolderMissing(f"پوشه‌ی مبدأ پیدا نشد: {src}")
    dest = _safe(root, root / str(year) / GRADUATES_DIR / src.name)
    if dest.exists():
        raise FolderExists(f"این فرد قبلاً در فارغ‌التحصیل‌های {year} کپی شده است: {dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dest)
    return dest


# ---------------------------------------------------------------- کنسلی (انتقال کامل + فصخ نامه، D-34)
def cancel_move(
    root: Path | str,
    case_folder: Path | str,
    year: int,
    rescission_letter: Path | str,
) -> Path:
    """
    کل پوشه‌ی فرد را از جای اصلی به <ROOT>/<year>/کنسلی ها/ منتقل می‌کند و فایل
    فسخ‌نامه‌ی امضاشده را داخل زیرپوشه‌ی «فصخ نامه» همان پوشه می‌گذارد.
    اگر فایل فسخ‌نامه وجود نداشته باشد، هیچ چیزی جابه‌جا نمی‌شود (D-34: فسخ‌نامه اجباری).
    """
    root, src, letter = Path(root), Path(case_folder), Path(rescission_letter)
    _safe(root, src)
    if not src.is_dir():
        raise FolderMissing(f"پوشه‌ی مبدأ پیدا نشد: {src}")
    if not letter.is_file():
        raise FolderMissing(f"فایل فسخ‌نامه پیدا نشد: {letter}")
    dest = _safe(root, root / str(year) / CANCELLED_DIR / src.name)
    if dest.exists():
        raise FolderExists(f"این فرد قبلاً در کنسلی‌های {year} هست: {dest}")

    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dest))
    try:
        (dest / RESCISSION_DIR).mkdir(exist_ok=True)
        shutil.copy2(letter, dest / RESCISSION_DIR / letter.name)
    except Exception:
        # اگر کپی فسخ‌نامه شکست خورد، انتقال را برگردان تا نیمه‌کاره نماند
        shutil.move(str(dest), str(src))
        raise
    return dest


def undo_cancel_move(dest: Path | str, original: Path | str) -> None:
    """
    برگرداندن انتقال (وقتی ثبت در دیتابیس بعد از انتقال شکست خورد). پوشه‌ی
    «فصخ نامه» که موقع انتقال اضافه شده بود هم حذف می‌شود تا پوشه‌ی اصلی دست‌نخورده برگردد.
    """
    dest = Path(dest)
    shutil.rmtree(dest / RESCISSION_DIR, ignore_errors=True)
    shutil.move(str(dest), str(original))

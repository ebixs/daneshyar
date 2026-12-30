"""
D-117: نمایش Word داخل سامانه — تبدیل .docx به PDF برای «مشاهده» (بدون دانلود).

ترتیب: LibreOffice (اگر نصب است) ← Microsoft Word خود ویندوز سرور (pywin32) ← نشد: همان فایل Word
برمی‌گردد و مرورگر خودش نمایش ساده‌ی Word را می‌سازد. PDFها در «_تنظیمات/_پیش‌نمایش» نگه داشته می‌شوند
(کلید: مسیر + زمان تغییر فایل) تا هر بار دوباره ساخته نشوند؛ فایل اصلی دست نمی‌خورد.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Optional

from .config import SETTINGS_DIR

CACHE = SETTINGS_DIR / "_پیش‌نمایش"
_LOCK = threading.Lock()  # Word/LibreOffice همزمان دو تبدیل را خوب تحمل نمی‌کنند
WORD_EXT = {".docx", ".doc"}


def _key(src: Path) -> str:
    st = src.stat()
    return hashlib.sha1(f"{src.resolve()}|{st.st_mtime_ns}|{st.st_size}".encode("utf-8")).hexdigest()


def _with_soffice(src: Path, outdir: Path) -> Optional[Path]:
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe:
        for c in (r"C:\Program Files\LibreOffice\program\soffice.exe", r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"):
            if Path(c).is_file():
                exe = c
                break
    if not exe:
        return None
    try:
        subprocess.run([exe, "--headless", "--convert-to", "pdf", "--outdir", str(outdir), str(src)],
                       check=True, timeout=120, capture_output=True)
    except (subprocess.SubprocessError, OSError):
        return None
    out = outdir / (src.stem + ".pdf")
    return out if out.is_file() else None


def _with_word(src: Path, dst: Path) -> Optional[Path]:
    if not sys.platform.startswith("win"):
        return None
    try:
        import pythoncom  # type: ignore
        import win32com.client  # type: ignore
    except ImportError:
        return None
    word = doc = None
    pythoncom.CoInitialize()
    try:
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0
        doc = word.Documents.Open(str(src.resolve()), ReadOnly=True, AddToRecentFiles=False)
        doc.SaveAs2(str(dst.resolve()), FileFormat=17)  # wdFormatPDF
        return dst if dst.is_file() else None
    except Exception:  # Word نصب نیست یا فایل باز نشد
        return None
    finally:
        try:
            if doc is not None:
                doc.Close(False)
        except Exception:
            pass
        try:
            if word is not None:
                word.Quit()
        except Exception:
            pass
        pythoncom.CoUninitialize()


def word_to_pdf(src: Path) -> Optional[Path]:
    """PDF کش‌شده‌ی یک فایل Word؛ اگر هیچ مبدلی نبود None."""
    if src.suffix.lower() not in WORD_EXT or not src.is_file():
        return None
    if os.getenv("PREVIEW_PDF", "1") == "0":
        return None
    CACHE.mkdir(parents=True, exist_ok=True)
    dst = CACHE / f"{_key(src)}.pdf"
    if dst.is_file():
        return dst
    with _LOCK:
        if dst.is_file():
            return dst
        with tempfile.TemporaryDirectory() as tmp:
            # کپی با نام ساده: هم LibreOffice هم Word با مسیرهای فارسی/طولانی گاهی مشکل دارند
            tmp_src = Path(tmp) / f"preview{src.suffix.lower()}"
            shutil.copy2(src, tmp_src)
            out = _with_soffice(tmp_src, Path(tmp)) or _with_word(tmp_src, Path(tmp) / "preview.pdf")
            if out is None:
                return None
            shutil.move(str(out), dst)
    return dst


def preview_or_original(path: Path, as_pdf: bool) -> tuple[Path, str]:
    """(فایلی که فرستاده شود، نام نمایشی). برای «مشاهده»ی Word، PDF؛ وگرنه خود فایل."""
    if as_pdf and path.suffix.lower() in WORD_EXT:
        pdf = word_to_pdf(path)
        if pdf is not None:
            return pdf, path.stem + ".pdf"
    return path, path.name

"""
D-101: «باز کردن» فایل با برنامه‌ی خودش (Word، Excel، نمایشگر عکس/PDF) روی همین کامپیوتر.

سامانه روی کامپیوتر خود موسسه اجرا می‌شود؛ اگر درخواست از همین کامپیوتر آمده باشد، فایل مثل
دوبار کلیک در پوشه با برنامه‌ی پیش‌فرض ویندوز/مک باز می‌شود. از کامپیوتر دیگری در شبکه، این کار
انجام نمی‌شود (فایل روی کامپیوتر سرور باز می‌شد) و صفحه خودش فایل را نشان می‌دهد یا دانلود می‌کند.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from fastapi import HTTPException, Request

_LOCAL = {"127.0.0.1", "::1", "localhost", "testclient"}


def is_local(request: Request) -> bool:
    hosts = [request.client.host if request.client else ""]
    hosts += [h.strip() for h in request.headers.get("x-forwarded-for", "").split(",") if h.strip()]
    return all(h in _LOCAL or h.startswith("127.") or h.startswith("::ffff:127.") for h in hosts)


def _launch(path: Path) -> None:  # جدا تا در تست جایگزین شود
    if sys.platform.startswith("win"):
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def open_on_desktop(request: Request, path: Path) -> dict:
    if os.environ.get("DANESHYAR_NO_LAUNCH") or not is_local(request):
        raise HTTPException(409, "باز کردن مستقیم فقط روی همان کامپیوتری که سامانه اجراست")
    try:
        _launch(path)
    except Exception as e:
        raise HTTPException(409, f"برنامه‌ای برای باز کردن این فایل پیدا نشد: {e}")
    return {"opened": True, "name": path.name}

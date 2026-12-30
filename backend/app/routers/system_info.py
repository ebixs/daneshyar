"""
D-112: اطلاعات راه‌اندازی برای صفحه‌ی «راهنمای راه‌اندازی و شبکه»:
نشانی شبکه‌ی همین کامپیوتر (برای کامپیوترهای دیگر)، جای دیتابیس و بایگانی و فضای خالی دیسک.
مسیرها فقط برای مدیر و دسترسی کل.
"""
import platform
import shutil
import socket

from fastapi import APIRouter, Depends, Request

from .. import auth, models
from ..config import FILES_ROOT
from ..database import DATABASE_URL

router = APIRouter(prefix="/system", tags=["system"])


def _lan_ips() -> list[str]:
    ips = set()
    try:  # نشانیِ کارت شبکه‌ای که به بیرون راه دارد (بسته‌ای فرستاده نمی‌شود)
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith("127."))


@router.get("/info")
def info(request: Request, me: models.User = Depends(auth.require_user)):
    from ..main import APP_VERSION
    out = {"version": APP_VERSION, "hostname": socket.gethostname(), "os": f"{platform.system()} {platform.release()}",
           "lan_ips": _lan_ips(), "db_kind": "PostgreSQL" if DATABASE_URL.startswith("postgres") else "SQLite"}
    if me.role == "دسترسی_کل":
        try:
            du = shutil.disk_usage(FILES_ROOT if FILES_ROOT.exists() else FILES_ROOT.parent)
            out["disk"] = {"total_gb": round(du.total / 1e9), "free_gb": round(du.free / 1e9)}
        except OSError:
            pass
        out["files_root"] = str(FILES_ROOT)
        out["db"] = DATABASE_URL.replace("sqlite:///", "") if DATABASE_URL.startswith("sqlite") else "PostgreSQL"
    return out

"""
D-126: پشتیبان‌گیری خودکار هر روز ساعت ۱۶:۰۰ (به وقت تهران) در پوشه‌ی «last back up».

جای پوشه: کنار پوشه‌ی بایگانی (هم‌سطح Mossese)، یا هر جایی که متغیر BACKUP_DIR بگوید (بعداً هارد اکسترنال).
محتوا:
  last back up/
    دیتابیس/daneshyar <تاریخ>.db   ← کپی سازگار دیتابیس (۱۴ روز آخر؛ قدیمی‌ترها پاک می‌شوند)
    Mossese/                        ← آینه‌ی کامل بایگانی (مدارک، قراردادها، «_اکسل»، «_تنظیمات»)؛
                                       فقط فایل‌های تازه یا عوض‌شده کپی می‌شوند، پس از روز دوم سریع است.
                                       فایلی که از بایگانی پاک شود این‌جا می‌ماند (پشتیبان چیزی را از دست نمی‌دهد).
    گزارش پشتیبان.txt               ← تاریخ، تعداد فایل‌ها و نتیجه‌ی هر بار
اگر سرور ساعت ۱۶ خاموش بود، اولین باری که بعد از ۱۶ روشن است همان روز پشتیبان گرفته می‌شود.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from .config import FILES_ROOT, SETTINGS_DIR

HOUR = int(os.getenv("BACKUP_HOUR", "16"))
KEEP_DB_DAYS = 14
ENABLED = os.getenv("AUTO_BACKUP", "1") != "0"
STATE_FILE = SETTINGS_DIR / "_پشتیبان_خودکار.json"
_LOCK = threading.Lock()


def backup_dir() -> Path:
    env = os.getenv("BACKUP_DIR")
    return Path(env).resolve() if env else FILES_ROOT.parent / "last back up"


def _state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_state(st: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")


def _pg_dump_bin() -> str | None:
    """pg_dump: از PG_DUMP، یا PATH، یا پوشه‌ی نصب معمول PostgreSQL روی ویندوز."""
    env = os.getenv("PG_DUMP")
    if env and Path(env).is_file():
        return env
    found = shutil.which("pg_dump")
    if found:
        return found
    for base in (Path(os.getenv("ProgramFiles", r"C:\Program Files")) / "PostgreSQL",):
        if base.is_dir():
            cands = sorted(base.glob("*/bin/pg_dump.exe"), reverse=True)
            if cands:
                return str(cands[0])
    return None


def pg_dump_to(dest: Path) -> Path:
    """D-166: پشتیبان کامل PostgreSQL با pg_dump (قالب custom؛ بازگردانی با pg_restore). اگر نشد، خطا با پیام فارسی."""
    import subprocess
    from sqlalchemy.engine import make_url
    from .database import DATABASE_URL
    exe = _pg_dump_bin()
    if not exe:
        raise RuntimeError("pg_dump پیدا نشد؛ PostgreSQL روی همین کامپیوتر نصب باشد یا مسیر pg_dump در متغیر PG_DUMP گذاشته شود")
    u = make_url(DATABASE_URL)
    env = dict(os.environ)
    if u.password:
        env["PGPASSWORD"] = str(u.password)
    cmd = [exe, "-Fc", "-f", str(dest), "-h", u.host or "localhost", "-p", str(u.port or 5432), "-U", u.username or "postgres", u.database]
    tmp = dest.with_suffix(".tmp")
    cmd[3] = str(tmp)
    r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=1800)
    if r.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"pg_dump ناموفق: {(r.stderr or r.stdout).strip()[:300]}")
    os.replace(tmp, dest)
    return dest


def _db_copy(dest_dir: Path, stamp: str) -> Path | None:
    from .database import DATABASE_URL, engine
    if DATABASE_URL.startswith("postgresql"):
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = pg_dump_to(dest_dir / f"daneshyar {stamp}.dump")
        olds = sorted(dest_dir.glob("daneshyar *.dump"), key=lambda p: p.stat().st_mtime)
        for p in olds[:-KEEP_DB_DAYS]:
            p.unlink(missing_ok=True)
        return dest
    if not DATABASE_URL.startswith("sqlite"):
        return None
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"daneshyar {stamp}.db"
    n = 2
    while dest.exists():  # D-190: دو پشتیبان در یک ثانیه روی هم نیفتند
        dest = dest_dir / f"daneshyar {stamp}-{n}.db"
        n += 1
    tmp = dest.with_suffix(".tmp")
    raw = engine.raw_connection()  # سازگار حتی وقتی کاربران در حال کارند
    try:
        target = sqlite3.connect(tmp)
        raw.driver_connection.backup(target)
        target.close()
    finally:
        raw.close()
    from .safe_replace import replace as _replace  # D-190: قفلِ لحظه‌ایِ ویندوز
    _replace(tmp, dest)
    olds = sorted(dest_dir.glob("daneshyar *.db"), key=lambda p: p.stat().st_mtime)
    for p in olds[:-KEEP_DB_DAYS]:
        p.unlink(missing_ok=True)
    return dest


def _mirror(src: Path, dst: Path) -> tuple[int, int, list]:
    """فایل‌های تازه/عوض‌شده کپی می‌شوند؛ چیزی پاک نمی‌شود. (کپی‌شده، بی‌تغییر، خطاها)"""
    copied, same, errors = 0, 0, []
    if not src.is_dir():
        return 0, 0, [f"پوشه‌ی بایگانی پیدا نشد: {src}"]
    skip = {dst.resolve()}
    for root, dirs, files in os.walk(src):
        rp = Path(root)
        dirs[:] = [d for d in dirs if (rp / d).resolve() not in skip]
        for name in files:
            if name.startswith("~$"):  # فایل موقت Word/Excel
                continue
            s = rp / name
            t = dst / s.relative_to(src)
            try:
                ss = s.stat()
                if t.exists():
                    ts = t.stat()
                    if ts.st_size == ss.st_size and abs(ts.st_mtime - ss.st_mtime) < 2:
                        same += 1
                        continue
                t.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(s, t)
                copied += 1
            except OSError as e:  # فایل قفل (مثلاً باز در Excel): بقیه ادامه پیدا می‌کنند
                errors.append(f"{s.relative_to(src)}: {e.strerror or e}")
    return copied, same, errors


def run_backup(reason: str = "خودکار") -> dict:
    from .services import now_tehran, today_jalali_str
    with _LOCK:
        t0 = time.time()
        dest = backup_dir()
        stamp = today_jalali_str().replace("/", "-") + now_tehran().strftime(" %H%M%S")  # D-190: با ثانیه
        rep = {"at": datetime.now(timezone.utc).isoformat(), "reason": reason, "folder": str(dest), "ok": False}
        try:
            dest.mkdir(parents=True, exist_ok=True)
            db = _db_copy(dest / "دیتابیس", stamp)
            copied, same, errors = _mirror(FILES_ROOT, dest / FILES_ROOT.name)
            rep.update(ok=True, db=db.name if db else None, copied=copied, unchanged=same,
                       errors=errors[:50], error_count=len(errors), seconds=round(time.time() - t0, 1))
        except Exception as e:  # noqa: BLE001
            rep.update(error=f"{type(e).__name__}: {e}", seconds=round(time.time() - t0, 1))
        st = _state()
        st["last"] = rep
        if rep["ok"]:
            st["last_ok_day"] = today_jalali_str()
            st["last_ok"] = rep["at"]
        _save_state(st)
        try:
            line = (f"{stamp} | {reason} | " + (f"موفق · دیتابیس: {rep.get('db')} · فایل کپی‌شده: {rep.get('copied')} · "
                                               f"بی‌تغییر: {rep.get('unchanged')} · خطا: {rep.get('error_count')} · {rep.get('seconds')} ثانیه"
                                               if rep["ok"] else f"ناموفق: {rep.get('error')}"))
            with open(dest / "گزارش پشتیبان.txt", "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
        return rep


def status() -> dict:
    from .services import now_tehran
    st = _state()
    now = now_tehran()
    nxt = now.replace(hour=HOUR, minute=0, second=0, microsecond=0)
    from .services import today_jalali_str
    if now.hour >= HOUR and st.get("last_ok_day") == today_jalali_str():
        from datetime import timedelta
        nxt = nxt + timedelta(days=1)
    return {"enabled": ENABLED, "hour": HOUR, "folder": str(backup_dir()), "last": st.get("last"),
            "last_ok": st.get("last_ok"), "next": nxt.isoformat(), "running": _LOCK.locked()}


def start_scheduler() -> None:
    if not ENABLED:
        return

    def loop():
        from .services import now_tehran, today_jalali_str
        while True:
            try:
                now = now_tehran()
                if now.hour >= HOUR and _state().get("last_ok_day") != today_jalali_str():
                    run_backup("خودکار ساعت " + str(HOUR).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")))
                    # اگر ناموفق بود (مثلاً درایو پر)، یک ساعت بعد دوباره
                    if _state().get("last_ok_day") != today_jalali_str():
                        time.sleep(3600)
                        continue
            except Exception:  # noqa: BLE001
                pass
            time.sleep(60)

    threading.Thread(target=loop, name="auto-backup", daemon=True).start()

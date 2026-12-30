"""
D-166: انتقال کامل دیتابیس SQLite به PostgreSQL، با وارسی.

فایل SQLite فقط «خواندنی» باز می‌شود و هیچ تغییری نمی‌کند (اگر کاری خراب شد، همان فایل سر جایش است).

مراحل:
  ۱. PostgreSQL خالی باشد (اگر یک جدول هم ردیف داشته باشد، کار شروع نمی‌شود؛ داده‌ای روی داده‌ی دیگر نمی‌نشیند).
  ۲. جدول‌ها با همان تعریف models.py ساخته می‌شوند.
  ۳. همه‌ی ردیف‌ها با همان شناسه (id) کپی می‌شوند، همه در یک تراکنش (یا همه، یا هیچ).
  ۴. شمارنده‌های id جلو برده می‌شوند تا ثبت تازه با شناسه‌ی قدیمی برخورد نکند.
  ۵. وارسی: برای هر جدول تعداد ردیف و یک «اثر انگشت» (SHA-256) از همه‌ی مقدارها در دو طرف حساب و مقایسه می‌شود.
     اگر حتی یک مقدار فرق کند، گزارش «ناموفق» است و نباید سامانه را روی PostgreSQL برد.

اجرا (سامانه خاموش باشد تا وسط کار کسی چیزی ثبت نکند):
    python tools/migrate_to_postgres.py --sqlite "C:\\...\\mosa_erp.db" --pg "postgresql+psycopg2://rah:رمز@localhost:5432/daneshyar"
فقط وارسی دوباره (بدون کپی):
    python tools/migrate_to_postgres.py --sqlite ... --pg ... --verify-only
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

BATCH = 500


def _norm(v):
    """یک شکل یکسان از هر مقدار، تا اختلاف نوع (۱ و True، Decimal و float، ترتیب کلیدهای JSON) خطای کاذب نسازد."""
    if v is None:
        return None
    if isinstance(v, bool):
        return bool(v)
    if isinstance(v, (int,)):
        return int(v)
    if isinstance(v, (float, Decimal)):
        d = Decimal(str(v)).normalize()
        return format(d, "f")
    if isinstance(v, datetime):
        return v.replace(tzinfo=None).isoformat(timespec="microseconds")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False, sort_keys=True)
    if isinstance(v, (bytes, bytearray, memoryview)):
        return hashlib.sha256(bytes(v)).hexdigest()
    return str(v)


def _fingerprint(conn, table) -> tuple[int, str]:
    pk = list(table.primary_key.columns) or list(table.columns)
    h = hashlib.sha256()
    n = 0
    for row in conn.execute(table.select().order_by(*pk)).yield_per(BATCH):
        h.update(json.dumps([_norm(x) for x in row], ensure_ascii=False).encode())
        n += 1
    return n, h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description="انتقال SQLite → PostgreSQL با وارسی")
    ap.add_argument("--sqlite", required=True, help="مسیر فایل دیتابیس SQLite (فقط خوانده می‌شود)")
    ap.add_argument("--pg", required=True, help="آدرس PostgreSQL، مثل postgresql+psycopg2://user:pass@localhost:5432/daneshyar")
    ap.add_argument("--verify-only", action="store_true", help="فقط مقایسه، بدون کپی")
    args = ap.parse_args()

    src_path = Path(args.sqlite).resolve()
    if not src_path.is_file():
        print(f"فایل SQLite پیدا نشد: {src_path}")
        return 2
    import os
    os.environ["DATABASE_URL"] = args.pg  # models روی همان Base تعریف شده‌اند؛ engine اصلی این‌جا استفاده نمی‌شود
    os.environ.setdefault("EXCEL_WRITEBACK", "0")
    from sqlalchemy import create_engine, inspect, text
    from app.database import Base
    from app import models  # noqa: F401  (ثبت جدول‌ها روی Base)

    src = create_engine(f"sqlite:///file:{src_path.as_posix()}?mode=ro&uri=true")
    dst = create_engine(args.pg)
    if dst.dialect.name != "postgresql":
        print("آدرس مقصد PostgreSQL نیست")
        return 2
    tables = Base.metadata.sorted_tables
    sinsp = inspect(src)
    src_tables = set(sinsp.get_table_names())
    extra = sorted(src_tables - {t.name for t in tables} - {"sqlite_sequence"})
    if extra:
        print("هشدار: این جدول‌ها در SQLite هستند ولی در سامانه‌ی فعلی تعریف ندارند و منتقل نمی‌شوند:", ", ".join(extra))

    if not args.verify_only:
        Base.metadata.create_all(dst)
        with dst.connect() as c:
            busy = [t.name for t in tables if c.execute(text(f'SELECT EXISTS (SELECT 1 FROM "{t.name}")')).scalar()]
        if busy:
            print("PostgreSQL خالی نیست؛ برای جلوگیری از قاطی شدن داده، کار شروع نشد. جدول‌های دارای داده:", ", ".join(busy))
            return 3
        with src.connect() as s, dst.begin() as d:
            for t in tables:
                if t.name not in src_tables:
                    print(f"  {t.name}: در SQLite نیست (جدول تازه) — خالی می‌ماند")
                    continue
                have = {c["name"] for c in sinsp.get_columns(t.name)}
                cols = [c for c in t.columns if c.name in have]
                missing = [c.name for c in t.columns if c.name not in have]
                n = 0
                batch = []
                for row in s.execute(t.select().with_only_columns(*cols)).yield_per(BATCH):
                    batch.append(dict(row._mapping))
                    if len(batch) >= BATCH:
                        d.execute(t.insert(), batch)
                        n += len(batch)
                        batch = []
                if batch:
                    d.execute(t.insert(), batch)
                    n += len(batch)
                print(f"  {t.name}: {n} ردیف" + (f" (ستون‌های تازه‌ی خالی: {', '.join(missing)})" if missing else ""))
            for t in tables:  # شمارنده‌ی id
                pk = list(t.primary_key.columns)
                if len(pk) == 1 and pk[0].autoincrement in (True, "auto") and pk[0].type.python_type is int:
                    d.execute(text(f"SELECT setval(pg_get_serial_sequence('\"{t.name}\"', '{pk[0].name}'), "
                                   f"COALESCE((SELECT MAX(\"{pk[0].name}\") FROM \"{t.name}\"), 0) + 1, false)"))
        print("کپی تمام شد. وارسی…")

    ok = True
    report = []
    with src.connect() as s, dst.connect() as d:
        for t in tables:
            if t.name not in src_tables:
                continue
            have = {c["name"] for c in sinsp.get_columns(t.name)}
            if any(c.name not in have for c in t.columns):  # ستون تازه در مقصد: فقط ستون‌های مشترک مقایسه می‌شوند
                cols = [c for c in t.columns if c.name in have]
                from sqlalchemy import select
                sub = select(*cols).order_by(*(list(t.primary_key.columns) or cols))
                ns, hs = _fp_query(s, sub)
                nd, hd = _fp_query(d, sub)
            else:
                ns, hs = _fingerprint(s, t)
                nd, hd = _fingerprint(d, t)
            same = ns == nd and hs == hd
            ok &= same
            report.append(f"{'✔' if same else '✘'} {t.name}: SQLite {ns} / PostgreSQL {nd}" + ("" if same else "  ← اختلاف"))
    print("\n".join(report))
    print("\nنتیجه:", "موفق — همه‌ی جدول‌ها یکسان‌اند" if ok else "ناموفق — سامانه را روی PostgreSQL نبرید")
    return 0 if ok else 1


def _fp_query(conn, q) -> tuple[int, str]:
    h = hashlib.sha256()
    n = 0
    for row in conn.execute(q).yield_per(BATCH):
        h.update(json.dumps([_norm(x) for x in row], ensure_ascii=False).encode())
        n += 1
    return n, h.hexdigest()


if __name__ == "__main__":
    sys.exit(main())

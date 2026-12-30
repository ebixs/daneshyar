"""
D-166: آماده‌ی PostgreSQL — خواندن آدرس از database_url.txt، یکسان‌سازی مقدارها در وارسی انتقال، و این‌که
همگام‌سازی Enum روی SQLite کاری نمی‌کند. (انتقال واقعی به PostgreSQL روی سرور تست شد؛ این‌جا PostgreSQL نیست.)

    python -m tests.test_d166
"""
import os
import subprocess
import sys
import tempfile
from datetime import datetime
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="mosa_166_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["EXCEL_WRITEBACK"] = "0"
os.environ["AUTO_BACKUP"] = "0"
sys.path.insert(0, str(ROOT))

FAILED = []


def check(name, cond):
    print(("✔ " if cond else "✘ ") + name)
    if not cond:
        FAILED.append(name)


from app.database import sync_pg_enums  # noqa: E402
sys.path.insert(0, str(ROOT / "tools"))
from migrate_to_postgres import _norm  # noqa: E402

check("روی SQLite همگام‌سازی Enum کاری نمی‌کند", sync_pg_enums() == [])
check("۱ و True یکسان نمی‌شوند ولی True همیشه True است", _norm(True) is True and _norm(1) == 1)
check("Decimal و float یکسان", _norm(Decimal("12.50")) == _norm(12.5))
check("ترتیب کلیدهای JSON مهم نیست", _norm({"b": 1, "a": "پ"}) == _norm({"a": "پ", "b": 1}))
check("زمان با/بی منطقه‌ی زمانی یکسان", _norm(datetime(2026, 1, 1, 10, 0)) == "2026-01-01T10:00:00.000000")

# آدرس از فایل (بدون متغیر محیطی)
code = ("import os;os.environ.pop('DATABASE_URL',None);"
        "import app.database as d;print(d.DATABASE_URL)")
f = ROOT / "database_url.txt"
existed = f.exists()
if not existed:
    f.write_text("# توضیح\npostgresql+psycopg2://u:p@localhost:5432/x\n", encoding="utf-8")
    try:
        env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True).stdout.strip()
        check("آدرس از database_url.txt خوانده می‌شود (خط توضیح نادیده)", out.endswith("localhost:5432/x"))
    finally:
        f.unlink()
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True).stdout.strip()
    check("بدون فایل: SQLite پیش‌فرض", out.startswith("sqlite"))

print("\nهمه موفق ✔" if not FAILED else f"\n{len(FAILED)} ناموفق")
sys.exit(1 if FAILED else 0)

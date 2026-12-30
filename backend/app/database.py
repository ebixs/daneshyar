"""
اتصال دیتابیس.

پیش‌فرض: SQLite محلی (برای توسعه و تست روی سیستم خودت بدون نیاز به نصب Postgres).
برای Production کافیست متغیر محیطی DATABASE_URL را به یک آدرس PostgreSQL ست کنی؛
مثلاً:
    postgresql+psycopg2://user:pass@localhost:5432/mosa_erp

نکته: ساختار جدول‌ها اینجا با SQLAlchemy دوباره تعریف شده (در models.py) تا هم با
SQLite هم با PostgreSQL کار کند. فایل schema.sql مرجع رسمی ساختار برای PostgreSQL
است؛ اگر این دو روزی از هم جدا افتادند، schema.sql ملاک است.
"""
import os

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

def _database_url() -> str:
    """D-166: ترتیب: متغیر محیطی DATABASE_URL ← فایل یک‌خطی backend/database_url.txt ← SQLite پیش‌فرض.
    برای رفتن روی PostgreSQL کافی است بعد از انتقال موفق، آدرس در همان فایل نوشته شود (و برای برگشت، فایل پاک شود)."""
    env = os.getenv("DATABASE_URL")
    if env:
        return env
    from pathlib import Path
    f = Path(__file__).resolve().parents[1] / "database_url.txt"
    try:
        line = next((x.strip() for x in f.read_text(encoding="utf-8-sig").splitlines() if x.strip() and not x.strip().startswith("#")), "")
    except OSError:
        line = ""
    return line or "sqlite:///./mosa_erp.db"


DATABASE_URL = _database_url()

connect_args = {"check_same_thread": False, "timeout": 30} if DATABASE_URL.startswith("sqlite") else {}
# D-178: SQLite اتصال ارزان است؛ استخر بزرگ‌تر تا هجوم درخواست‌ها (بعد از راه‌اندازی دوباره، ۱۰ کامپیوتر) صف نشود
engine = create_engine(DATABASE_URL, connect_args=connect_args,
                       **({"pool_size": 20, "max_overflow": 20, "pool_timeout": 30} if DATABASE_URL.startswith("sqlite") else {}))

if DATABASE_URL.startswith("sqlite"):
    from sqlalchemy import event

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _):
        """D-113: چند کاربر همزمان در شبکه (۱۰ کامپیوتر): WAL تا خواندن‌ها منتظر نوشتن نمانند،
        و صبر تا ۳۰ ثانیه به‌جای خطای «database is locked»."""
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=30000")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.close()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def _install_excel_hooks():
    """D-123: هر commit مرتبط در صف اکسل (بعد از بارگذاری models، در main صدا زده می‌شود)."""
    from .excel_writeback import install_hooks
    install_hooks(SessionLocal)


def add_missing_columns() -> list[str]:
    """
    دیتابیس قدیمی (SQLite) با create_all ستون تازه نمی‌گیرد؛ ستون‌های تازه‌ی اختیاری (nullable)
    این‌جا با ALTER TABLE اضافه می‌شوند تا بعد از به‌روزرسانی، داده‌ی واردشده پاک نشود.
    """
    from sqlalchemy import inspect, text

    insp = inspect(engine)
    added = []
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in have or not col.nullable or col.primary_key:
                    continue
                ctype = col.type.compile(dialect=engine.dialect)
                conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {ctype}'))
                added.append(f"{table.name}.{col.name}")
    return added


def sync_pg_enums() -> list[str]:
    """
    D-166: در PostgreSQL هر Enum یک «نوع» واقعی است و مقدار تازه‌ای که بعداً به models اضافه شود (مثل «بسته‌شده»)
    خودبه‌خود به آن اضافه نمی‌شود؛ بدون این، اولین ذخیره‌ی آن مقدار خطا می‌دهد. در SQLite کاری لازم نیست.
    """
    from sqlalchemy import Enum, text

    if not DATABASE_URL.startswith("postgresql"):
        return []
    added = []
    seen = set()
    with engine.connect() as conn:
        conn = conn.execution_options(isolation_level="AUTOCOMMIT")  # ALTER TYPE ... ADD VALUE داخل تراکنش مجاز نیست
        for table in Base.metadata.sorted_tables:
            for col in table.columns:
                t = col.type
                if not isinstance(t, Enum) or not t.name or t.name in seen:
                    continue
                seen.add(t.name)
                have = {r[0] for r in conn.execute(text(
                    "SELECT e.enumlabel FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid WHERE t.typname = :n"), {"n": t.name})}
                if not have:
                    continue
                for v in t.enums:
                    if v not in have:
                        lit = v.replace("'", "''")
                        conn.execute(text(f"ALTER TYPE \"{t.name}\" ADD VALUE IF NOT EXISTS '{lit}'"))
                        added.append(f"{t.name}.{v}")
    return added


def relax_not_null(table: str, column: str) -> bool:
    """
    D-119: ستونی که قبلاً NOT NULL بود حالا اختیاری است (SQLite با ALTER نمی‌تواند): جدول با تعریف تازه‌ی
    models ساخته و داده‌ها کپی می‌شوند. فقط اگر لازم باشد؛ داده‌ای پاک نمی‌شود.
    """
    from sqlalchemy import inspect, text

    if not DATABASE_URL.startswith("sqlite"):
        return False
    insp = inspect(engine)
    if not insp.has_table(table):
        return False
    cols = {c["name"]: c for c in insp.get_columns(table)}
    if column not in cols or cols[column]["nullable"]:
        return False
    _rebuild_sqlite_table(table)
    return True


def _rebuild_sqlite_table(table: str) -> None:
    """جدول با تعریف تازه‌ی models ساخته و داده‌ها (با همان id) کپی می‌شوند. legacy_alter_table تا ارجاع جدول‌های دیگر
    (مثلاً payment_plan_rows → contracts) هنگام تغییر نام به جدول موقت نچسبد."""
    from sqlalchemy import inspect, text

    cols = {c["name"] for c in inspect(engine).get_columns(table)}
    t = Base.metadata.tables[table]
    names = ", ".join(f'"{c.name}"' for c in t.columns if c.name in cols)
    tmp = f"_old_{table}"
    with engine.begin() as conn:
        conn.execute(text("PRAGMA foreign_keys=OFF"))
        conn.execute(text("PRAGMA legacy_alter_table=ON"))
        conn.execute(text(f'ALTER TABLE "{table}" RENAME TO "{tmp}"'))
        t.create(conn)
        conn.execute(text(f'INSERT INTO "{table}" ({names}) SELECT {names} FROM "{tmp}"'))
        conn.execute(text(f'DROP TABLE "{tmp}"'))
        conn.execute(text("PRAGMA legacy_alter_table=OFF"))


def relax_contract_discount() -> bool:
    """D-203: تخفیف مدیریت می‌تواند برابر مبلغ کل باشد (قبلاً CHECK discount < total_amount). فقط اگر قید قدیمی هست."""
    from sqlalchemy import inspect, text

    if not inspect(engine).has_table("contracts"):
        return False
    with engine.connect() as conn:
        if DATABASE_URL.startswith("sqlite"):
            sql = conn.execute(text("SELECT sql FROM sqlite_master WHERE type='table' AND name='contracts'")).scalar() or ""
            old = "discount < total_amount" in sql
        else:
            d = conn.execute(text("SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname='ck_contract_discount'")).scalar()
            old = bool(d) and "<=" not in d
    if not old:
        return False
    if DATABASE_URL.startswith("sqlite"):
        _rebuild_sqlite_table("contracts")
    else:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE contracts DROP CONSTRAINT ck_contract_discount"))
            conn.execute(text("ALTER TABLE contracts ADD CONSTRAINT ck_contract_discount CHECK (discount >= 0 AND discount <= total_amount)"))
    return True


def get_db():
    """Dependency برای FastAPI: یک session می‌دهد و در پایان می‌بندد."""
    db = SessionLocal()
    try:
        # D-178: اتصال همین‌جا (در threadpool) گرفته می‌شود؛ endpoint های async (و require_user) هرگز روی event loop
        # منتظر اتصال آزاد نمی‌مانند — وگرنه با پر شدن استخر کل سرور قفل می‌شد (۱۴۰۵/۰۸/۲۸ صبح).
        db.connection()
        yield db
    finally:
        db.close()

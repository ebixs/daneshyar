"""D-205: قرارداد ۰۵ پیوسته را پوشش می‌دهد و قرارداد ۰۶ کاردانی/کارشناسی را؛ بقیه فقط مقطع خودشان.
    python -m tests.test_d205
"""
import sys
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi import HTTPException  # noqa: E402

from app import services  # noqa: E402


class _Q:
    def filter_by(self, **k): return self
    def count(self): return 0


class _DB:
    def query(self, *a): return _Q()


def _case(level, periods=()):
    return NS(id=1, level=level, service_periods=[NS(level=x) for x in periods])


def main():
    bad = []
    for cl, per, lv in [("05", (), "02"), ("05", (), "03"), ("05", (), "06"), ("05", ("02",), "06"), ("05", ("06",), "03"),
                        ("06", (), "06"), ("06", (), "02"), ("06", ("06",), "03")]:
        try:
            services.check_contract_covers(_DB(), _case(cl, per), lv)
        except HTTPException:
            bad.append(f"{cl} باید {lv} را پوشش دهد")
    for cl, lv in [("05", "04"), ("06", "04"), ("06", "01"), ("03", "06"), ("02", "03"), ("04", "06")]:
        try:
            services.check_contract_covers(_DB(), _case(cl), lv)
            bad.append(f"{cl} نباید {lv} را پوشش دهد")
        except HTTPException:
            pass
    if bad:
        print("\n".join(bad)); sys.exit(1)
    print("D-205 ✔")


if __name__ == "__main__":
    main()

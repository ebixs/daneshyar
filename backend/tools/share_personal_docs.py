"""
D-168: یک بار برای داده‌ی فعلی — مدرک شخصیِ «ناقص» هر پرونده از پرونده‌ی دیگرِ همان کد ملی پر می‌شود (به همان فایل
وصل می‌شود، کپی نمی‌شود). هیچ مدرک موجودی عوض نمی‌شود؛ نفری که برای یک مدرک دو فایل متفاوت دارد فقط گزارش می‌شود.

از پوشه‌ی backend:
    .venv\\Scripts\\python.exe tools\\share_personal_docs.py            ← فقط گزارش (پیش‌نمایش)
    .venv\\Scripts\\python.exe tools\\share_personal_docs.py --apply    ← پشتیبان، بعد اعمال
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import services  # noqa: E402
from app.database import SessionLocal  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="بعد از پشتیبان اعمال شود")
    ap.add_argument("--out", help="گزارش JSON در این فایل")
    args = ap.parse_args()
    if args.apply:
        from app import auto_backup
        folder = auto_backup.run_backup("پیش از اشتراک مدارک شخصی (D-168)").get("folder")
        print("پشتیبان:", folder)
    with SessionLocal() as db:
        rep = services.share_existing_personal_docs(db, apply=args.apply)
    people = {f["person_id"] for f in rep["filled"]}
    print(("اعمال شد" if args.apply else "پیش‌نمایش (چیزی عوض نشد)")
          + f": {len(rep['filled'])} مدرک برای {len(people)} نفر؛ {len(rep['conflicts'])} مورد دو فایل متفاوت (دست نخورد)")
    for c in rep["conflicts"]:
        print("  دو فایل متفاوت:", c["name"], c["national_id"], c["doc_type"], "پرونده‌ها", c["cases"])
    if args.out:
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

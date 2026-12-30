r"""
D-170: یک بار برای داده‌ی فعلی — شخصی که از لیست سنجش پرونده گرفته ولی اطلاعات ردیف سنجشش به او نرسیده
(کد ملی موقت، نام «؟»، بی‌شماره یا شماره‌ی قدیمی، بی‌شماره شناسنامه) از آخرین ردیف سنجشِ وصلش پر می‌شود.
چیز پرشده‌ای پاک نمی‌شود (شماره‌ی قبلی به تلفن ثابت می‌رود).

از پوشه‌ی backend:
    .venv\Scripts\python.exe tools\sync_sanjesh_people.py            ← فقط گزارش (پیش‌نمایش)
    .venv\Scripts\python.exe tools\sync_sanjesh_people.py --apply    ← پشتیبان، بعد اعمال
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import models, services  # noqa: E402
from app.database import SessionLocal, _install_excel_hooks  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--out", help="گزارش JSON")
    args = ap.parse_args()
    if args.apply:
        from app import auto_backup
        print("پشتیبان:", auto_backup.run_backup("پیش از انتقال اطلاعات سنجش به اشخاص (D-170)").get("folder"))
        _install_excel_hooks()  # تغییر شماره/کد ملی به اکسل‌های موسسه هم برسد
    report = []
    with SessionLocal() as db:
        latest = {}
        for e in (db.query(models.SanjeshEntry).filter(models.SanjeshEntry.case_id.isnot(None),
                                                         models.SanjeshEntry.withdrawn_id.is_(None))
                  .order_by(models.SanjeshEntry.id)):
            case = db.get(models.Case, e.case_id)
            if case is not None:
                latest[case.person_id] = (e, case)
        for pid, (e, case) in latest.items():
            ch = services.sync_person_from_sanjesh(db, case.person, e)
            if ch:
                report.append({"person_id": pid, "name": f"{case.person.first_name} {case.person.last_name}",
                               "code": case.institute_code or case.agency_code, "entry": e.id, "changed": ch})
        if args.apply:
            db.commit()
        else:
            db.rollback()
    kinds = {}
    for r in report:
        for k in r["changed"]:
            kinds[k] = kinds.get(k, 0) + 1
    fa = {"national_id": "کد ملی واقعی", "first_name": "نام", "last_name": "نام خانوادگی", "phone_mobile": "شماره تماس", "phone_landline": "شماره‌ی دوم (تلفن دیگر)", "id_number": "ش. شناسنامه"}
    print(("اعمال شد" if args.apply else "پیش‌نمایش (چیزی عوض نشد)") + f": {len(report)} نفر از {len(latest)} نفرِ وصل به سنجش")
    for k, n in kinds.items():
        print(f"  {fa.get(k, k)}: {n}")
    if args.out:
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

r"""
D-173: یکی کردن پرونده‌های تکراریِ یک نفر — گزارش اکسل با ستون «تصمیم شما»، بعد اعمال همان اکسل (با پشتیبان).
حذف با services.delete_case: مدرک، ردیف سنجش، کنسلی/راکد و دوره‌ی خدمتِ پرونده‌ی حذفی به پرونده‌ی «انتقال به» می‌رود.

از پوشه‌ی backend:
    .venv\Scripts\python.exe tools\case_cleanup.py report "<مسیر>.xlsx"
    .venv\Scripts\python.exe tools\case_cleanup.py apply  "<مسیر>.xlsx"          ← پیش‌نمایش
    .venv\Scripts\python.exe tools\case_cleanup.py apply  "<مسیر>.xlsx" --yes    ← پشتیبان، بعد اعمال
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from openpyxl import Workbook, load_workbook  # noqa: E402
from openpyxl.styles import Alignment, Font, PatternFill  # noqa: E402
from openpyxl.worksheet.datavalidation import DataValidation  # noqa: E402

from app import models, services  # noqa: E402
from app.database import SessionLocal, _install_excel_hooks  # noqa: E402
from app.engines import code_engine  # noqa: E402
from app.identity_repair import case_is_empty, group  # noqa: E402

STATUS_FA = {"ACTIVE": "فعال", "SANJESH": "در سنجش", "GRADUATED": "فارغ‌التحصیل", "CANCELLED": "کنسلی", "DORMANT": "راکد"}
KEEP, DELETE, CHECK = "نگه‌داشتن", "حذف", "بررسی کنید"


def code(c):
    return c.institute_code or c.agency_code


def pkeys(c):
    return {(sp.level, sp.entry_year, sp.entry_term) for sp in c.service_periods}


def candidates(db):
    out = []
    for p in db.query(models.Person).all():
        cs = [c for c in p.cases if c.status != "CANCELLED"]
        hit = False
        for i, a in enumerate(cs):
            for b in cs[i + 1:]:
                emptyish = any(not code(x) and case_is_empty(db, x) for x in (a, b))
                if (a.level == b.level and (a.status == b.status or emptyish)) or (emptyish and b.level in group(a.level) and a.status == b.status):
                    hit = True
        if hit:
            out.append(p)
    return out


def suggest(db, p):
    """هر پرونده ← (پیشنهاد، انتقال به، دلیل)."""
    cs = list(p.cases)
    res = {}
    for c in cs:
        res[c.id] = (KEEP, None, "")
    for c in cs:
        if code(c) or c.status == "CANCELLED":
            continue
        own = sum(1 for d in c.documents if d.file_path and not d.shared_from)
        if c.contracts or db.query(models.Graduation).filter_by(case_id=c.id).first():
            continue
        coded = [o for o in cs if o.id != c.id and code(o) and o.level in group(c.level) and o.status != "CANCELLED"]
        same_nc = [o for o in cs if o.id != c.id and not code(o) and o.level in group(c.level) and pkeys(c) <= pkeys(o)
                   and (o.level == c.level and o.id < c.id or o.level != c.level and len(pkeys(o)) > len(pkeys(c)))]
        if len(coded) == 1:
            t = coded[0]
            path = t.level == c.level or (t.level == "05" and c.level in ("02", "03"))  # ۰۵ = کاردانی + کارشناسی
            new_open = [sp for sp in c.service_periods if sp.status == "خدمات" and (sp.level, sp.entry_year, sp.entry_term) not in pkeys(t)]
            two_open = bool(new_open) and any(sp.status == "خدمات" for sp in t.service_periods)
            ok = path and (t.status == c.status or not c.service_periods or pkeys(c) <= pkeys(t)) and not own and not two_open
            why = "پرونده‌ی بی‌کدِ اضافه؛ پرونده‌ی کددار همین مقطع هست"
            if t.status != c.status:
                why += f" (وضعیت‌ها فرق دارد: این {STATUS_FA.get(c.status)}، آن {STATUS_FA.get(t.status)} — مطمئن شوید)"
                ok = ok and not (c.status in ("ACTIVE", "SANJESH") and t.status not in ("ACTIVE", "SANJESH"))
            if two_open:
                why += " (دوره‌ی بازِ این پرونده با دوره‌ی بازِ دیگری در پرونده‌ی کددار جمع می‌شود؛ بعد یکی باید بسته شود — مطمئن شوید)"
            elif not path:
                why += f" (مقطع این {code_engine.LEVELS.get(c.level)} و آن {code_engine.LEVELS.get(t.level)})"
            res[c.id] = (DELETE if ok else CHECK, t.id, why)
        elif same_nc:
            t = same_nc[0]
            ok = t.status == c.status
            res[c.id] = (DELETE if ok else CHECK, t.id, "دو پرونده‌ی بی‌کدِ هم‌مقطع؛ دوره‌های این یکی در آن یکی هست"
                         + ("" if ok else f" (وضعیت‌ها فرق دارد: این {STATUS_FA.get(c.status)}، آن {STATUS_FA.get(t.status)})"))
    coded_same = {}
    for c in cs:
        if code(c) and c.status != "CANCELLED":
            coded_same.setdefault((c.level, c.status), []).append(c)
    for (lv, st), lst in coded_same.items():
        if len(lst) > 1:
            for c in lst:
                others = [o for o in lst if o.id != c.id]
                res[c.id] = (CHECK, others[0].id, f"دو کد موسسه برای یک مقطع ({' و '.join(code(x) for x in lst)})؛ کد درست کدام است؟")
    return res


HEAD = PatternFill("solid", fgColor="2E75B6")
ZEBRA = PatternFill("solid", fgColor="EEF3FA")


def report(out):
    wb = Workbook()
    g = wb.active
    g.title = "راهنما"
    g.sheet_view.rightToLeft = True
    g.column_dimensions["A"].width = 120
    for line in ["یکی کردن پرونده‌های تکراریِ یک نفر — گزارش (هنوز چیزی عوض نشده)", "",
                 "هر ردیف یک پرونده است؛ پرونده‌های یک نفر پشت سر هم (ستون «نفر»).",
                 "«حذف» = این پرونده پاک می‌شود و مدرک، ردیف سنجش و دوره‌ی خدمتش به پرونده‌ی ستون «انتقال به» می‌رود (چیزی از بین نمی‌رود).",
                 "«نگه‌داشتن» = دست نمی‌خورد. «بررسی کنید» = تا شما «حذف» یا «نگه‌داشتن» ننویسید، دست نمی‌خورد.",
                 "برای حذف، «انتقال به» باید شناسه‌ی یکی از پرونده‌های دیگر همان نفر باشد (اگر پرونده چیزی برای انتقال ندارد خالی هم می‌شود).",
                 "پرونده‌ی قرارداددار یا فارغ‌التحصیل‌شده (با مدرک فارغ‌التحصیلی) حذف نمی‌شود.", "",
                 "بعد از بازبینی، فایل را ذخیره کنید و بگویید؛ با پشتیبان اعمال می‌شود."]:
        g.append([line])
    g["A1"].font = Font(bold=True, size=14)
    ws = wb.create_sheet("پرونده‌ها")
    ws.sheet_view.rightToLeft = True
    hdr = ["نفر", "نام", "کد ملی", "شناسه‌ی پرونده", "کد موسسه", "مقطع", "وضعیت", "دوره‌های خدمت", "مدرک", "قرارداد", "ردیف سنجش",
           "پیشنهاد", "انتقال به", "دلیل", "تصمیم شما"]
    widths = [6, 24, 13, 10, 14, 14, 12, 46, 7, 8, 9, 12, 10, 50, 13]
    ws.append(hdr)
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = w
        c = ws.cell(1, i)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), HEAD
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.freeze_panes = "A2"
    n = {KEEP: 0, DELETE: 0, CHECK: 0}
    with SessionLocal() as db:
        people = candidates(db)
        for pi, p in enumerate(people, 1):
            sug = suggest(db, p)
            for c in sorted(p.cases, key=lambda x: x.id):
                d, t, why = sug[c.id]
                n[d] += 1
                per = "؛ ".join(f"{code_engine.LEVELS.get(sp.level, sp.level)} {sp.entry_term or ''} {sp.entry_year or ''} {sp.accepted_university or ''} ({sp.status})"
                               for sp in c.service_periods) or "—"
                ws.append([pi, f"{p.first_name} {p.last_name}", p.national_id, c.id, code(c) or "بی‌کد",
                           code_engine.LEVELS.get(c.level, c.level), STATUS_FA.get(c.status, c.status), per,
                           sum(1 for x in c.documents if x.file_path and not x.shared_from), len(c.contracts),
                           db.query(models.SanjeshEntry).filter_by(case_id=c.id).count(), d, t, why, d])
                r = ws.max_row
                for k in range(1, 16):
                    ws.cell(r, k).alignment = Alignment(vertical="center", wrap_text=True)
                    if pi % 2 == 0:
                        ws.cell(r, k).fill = ZEBRA
                if d != KEEP:
                    ws.cell(r, 12).font = Font(bold=True, color="C00000" if d == DELETE else "9C5700")
    dv = DataValidation(type="list", formula1=f'"{KEEP},{DELETE},{CHECK}"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"O2:O{max(ws.max_row, 2)}")
    wb.save(out)
    print(f"گزارش: {out}\n  {len(people)} نفر — حذف {n[DELETE]}، بررسی {n[CHECK]}، نگه‌داشتن {n[KEEP]} پرونده")


def apply(path, yes):
    ws = load_workbook(path, data_only=True)["پرونده‌ها"]
    h = [str(c.value or "").strip() for c in ws[1]]
    rows = [dict(zip(h, [c.value for c in r])) for r in ws.iter_rows(min_row=2) if any(c.value is not None for c in r)]
    plan = [(int(r["شناسه‌ی پرونده"]), int(r["انتقال به"]) if r.get("انتقال به") not in (None, "") else None, r)
            for r in rows if str(r.get("تصمیم شما") or "").strip() == DELETE]
    print(f"حذف: {len(plan)} پرونده")
    for cid, t, r in plan:
        print(f"  {r['نام']}: پرونده‌ی {cid} ({r['کد موسسه']}) ← انتقال به {t or '—'}")
    if not yes:
        print("پیش‌نمایش؛ برای اعمال --yes")
        return 0
    from app import auto_backup
    print("پشتیبان:", auto_backup.run_backup("پیش از یکی کردن پرونده‌های تکراری (D-173)").get("folder"))
    _install_excel_hooks()
    ok, bad = 0, []
    with SessionLocal() as db:
        owner = db.query(models.User).filter_by(is_owner=True).first() or db.query(models.User).filter_by(role="دسترسی_کل").first()
        for cid, tid, r in plan:
            c = db.get(models.Case, cid)
            if c is None:
                bad.append(f"{cid}: پیدا نشد")
                continue
            t = db.get(models.Case, tid) if tid else None
            try:
                services.delete_case(db, c, reason="پرونده‌ی تکراری (گزارش یکی کردن پرونده‌ها، D-173)", user_id=owner.id, target=t)
                db.commit()
                ok += 1
            except ValueError as e:
                db.rollback()
                bad.append(f"{r['نام']} — پرونده‌ی {cid}: {e}")
    print(f"اعمال شد: {ok} پرونده حذف شد")
    for b in bad:
        print("  -", b)
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["report", "apply"])
    ap.add_argument("xlsx")
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()
    return report(a.xlsx) if a.cmd == "report" else apply(a.xlsx, a.yes)


if __name__ == "__main__":
    sys.exit(main() or 0)

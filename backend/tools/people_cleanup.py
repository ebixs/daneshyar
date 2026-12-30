r"""
D-172: پاک‌سازی افراد — گزارش اکسل با ستون «تصمیم شما»، بعد اعمال همان اکسل (با پشتیبان).

  شیت «اصلاح نام»: نام خانوادگیِ تکرارشده داخل «نام» (مثل «داوود نمونه‌نسب | نمونه‌نسب») ← «اسماعیل».
  شیت «ثبت خالی»: شخص بی‌نام («؟ ؟») و بی‌همه‌چیز (بی مدرک، قرارداد، سنجش، پوشه) ← حذف کامل.
  شیت «افراد تکراری»: هر گروه یک نفر با چند ثبت؛ «نگه‌داشته شود» = ثبت اصلی؛ تصمیم «ادغام» ← بقیه در آن ادغام می‌شوند
  (identity_repair.merge_people: جای خالی پر، پرونده‌ها و ردیف‌های سنجش به یک نفر، پرونده‌ی خالیِ کددار در پرونده‌ی واقعی).

از پوشه‌ی backend:
    .venv\Scripts\python.exe tools\people_cleanup.py report "<مسیر گزارش>.xlsx"
    .venv\Scripts\python.exe tools\people_cleanup.py apply  "<مسیر گزارش>.xlsx"            ← فقط پیش‌نمایش
    .venv\Scripts\python.exe tools\people_cleanup.py apply  "<مسیر گزارش>.xlsx" --yes      ← پشتیبان، بعد اعمال
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from openpyxl import Workbook, load_workbook  # noqa: E402
from openpyxl.styles import Alignment, Font, PatternFill  # noqa: E402
from openpyxl.worksheet.datavalidation import DataValidation  # noqa: E402

from app import models, services  # noqa: E402
from app.database import SessionLocal, _install_excel_hooks  # noqa: E402
from app.engines import code_engine  # noqa: E402

JUNK = re.compile(r"[\s؟?\-—]*")
STATUS_FA = {"ACTIVE": "فعال", "SANJESH": "در سنجش", "GRADUATED": "فارغ‌التحصیل", "CANCELLED": "کنسلی", "DORMANT": "راکد"}
MERGE, SEPARATE, CHECK = "ادغام", "دو نفر جدا", "بررسی کنید"


def _name(p):
    return f"{p.first_name or ''} {p.last_name or ''}".strip()


def _doubled(p):
    f, l = " ".join((p.first_name or "").split()), " ".join((p.last_name or "").split())
    return f[: -len(l) - 1] if l and f.endswith(" " + l) and len(f) > len(l) + 1 else None


def _info(db, p):
    cases = db.query(models.Case).filter_by(person_id=p.id).all()
    docs = sum(1 for c in cases for d in c.documents if d.file_path)
    contracts = sum(len(c.contracts) for c in cases)
    sj = db.query(models.SanjeshEntry).filter((models.SanjeshEntry.person_id == p.id) | (models.SanjeshEntry.national_id == p.national_id)).count()
    case_txt = "؛ ".join(f"{c.institute_code or c.agency_code or 'بی‌کد'} {code_engine.LEVELS.get(c.level, c.level)} {STATUS_FA.get(c.status, c.status)}"
                        for c in cases) or "بی‌پرونده"
    adv = "، ".join(sorted({c.advisor.full_name for c in cases if c.advisor})) or ""
    return {"cases": cases, "case_txt": case_txt, "docs": docs, "contracts": contracts, "sj": sj, "adv": adv,
            "folder": any(c.folder_path for c in cases)}


def _junk_people(db):
    out = []
    for p in db.query(models.Person).all():
        if JUNK.fullmatch(f"{p.first_name or ''}{p.last_name or ''}"):
            i = _info(db, p)
            empty = not i["docs"] and not i["contracts"] and not i["sj"] and not i["folder"]
            out.append((p, i, empty))
    return out


def _groups(db):
    """جفت‌های «کیفیت داده» (همان قاعده‌ی تطبیق نام) ← گروه‌ها (union-find)."""
    from app.routers.data_quality import _duplicates
    people = db.query(models.Person).all()
    pairs = _duplicates(people)
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for d in pairs:
        parent[find(d["a"]["person_id"])] = find(d["b"]["person_id"])
    groups = {}
    for d in pairs:
        for side in ("a", "b"):
            groups.setdefault(find(d[side]["person_id"]), set()).add(d[side]["person_id"])
    by_id = {p.id: p for p in people}
    return [[by_id[i] for i in sorted(g)] for g in groups.values()]


def _suggest(db, members):
    infos = {p.id: _info(db, p) for p in members}
    real = [p for p in members if not services.is_temp_national_id(p.national_id)]
    real_valid = [p for p in real if services.valid_national_id(p.national_id)]
    phones = {(p.phone_mobile or "")[-10:] for p in members if (p.phone_mobile or "").strip()}
    nids = sorted({p.national_id for p in real})
    lv_groups = [{("01" if c.level == "01" else "07" if c.level == "07" else "U") for c in infos[p.id]["cases"]} for p in members]
    lv_groups = [g for g in lv_groups if g]
    if len(nids) == 2 and _near(*nids):
        decision, why = CHECK, f"کد ملی‌ها تقریباً یکی‌اند ({nids[0]} و {nids[1]})؛ احتمالاً اشتباه تایپی ← اگر یک نفر است «ادغام»"
    elif len(nids) > 1:
        decision, why = SEPARATE, "دو کد ملی واقعیِ متفاوت؛ احتمالاً دو نفرند (اگر یکی کد ملی غلط است، «ادغام» بزنید)"
    elif len(lv_groups) > 1 and not set.intersection(*lv_groups):
        decision, why = CHECK, "یکی دیپلم/مهارت و دیگری دانشگاهی است؛ مطمئن شوید یک نفرند"
    elif len(phones) > 1:
        decision, why = CHECK, "شماره‌ی همراه متفاوت؛ شاید دو نفر هم‌نام‌اند"
    else:
        decision, why = MERGE, "یک نفر با چند ثبت (کد ملی موقت)"
    rank = lambda p: (p in real_valid, p in real, infos[p.id]["docs"] + infos[p.id]["contracts"] * 5, infos[p.id]["sj"], -p.id)
    keep = max(members, key=rank)
    return decision, why, keep, infos


def _near(a: str, b: str) -> bool:
    """دو کد ملی با جابه‌جایی/یک رقم اختلاف (مثل 9900000080 و 9900000008)."""
    if len(a) != len(b):
        return False
    if sum(x != y for x, y in zip(a, b)) <= 2:
        return True
    return a[1:] == b[:-1] or b[1:] == a[:-1] or sorted(a) == sorted(b) and sum(x != y for x, y in zip(a, b)) <= 4


def _strip_q(p) -> bool:
    """«؟» جامانده از ورود اکسل در نام ← پاک (اگر چیزی از نام می‌ماند)."""
    changed = False
    for f in ("first_name", "last_name"):
        v = getattr(p, f) or ""
        nv = " ".join(w for w in v.split() if w not in ("؟", "?"))
        if nv and nv != v.strip():
            setattr(p, f, nv)
            changed = True
    return changed


HEAD = PatternFill("solid", fgColor="2E75B6")
ZEBRA = PatternFill("solid", fgColor="EEF3FA")
KEEPF = PatternFill("solid", fgColor="E2EFDA")


def _sheet(wb, title, headers, widths):
    ws = wb.create_sheet(title)
    ws.sheet_view.rightToLeft = True
    ws.append(headers)
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = w
        c = ws.cell(1, i)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), HEAD
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.freeze_panes = "A2"
    return ws


def report(out: str) -> None:
    wb = Workbook()
    guide = wb.active
    guide.title = "راهنما"
    guide.sheet_view.rightToLeft = True
    guide.column_dimensions["A"].width = 120
    with SessionLocal() as db:
        names = [(p, _doubled(p)) for p in db.query(models.Person).all() if _doubled(p)]
        junk = _junk_people(db)
        groups = [(g, *_suggest(db, g)) for g in _groups(db)]
        groups.sort(key=lambda x: ({MERGE: 0, CHECK: 1, SEPARATE: 2}[x[1]], _name(x[3])))
        for line in [
            "پاک‌سازی افراد — گزارش (هنوز چیزی عوض نشده)",
            "",
            f"۱) «اصلاح نام»: {len(names)} نفر که نام خانوادگی‌شان داخل «نام» هم آمده. پیشنهاد در ستون «نام درست» است؛ اگر جایی غلط است، همان‌جا درستش کنید یا «تصمیم شما» را «نه» بگذارید.",
            f"۲) «ثبت خالی»: {len(junk)} ثبت بی‌نام («؟ ؟»). «حذف» فقط برای ثبتی که هیچ مدرک، قرارداد، ردیف سنجش یا پوشه‌ای ندارد پیشنهاد شده.",
            f"۳) «افراد تکراری»: {len(groups)} گروه. هر گروه = یک نفر با چند ثبت. ردیف سبز («نگه‌داشته شود» = ✓) ثبت اصلی است؛ بقیه‌ی گروه در آن ادغام می‌شوند.",
            "   • «ادغام»: جاهای خالیِ ثبت اصلی از بقیه پر می‌شود؛ پرونده‌ها، مدارک، قرارداد و ردیف‌های سنجش همه به همان یک نفر می‌رسند. چیزی پاک نمی‌شود.",
            "   • «دو نفر جدا»: دست نمی‌خورد. «بررسی کنید»: تا شما «ادغام» یا «دو نفر جدا» ننویسید، دست نمی‌خورد.",
            "   • برای عوض کردن ثبت اصلی، ✓ را به ردیف دیگرِ همان گروه ببرید (فقط یک ✓ در هر گروه).",
            "   • تصمیم هر گروه از ستون «تصمیم شما»ی ردیف ✓دار خوانده می‌شود.",
            "",
            "بعد از بازبینی، فایل را ذخیره کنید و بگویید؛ با پشتیبان کامل اعمال می‌شود.",
        ]:
            guide.append([line])
        guide["A1"].font = Font(bold=True, size=14)

        ws = _sheet(wb, "اصلاح نام", ["شناسه", "نام فعلی", "نام خانوادگی", "نام درست", "کد ملی", "پرونده‌ها", "تصمیم شما"],
                    [8, 30, 22, 22, 14, 40, 12])
        for p, fix in names:
            ws.append([p.id, p.first_name, p.last_name, fix, p.national_id, _info(db, p)["case_txt"], "بله"])
        dv = DataValidation(type="list", formula1='"بله,نه"', allow_blank=True)
        ws.add_data_validation(dv)
        dv.add(f"G2:G{max(ws.max_row, 2)}")

        ws = _sheet(wb, "ثبت خالی", ["شناسه", "کد ملی", "پرونده‌ها", "دوره (دانشگاه)", "مدرک", "قرارداد", "سنجش", "پوشه", "پیشنهاد", "تصمیم شما"],
                    [8, 14, 40, 22, 8, 8, 8, 8, 30, 12])
        for p, i, empty in junk:
            uni = "، ".join(f"{sp.accepted_university or ''} {sp.entry_term or ''} {sp.entry_year or ''}".strip()
                            for c in i["cases"] for sp in c.service_periods)
            ws.append([p.id, p.national_id, i["case_txt"], uni, i["docs"], i["contracts"], i["sj"], "دارد" if i["folder"] else "",
                       "حذف (هیچ اطلاعاتی ندارد)" if empty else "نگه‌داشتن (اطلاعات دارد)", "حذف" if empty else "نگه‌داشتن"])
        dv = DataValidation(type="list", formula1='"حذف,نگه‌داشتن"', allow_blank=True)
        ws.add_data_validation(dv)
        dv.add(f"J2:J{max(ws.max_row, 2)}")

        ws = _sheet(wb, "افراد تکراری", ["گروه", "نگه‌داشته شود", "شناسه", "نام", "کد ملی", "تلفن همراه", "پرونده‌ها", "مدرک بارگذاری‌شده",
                                          "قرارداد", "ردیف سنجش", "کارشناس", "پیشنهاد", "دلیل", "تصمیم شما"],
                    [7, 10, 8, 26, 16, 14, 46, 10, 8, 9, 22, 12, 40, 13])
        dv = DataValidation(type="list", formula1=f'"{MERGE},{SEPARATE},{CHECK}"', allow_blank=True)
        dv2 = DataValidation(type="list", formula1='"✓"', allow_blank=True)
        ws.add_data_validation(dv)
        ws.add_data_validation(dv2)
        for gi, (members, decision, why, keep, infos) in enumerate(groups, 1):
            ordered = [keep] + [p for p in members if p.id != keep.id]
            for p in ordered:
                i = infos[p.id]
                ws.append([gi, "✓" if p.id == keep.id else "", p.id, _name(p), p.national_id, p.phone_mobile or "", i["case_txt"],
                           i["docs"], i["contracts"], i["sj"], i["adv"], decision, why, decision])
                r = ws.max_row
                for c in range(1, 15):
                    ws.cell(r, c).alignment = Alignment(vertical="center", wrap_text=True)
                    if p.id == keep.id:
                        ws.cell(r, c).fill = KEEPF
                    elif gi % 2 == 0:
                        ws.cell(r, c).fill = ZEBRA
                if decision != MERGE:
                    ws.cell(r, 12).font = Font(bold=True, color="C00000")
        dv.add(f"N2:N{max(ws.max_row, 2)}")
        dv2.add(f"B2:B{max(ws.max_row, 2)}")
        ws.auto_filter.ref = f"A1:N{ws.max_row}"
    wb.save(out)
    n = {MERGE: 0, CHECK: 0, SEPARATE: 0}
    for g in groups:
        n[g[1]] += 1
    print(f"گزارش: {out}")
    print(f"  اصلاح نام: {len(names)} | ثبت خالی: {len(junk)} (حذف پیشنهادی {sum(1 for j in junk if j[2])})")
    print(f"  افراد تکراری: {len(groups)} گروه ({sum(len(g[0]) for g in groups)} ثبت) — ادغام {n[MERGE]}، بررسی {n[CHECK]}، دو نفر جدا {n[SEPARATE]}")


def _read(path):
    wb = load_workbook(path, data_only=True)
    def rows(name):
        ws = wb[name]
        h = [str(c.value or "").strip() for c in ws[1]]
        return [dict(zip(h, [c.value for c in r])) for r in ws.iter_rows(min_row=2) if any(c.value is not None for c in r)]
    return rows("اصلاح نام"), rows("ثبت خالی"), rows("افراد تکراری")


def _digits(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        v = int(v)
    return re.sub(r"\D", "", str(v).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")))


def _apply_row_fixes(db, p, row, owner) -> str:
    """کد ملی/تلفن همراهی که کاربر در ردیف ثبت اصلی نوشته (معتبر و مال کس دیگری نباشد) ← روی نفر؛ تلفنِ دو شماره‌ی چسبیده ← جدا."""
    out = []
    raw = str(row.get("کد ملی") or "")
    nid = "" if raw.upper().startswith("TMP") else _digits(raw if not isinstance(row.get("کد ملی"), float) else row.get("کد ملی"))
    if nid and len(nid) <= 10:
        nid = nid.zfill(10)
        if nid != p.national_id:
            if not services.valid_national_id(nid):
                out.append(f"کد ملی {nid} نامعتبر است؛ عوض نشد")
            elif db.query(models.Person).filter(models.Person.national_id == nid, models.Person.id != p.id).first():
                out.append(f"کد ملی {nid} مال شخص دیگری است؛ عوض نشد")
            else:
                services.log_action(db, user_id=owner.id, entity_type="people", entity_id=p.id, action="PERSON_UPDATED",
                                    detail={"national_id": [p.national_id, nid], "reason": "اصلاح در گزارش افراد تکراری (D-172)"})
                out.append(f"کد ملی {p.national_id} ← {nid}")
                p.national_id = nid
    ph = _digits(row.get("تلفن همراه"))
    ph = "0" + ph if len(ph) == 10 and ph.startswith("9") else ph
    cur = _digits(p.phone_mobile)
    if len(cur) == 22 and not (len(ph) == 11 and ph.startswith("09") and ph != cur):
        a, b = cur[:11], cur[11:]
        if a.startswith("09") and b.startswith("09"):
            p.phone_mobile = a
            if not (p.phone_landline or "").strip():
                p.phone_landline = b
            out.append(f"دو شماره‌ی چسبیده جدا شد: {a} و {b}")
    elif len(ph) == 11 and ph.startswith("09") and ph != cur:
        if p.phone_mobile and not (p.phone_landline or "").strip():
            p.phone_landline = p.phone_mobile
        out.append(f"تلفن {p.phone_mobile or '—'} ← {ph}")
        p.phone_mobile = ph
    return "؛ ".join(out)


def _counts(db):
    return (db.query(models.Document).filter(models.Document.file_path.isnot(None)).count(),
            db.query(models.Contract).count(), db.query(models.PaymentPlanRow).count(),
            db.query(models.SanjeshEntry).filter(models.SanjeshEntry.case_id.isnot(None)).count(),
            db.query(models.Graduation).count())


def _period_keys(db, person_ids):
    """دوره‌های خدمت این افراد (مقطع، سال، ورودی) — بعد از ادغام همه باید روی نفر اصلی باشند (تکراریِ عین هم یکی می‌شود)."""
    return {(sp.level, sp.entry_year, sp.entry_term)
            for c in db.query(models.Case).filter(models.Case.person_id.in_(person_ids)) for sp in c.service_periods}


def apply(path: str, yes: bool) -> int:
    names, junk, dups = _read(path)
    plan_names = [(int(r["شناسه"]), str(r["نام درست"]).strip()) for r in names if str(r.get("تصمیم شما") or "").strip() == "بله" and r.get("نام درست")]
    plan_junk = [int(r["شناسه"]) for r in junk if str(r.get("تصمیم شما") or "").strip() == "حذف"]
    groups, problems = {}, []
    for r in dups:
        groups.setdefault(r["گروه"], []).append(r)
    plan_merge = []
    for g, rs in groups.items():
        keep = [r for r in rs if str(r.get("نگه‌داشته شود") or "").strip() == "✓"]
        if len(keep) != 1:
            problems.append(f"گروه {g}: باید دقیقاً یک ✓ داشته باشد ({len(keep)})")
            continue
        dec = lambda r: str(r.get("تصمیم شما") or "").strip()
        k = keep[0]
        if dec(k) == MERGE:
            plan_merge.append((g, int(k["شناسه"]), [int(r["شناسه"]) for r in rs if r is not k], k))
        elif dec(k) == SEPARATE:
            # ✓دار نفر دیگری است ولی بقیه‌ی گروه «ادغام» ← آن‌ها با هم یکی می‌شوند (اولی ثبت اصلی)
            rest = [r for r in rs if r is not k and dec(r) == MERGE]
            if len(rest) >= 2:
                plan_merge.append((g, int(rest[0]["شناسه"]), [int(r["شناسه"]) for r in rest[1:]], rest[0]))
    print(f"اصلاح نام: {len(plan_names)} | حذف ثبت خالی: {len(plan_junk)} | ادغام: {len(plan_merge)} گروه "
          f"({sum(len(m[2]) for m in plan_merge)} ثبت در ثبت اصلی)")
    for g, keep_id, others, row in plan_merge:
        print(f"  گروه {g}: {keep_id} ← {others}")
    for p in problems:
        print("  ✘", p)
    if problems:
        print("اول این‌ها را در اکسل درست کنید؛ چیزی عوض نشد.")
        return 1
    if not yes:
        print("پیش‌نمایش؛ برای اعمال --yes")
        return 0
    from app import auto_backup
    from app.identity_repair import merge_people
    from app.routers.purge import _purge
    print("پشتیبان:", auto_backup.run_backup("پیش از پاک‌سازی افراد (D-172)").get("folder"))
    _install_excel_hooks()  # نام‌ها و ادغام‌ها به اکسل‌های موسسه هم برسد
    done = {"names": 0, "junk": 0, "merged": 0, "skipped": [], "fixed": []}
    with SessionLocal() as db:
        owner = db.query(models.User).filter_by(is_owner=True).first() or db.query(models.User).filter_by(role="دسترسی_کل").first()
        for pid, fix in plan_names:
            p = db.get(models.Person, pid)
            if p is None or not _doubled(p):
                done["skipped"].append(f"نام {pid}: دیگر تکراری نیست")
                continue
            old = p.first_name
            p.first_name = fix
            services.log_action(db, user_id=owner.id, entity_type="people", entity_id=p.id, action="PERSON_UPDATED",
                                detail={"first_name": [old, fix], "reason": "نام خانوادگی تکراری داخل نام (D-172)"})
            done["names"] += 1
        db.commit()
        for pid in plan_junk:
            p = db.get(models.Person, pid)
            if p is None or not JUNK.fullmatch(f"{p.first_name or ''}{p.last_name or ''}"):
                done["skipped"].append(f"ثبت خالی {pid}: دیگر خالی نیست")
                continue
            i = _info(db, p)
            if i["docs"] or i["contracts"] or i["sj"] or i["folder"]:
                done["skipped"].append(f"ثبت خالی {pid}: اطلاعات دارد؛ حذف نشد")
                continue
            _purge(db, p, "", False, owner)  # commit داخلش
            done["junk"] += 1
        import app.identity_repair as ir
        real_combine = ir.combine_cases
        for g, keep_id, others, row in plan_merge:
            keep = db.get(models.Person, keep_id)
            if keep is None:
                done["skipped"].append(f"گروه {g}: ثبت اصلی {keep_id} نیست")
                continue
            clean_names = {}
            for oid in others:
                o = db.get(models.Person, oid)
                if o is not None and not any(w in ("؟", "?") for w in f"{o.first_name} {o.last_name}".split()) and o.first_name and o.last_name:
                    clean_names[oid] = (o.first_name, o.last_name)
            for oid in others:
                o = db.get(models.Person, oid)
                if o is None:
                    continue
                note = ""
                for combine in (True, False):  # اگر یکی کردن پرونده‌ها چیزی را از بین می‌برد: نفر یکی، پرونده‌ها جدا
                    ir.combine_cases = real_combine if combine else (lambda *a, **k: 0)
                    try:
                        before, periods = _counts(db), _period_keys(db, [keep.id, o.id])
                        live_before = {(c.level, c.status) for c in db.query(models.Case).filter(models.Case.person_id.in_([keep.id, o.id]))
                                       if c.status in ("ACTIVE", "SANJESH")}
                        knid = keep.national_id
                        ir.merge_people(db, knid, o.national_id, owner.id)
                        db.flush()
                        keep = db.query(models.Person).filter_by(national_id=knid).first()
                        after, lost = _counts(db), periods - _period_keys(db, [keep.id])
                        if after != before:  # هیچ مدرک، قرارداد، قسط، ردیف سنجش یا فارغ‌التحصیلی نباید کم شود
                            raise RuntimeError(f"مدرک/قرارداد کم می‌شد {before} ← {after}")
                        if lost:
                            raise RuntimeError(f"دوره‌ی خدمت از دست می‌رفت: {sorted(lost)}")
                        live_after = {(c.level, c.status) for c in db.query(models.Case).filter_by(person_id=keep.id)}
                        if live_before - live_after:  # پرونده‌ی فعال/در سنجش نباید فارغ‌التحصیل یا ناپدید شود
                            raise RuntimeError(f"پرونده‌ی فعال/در سنجش از دست می‌رفت: {sorted(live_before - live_after)}")
                        _strip_q(keep)
                        if any(w in ("؟", "?") for w in f"{keep.first_name} {keep.last_name}".split()) and clean_names.get(oid):
                            old_n = (keep.first_name, keep.last_name)
                            keep.first_name, keep.last_name = clean_names[oid]  # نام تمیزِ ثبت دیگر به‌جای نامِ «؟»دار
                            services.log_action(db, user_id=owner.id, entity_type="people", entity_id=keep.id, action="PERSON_UPDATED",
                                                detail={"name": [" ".join(old_n), " ".join(clean_names[oid])], "reason": "ادغام (D-172)"})
                        db.commit()
                        done["merged"] += 1
                        if not combine:
                            done["skipped"].append(f"گروه {g}: {keep.first_name} {keep.last_name} یکی شد ولی پرونده‌هایش جدا ماند ({note})")
                        break
                    except Exception as e:  # noqa: BLE001
                        db.rollback()
                        keep = db.get(models.Person, keep_id)
                        note = f"{type(e).__name__}: {e}"
                        if not combine:
                            done["skipped"].append(f"گروه {g}: ادغام {oid} ← {keep_id} نشد: {note}")
                ir.combine_cases = real_combine
            # اصلاحِ کد ملی و تلفنی که در ستون‌های اکسل نوشته شده (ردیف ثبت اصلی)
            keep = db.get(models.Person, keep_id)
            if keep is not None:
                fix = _apply_row_fixes(db, keep, row, owner)
                if fix:
                    db.commit()
                    done["fixed"].append(f"گروه {g}: {keep.first_name} {keep.last_name} — {fix}")
    print(f"اعمال شد: نام {done['names']} | حذف {done['junk']} | ادغام {done['merged']} ثبت")
    for s in done["fixed"]:
        print("  ✔", s)
    for s in done["skipped"]:
        print("  -", s)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["report", "apply"])
    ap.add_argument("xlsx")
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()
    if a.cmd == "report":
        report(a.xlsx)
        return 0
    return apply(a.xlsx, a.yes)


if __name__ == "__main__":
    sys.exit(main())

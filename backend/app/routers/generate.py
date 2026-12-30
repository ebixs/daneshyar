"""
تولید قرارداد Word + فیش اقساط و فرم ثبت‌نام، و ذخیره در پوشه‌ی پرونده (D-18، WORKFLOW بخش ۷).
اگر LibreOffice روی سیستم نصب باشد، نسخه‌ی PDF هم کنارش ساخته می‌شود.
"""
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import models, services
from ..config import FILES_ROOT, STAMP_PATH, TEMPLATES_DIR
from ..database import get_db
from ..engines import form_engine, code_engine, doc_engine as de, folder_engine as fe
from ..engines.installment_engine import EXC_LABELS

router = APIRouter(prefix="/cases/{case_id}/generate", tags=["generate"])

GOALS = {"01": "دیپلم", "07": "مهارت", "02": "کاردانی", "03": "کارشناسی", "04": "کارشناسی ارشد",
         "05": "کاردانی، کارشناسی", "06": "کارشناسی پیوسته"}


class GenerateIn(BaseModel):
    with_stamp: bool = False  # D-89: مهر و امضای خودکار موسسه — فقط بعد از تأیید مالی و مدیر
    major: Optional[str] = None
    issued_from: Optional[str] = None  # اگر داده شود روی پرونده‌ی فرد هم ذخیره می‌شود


def _case_folder(case: models.Case, db: Session) -> Path:
    """پوشه‌ی پرونده؛ اگر هنوز نیست خودکار ساخته می‌شود (D-97)."""
    try:
        return services.ensure_case_folder(db, case)
    except fe.FolderError as e:
        raise HTTPException(400, str(e))


def _to_pdf(docx: Path) -> Optional[Path]:
    """نسخه‌ی PDF کنار Word فقط اگر LibreOffice نصب است (مثل قبل). «مشاهده» در سامانه جداست (preview.py، D-117)."""
    import os

    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe or os.getenv("DOCS_PDF", "1") == "0":
        return None
    try:
        subprocess.run([exe, "--headless", "--convert-to", "pdf", "--outdir", str(docx.parent), str(docx)],
                       check=True, timeout=90, capture_output=True)
    except (subprocess.SubprocessError, OSError):
        return None
    pdf = docx.with_suffix(".pdf")
    return pdf if pdf.exists() else None


def _save(doc, dest: Path) -> dict:
    dest.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(dest))
    pdf = _to_pdf(dest)
    folder = dest.parent.parent
    rel = lambda p: str(p.relative_to(folder)).replace("\\", "/")
    return {"docx": rel(dest), "pdf": rel(pdf) if pdf else None}


def _stamp_for(case, wanted: bool) -> Optional[Path]:
    if not wanted:
        return None
    if case.finance_approval != "APPROVED" or case.manager_approval != "APPROVED":
        raise HTTPException(409, "مهر و امضای خودکار فقط بعد از تأیید «مالی» و «مدیر» این پرونده درج می‌شود")
    if not STAMP_PATH.is_file():
        raise HTTPException(409, "تصویر مهر و امضای موسسه هنوز در «تنظیمات» بارگذاری نشده است")
    return STAMP_PATH


def _photo(case) -> Optional[Path]:
    for d in case.documents:
        if d.doc_type == "عکس پرسنلی" and d.file_path and Path(d.file_path).suffix.lower() in (".jpg", ".jpeg", ".png") and Path(d.file_path).is_file():
            return Path(d.file_path)
    return None


def _code(case) -> str:
    return case.institute_code or case.agency_code or "بدون کد"


def _prepays(contract) -> list:
    """D-189: هر پیش‌پرداخت جدا (اولی با شناسه‌ی قرارداد، بقیه با شناسه‌ی خودشان) به ترتیب تاریخ؛ هزینه سنجش (جدا) نه."""
    extra = [x for x in (contract.extra_payments or []) if not x.get("separate")]
    first = (contract.prepay_amount or 0) - sum(x.get("amount", 0) for x in extra)
    out = [{"amount": first, "date": contract.prepay_date or "", "ref": contract.payment_ref or ""}] if first > 0 else []
    out += [{"amount": x.get("amount", 0), "date": x.get("date") or "", "ref": x.get("ref") or ""} for x in extra]
    return sorted(out, key=lambda p: p["date"] or "")


def _plan_note(contract) -> str:
    """D-175: فاصله‌ی اقساط و تنفس ارشد، به زبان قرارداد."""
    from ..engines.installment_engine import INTERVAL_LABELS, fmt_rial
    parts = []
    if (contract.interval_months or 1) > 1:
        parts.append(f"پرداخت اقساط {INTERVAL_LABELS[contract.interval_months]}")
    if contract.freeze_amount:
        rows = sorted((r for r in contract.payment_plan_rows if r.kind == "installment"), key=lambda r: r.seq)
        post = next((r for r in rows if "after_freeze" in (r.exception_reasons or [])), None)
        parts.append(f"پس از پرداخت مجموع {fmt_rial(contract.freeze_amount)} ریال، پرداخت اقساط تا اعلام نتیجه‌ی سنجش (قبولی) متوقف است"
                     + (f" و از تاریخ {post.due_date} ادامه می‌یابد" if post else ""))
    return "؛ ".join(parts)


@router.post("/contract/{contract_id}")
def generate_contract(case_id: int, contract_id: int, payload: GenerateIn = GenerateIn(), db: Session = Depends(get_db)):
    case = db.get(models.Case, case_id)
    contract = db.get(models.Contract, contract_id)
    if not case or not contract or contract.case_id != case_id:
        raise HTTPException(404, "قرارداد برای این پرونده پیدا نشد")
    if not (case.institute_code or case.agency_code):  # بدون کد، قرارداد نوشته نمی‌شود
        raise HTTPException(409, "پرونده هنوز کد موسسه ندارد؛ بدون کد قرارداد نوشته نمی‌شود")
    folder = _case_folder(case, db)
    person = case.person
    if payload.issued_from:
        person.issued_from = payload.issued_from
    current = sorted(case.service_periods, key=lambda s: s.id)[-1] if case.service_periods else None
    major = payload.major or (current.major if current else None) or ""
    # D-118: همه‌ی پرداخت‌های پیش از اقساط (به ترتیب تاریخ) و بعد اقساط
    rows = [{"seq": r.seq, "kind": r.kind, "title": getattr(r, "title", None), "due_date": r.due_date, "amount": r.amount,
             "is_exception": r.is_exception, "labels": [EXC_LABELS.get(x, x) for x in (r.exception_reasons or [])]}
            for r in sorted(contract.payment_plan_rows,
                            key=lambda r: (0, r.due_date, -r.seq) if r.kind == "prepay" else (1, "", r.seq))]
    d = de.ContractData(
        contract_type=contract.contract_type, contract_no=contract.contract_no, contract_date=contract.contract_date,
        advisor_name=case.advisor.full_name if case.advisor else "", title="آقای" if person.gender == "مرد" else "خانم" if person.gender == "زن" else "آقای/خانم",
        full_name=f"{person.first_name} {person.last_name}", father_name=person.father_name or "", national_id=person.national_id,
        phone=" ، ".join(x for x in (person.phone_mobile, person.phone_landline) if x), issued_from=person.issued_from or "",
        major=major, goal=GOALS.get(case.level, "") if case.level not in ("01", "07") else "مهارت / دیپلم",
        address="، ".join(x for x in (person.province, person.city, person.address) if x), postal_code=person.postal_code or "",
        total_amount=contract.total_amount, discount=contract.discount, prepay_amount=contract.prepay_amount,
        prepay_date=contract.prepay_date or "", payment_ref=contract.payment_ref or "",
        normal_installment=contract.normal_installment or 0, rows=rows,
        institute_code=case.institute_code or case.agency_code or "",
        separate_fees=[x for x in (getattr(contract, "extra_payments", None) or []) if x.get("separate")],
        plan_note=_plan_note(contract),
        prepays=_prepays(contract),
    )
    tpl = TEMPLATES_DIR / de.TEMPLATE_FILES[contract.contract_type]
    stamp = _stamp_for(case, payload.with_stamp)
    doc = de.fill_template(tpl, d.values(), slip_for=d, stamp=stamp) if tpl.is_file() else de.build_contract(d, stamp=stamp)
    no = contract.contract_no.replace("/", "-")
    out = _save(doc, folder / fe.SUBDIR_CONTRACT / f"قرارداد {_code(case)} ({no}).docx")
    contract.pdf_path = str(folder / (out["pdf"] or out["docx"]))
    services.log_action(db, user_id=None, entity_type="contracts", entity_id=contract.id, action="DOCUMENT_GENERATED",
                        detail={"files": out, "template": tpl.name if tpl.is_file() else "داخلی"})
    db.commit()
    return {**out, "template": "قالب Word موسسه" if tpl.is_file() else "قالب داخلی سامانه"}


@router.post("/registration-form")
def generate_form(case_id: int, payload: GenerateIn = GenerateIn(), db: Session = Depends(get_db)):
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    folder = _case_folder(case, db)
    p = case.person
    person = {c.name: getattr(p, c.name) for c in p.__table__.columns}
    current = sorted(case.service_periods, key=lambda s: s.id)[0] if case.service_periods else None
    info = {
        "code": _code(case), "level_label": code_engine.LEVELS.get(case.level, case.level),
        "education_system": case.education_system, "advisor_name": case.advisor.full_name if case.advisor else "",
        "entry": f"{current.entry_term} {current.entry_year}" if current else "", "date": services.today_jalali_str(),
        "agency": f"نمایندگی {case.agency.name}" if case.agency else "موسسه",
    }
    tpl = TEMPLATES_DIR / de.TEMPLATE_FILES["فرم"]
    from ..engines import edu_engine
    stage = edu_engine.stage_level(case)  # D-204: ۰۵ بعد از کاردانی ← تقاضانامه‌ی کارشناسی ناپیوسته
    sanjesh_form = form_engine.form_for(stage, case.education_system)
    edu0 = dict(person.get("education_info") or {})
    if not edu0.get("edu_group"):  # گروه آموزشی انتخابی خالی است → از رشته‌ی پرونده/سنجش/اولویت‌ها (فقط در فرم، نه در دیتابیس)
        sj = sorted(db.query(models.SanjeshEntry).filter_by(case_id=case.id), key=lambda e: -e.id)
        sj_majors = [m for e in sj for m in [*(e.majors or []), *(e.majors_ak or []), *(e.majors_pv or [])]]
        g = form_engine.guess_edu_group(current.major if current else "", *sj_majors, *(edu0.get("priorities") or []),
                                        edu0.get("last_major"))
        if g:
            person = {**person, "education_info": {**edu0, "edu_group": g}}
    if sanjesh_form is not None and not tpl.is_file():
        # D-107: همان «پیش‌نویس تقاضانامه»‌ی سنجش، پرشده
        doc = form_engine.build_sanjesh_form(sanjesh_form, person, term=current.entry_term if current else "",
                                             year=str(current.entry_year) if current else "", education_system=case.education_system,
                                             stage=stage)
    elif tpl.is_file():
        values = {k: de.fa(v) if v is not None else "" for k, v in person.items()}
        values.update({"کد_پرونده": de.fa(info["code"]), "مقطع": info["level_label"], "کارشناس": info["advisor_name"]})
        doc = de.fill_template(tpl, values)
    else:
        info["stamp"] = _stamp_for(case, payload.with_stamp)
        info["degrees"] = edu_engine.required_degrees(stage, person.get("education_info"))
        doc = de.build_registration_form(person, info, photo=_photo(case))
    out = _save(doc, folder / fe.SUBDIR_REGISTRATION / f"فرم ثبت نام {_code(case)}.docx")
    services.log_action(db, user_id=None, entity_type="cases", entity_id=case.id, action="DOCUMENT_GENERATED", detail={"files": out})
    db.commit()
    return out


@router.post("/commitment")
def generate_commitment(case_id: int, payload: GenerateIn = GenerateIn(), db: Session = Depends(get_db)):
    """D-201: «تعهد نامه»‌ی مدارک، پرشده از پرونده با تاریخ همان روز؛ کنار فرم ثبت‌نام ذخیره می‌شود."""
    case = db.get(models.Case, case_id)
    if not case:
        raise HTTPException(404, "پرونده پیدا نشد")
    folder = _case_folder(case, db)
    p = case.person
    if payload.issued_from:
        p.issued_from = payload.issued_from
    person = {c.name: getattr(p, c.name) for c in p.__table__.columns}
    current = sorted(case.service_periods, key=lambda s: s.id)[-1] if case.service_periods else None
    info = {"code": _code(case), "date": services.today_jalali_str(),
            "major": payload.major or (current.major if current else None) or ""}
    doc = de.build_commitment(person, info)
    out = _save(doc, folder / fe.SUBDIR_REGISTRATION / f"تعهدنامه {_code(case)}.docx")
    services.log_action(db, user_id=None, entity_type="cases", entity_id=case.id, action="DOCUMENT_GENERATED",
                        detail={"files": out, "kind": "تعهدنامه"})
    db.commit()
    return out

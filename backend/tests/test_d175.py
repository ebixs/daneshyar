"""
D-175: اقساط «یک ماه در میان» / «دو ماه در میان» و تنفس (فریز) ارشد تا جواب سنجش. داده‌ها ساختگی است.

    python -m tests.test_d175
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_175_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["EXCEL_WRITEBACK"] = "0"
os.environ["AUTO_BACKUP"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.engines import installment_engine as ie  # noqa: E402
from app.main import app  # noqa: E402

FAILED = []
M = 1_000_000


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:500])
    if not cond:
        FAILED.append(name)


def raises(**kw):
    try:
        ie.build_plan(**kw)
    except ie.PlanError:
        return True
    return False


def main():
    base = dict(total=400 * M, prepay=50 * M, prepay_date="1405/08/26", contract_date="1405/08/26", normal_amount=40 * M, installment_day=25)

    # ---- موتور: فاصله
    p = ie.build_plan(**{**base, "interval": 2})
    months = [r.due[0] * 12 + r.due[1] for r in p.installments]
    check("یک ماه در میان: فاصله‌ی همه‌ی اقساط ۲ ماه", all(b - a == 2 for a, b in zip(months, months[1:])), [ie.fmt_date(r.due) for r in p.installments])
    check("یک ماه در میان: جمع درست", p.prepay + p.installments_total == 400 * M)
    p = ie.build_plan(**{**base, "interval": 3})
    months = [r.due[0] * 12 + r.due[1] for r in p.installments]
    check("دو ماه در میان: فاصله‌ی ۳ ماه", all(b - a == 3 for a, b in zip(months, months[1:])))
    check("فاصله‌ی نامعتبر رد می‌شود", raises(**{**base, "interval": 4}))
    p1 = ie.build_plan(**base)
    check("بی‌فاصله‌ی تازه همان برنامه‌ی قبلی (هر ماه)", [ie.fmt_date(r.due) for r in p1.installments][:2] == ["1405/09/25", "1405/10/25"])

    # ---- موتور: تنفس
    p = ie.build_plan(**{**base, "freeze_amount": 200 * M, "resume_date": "1406/07/01"})
    inst = p.installments
    post = next(r for r in inst if "after_freeze" in r.reasons)
    before = [r for r in inst if r.seq < post.seq]
    check("تنفس: پیش‌پرداخت + اقساط پیش از تنفس = ۲۰ میلیون تومان", p.prepay + sum(r.amount for r in before) == 200 * M,
          [(ie.fmt_date(r.due), r.amount) for r in before])
    check("تنفس: اولین قسط پیش از تنفس ماه بعد از پیش‌پرداخت", ie.fmt_date(before[0].due) == "1405/09/25")
    check("تنفس: قسط آخرِ پیش از تنفس کسری و علامت‌دار", "freeze_fill" in before[-1].reasons and before[-1].amount == 30 * M, before[-1])
    check("تنفس: ادامه از اولین روز پرداخت بعد از تاریخ ادامه", ie.fmt_date(post.due) == "1406/07/25", ie.fmt_date(post.due))
    check("تنفس: جمع کل درست", p.prepay + p.installments_total == 400 * M)
    p = ie.build_plan(**{**base, "prepay": 200 * M, "freeze_amount": 200 * M, "resume_date": "1406/07/26"})
    check("تنفس: ۲۰ میلیون نقد ← قسطی پیش از تنفس نیست", "after_freeze" in p.installments[0].reasons
          and ie.fmt_date(p.installments[0].due) == "1406/08/25", [ie.fmt_date(r.due) for r in p.installments])
    check("تنفس بی تاریخ ادامه رد می‌شود", raises(**{**base, "freeze_amount": 200 * M}))
    check("تنفس بیشتر از کل رد می‌شود", raises(**{**base, "freeze_amount": 400 * M, "resume_date": "1406/07/01"}))
    check("تاریخ ادامه پیش از قسط‌های پیش از تنفس رد می‌شود", raises(**{**base, "freeze_amount": 200 * M, "resume_date": "1405/10/01"}))
    p = ie.build_plan(**{**base, "freeze_amount": 200 * M, "resume_date": "1406/07/01", "interval": 2})
    check("تنفس + یک ماه در میان", p.prepay + p.installments_total == 400 * M)

    # ---- API
    with TestClient(app) as c:
        s = c.post("/auth/setup", json={"full_name": "مالک", "username": "admin", "password": "secret1"}).json()
        c.headers["Authorization"] = "Bearer " + s["token"]
        uid = s["user"]["id"]
        p = c.post("/people", json={"first_name": "سارا", "last_name": "آزمون", "national_id": "0012345679", "gender": "زن"}).json()
        cid = c.post("/cases", json={"person_id": p["id"], "level": "04", "advisor_id": uid}).json()["id"]
        c.post(f"/cases/{cid}/allocate-code", json={"year": 1405, "entry": "01"})
        req = {"contract_type": "ارشد", "contract_date": "1405/08/26", "total_amount": 400 * M, "prepay_amount": 50 * M,
               "prepay_date": "1405/08/26", "normal_installment": 40 * M, "installment_day": 25,
               "freeze_amount": 200 * M, "resume_date": "1406/07/01"}
        pv = c.post("/installments/preview", json=req)
        check("پیش‌نمایش تنفس", pv.status_code == 200 and any("after_freeze" in (r["exception_labels"] and [k for k, v in ie.EXC_LABELS.items() if v in r["exception_labels"]]) for r in pv.json()["rows"]), pv.text)
        for ct in ("دانشگاهی", "دیپلم_و_مهارت"):  # D-187: تنفس برای همه‌ی مقطع‌ها
            ok = c.post("/installments/preview", json={**req, "contract_type": ct})
            check(f"D-187: تنفس برای «{ct}» هم", ok.status_code == 200 and any("ادامه" in " ".join(r["exception_labels"] or []) for r in ok.json()["rows"]), ok.text[:300])
        bad = c.post("/installments/preview", json={**req, "contract_type": "دانشگاهی", "resume_date": None})
        check("تنفس بی تاریخ ادامه ← ۴۲۲", bad.status_code == 422, bad.text)
        r = c.post(f"/cases/{cid}/contracts", json=req)
        check("قرارداد ارشد با تنفس ثبت شد", r.status_code == 200 and r.json()["freeze_amount"] == 200 * M and r.json()["resume_date"] == "1406/07/01", r.text)
        k = r.json()
        pre_before = [x for x in k["payment_plan_rows"] if x["kind"] == "installment" and "after_freeze" not in (x["exception_reasons"] or [])][:4]
        r = c.post(f"/cases/{cid}/contracts/{k['id']}/resume", json={"resume_date": "1406/11/10"})
        check("تغییر تاریخ ادامه بعد از جواب سنجش", r.status_code == 200 and r.json()["resume_date"] == "1406/11/10", r.text)
        rows = r.json()["payment_plan_rows"]
        post = next(x for x in rows if "after_freeze" in (x["exception_reasons"] or []))
        check("ادامه از تاریخ تازه", post["due_date"] == "1406/11/25", post)
        check("اقساط پیش از تنفس دست نخورد", [x for x in rows if x["kind"] == "installment" and x["seq"] < post["seq"]] == pre_before[: post["seq"] - 1], rows)
        check("جمع اقساط ثابت ماند", sum(x["amount"] for x in rows) == 400 * M)
        g = c.post(f"/cases/{cid}/generate/contract/{k['id']}", json={})
        check("قرارداد Word ساخته شد", g.status_code == 200, g.text[:300])
        r = c.post(f"/cases/{cid}/contracts", json={**req, "freeze_amount": None, "resume_date": None, "interval_months": 2})
        check("قرارداد یک ماه در میان ثبت شد", r.status_code == 200 and r.json()["interval_months"] == 2, r.text)
        c2 = c.post(f"/cases/{cid}/contracts/{r.json()['id']}/resume", json={"resume_date": "1406/11/10"})
        check("تغییر تاریخ ادامه برای قرارداد بی‌تنفس ← ۴۰۹", c2.status_code == 409)

    print("\nنتیجه:", "همه درست" if not FAILED else f"{len(FAILED)} خطا: {FAILED}")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())

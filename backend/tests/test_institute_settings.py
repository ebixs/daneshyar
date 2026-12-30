"""
مشخصات موسسه از تنظیمات: پیش‌فرض نمونه، ذخیره با «دسترسی کل»، چاپ در قرارداد، لوگوی سربرگ.

اجرا (از پوشه‌ی backend):
    python -m tests.test_institute_settings
"""
import io
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_inst_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["TEMPLATES_DIR"] = str(TMP / "templates")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.engines import doc_engine as de  # noqa: E402
from app.main import app  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:300])
    if not cond:
        FAILED.append(name)


def contract_text():
    d = de.ContractData("دانشگاهی", "011/05/01/1405", "1405/06/03", "زهرا کارشناس", "آقای", "علی نمونه", "محمود", "0012345678",
                        "09120000000", "تهران", "برق", "کاردانی", "تهران", "1234567890", 220_000_000, 0, 50_000_000,
                        "1405/06/04", "6298", 50_000_000, [])
    doc = de.build_contract(d)
    return de.body_text(doc) + de.header_text(doc)


def main():
    with TestClient(app) as c:
        s = c.post("/auth/setup", json={"full_name": "مدیر", "username": "admin", "password": "secret1"}).json()
        c.headers["Authorization"] = "Bearer " + s["token"]
        r = c.get("/settings/institute")
        check("پیش‌فرض نمونه", r.status_code == 200 and r.json()["name"] == "موسسه نمونه" and not r.json()["customized"], r.text)
        body = {"name": "آموزشگاه آزمایشی ستاره", "reg_no": "12345", "address": "شهر نمونه، خیابان یکم", "phone": "02111112222", "admin_phone": "09111112222"}
        r = c.put("/settings/institute", json=body)
        check("ذخیره‌ی مشخصات", r.status_code == 200 and r.json()["name"] == body["name"] and r.json()["customized"], r.text)
        check("نام کوتاه پذیرفته نمی‌شود", c.put("/settings/institute", json={**body, "name": "x"}).status_code == 422)
        t = contract_text()
        check("نام و نشانی تازه در قرارداد", "آموزشگاه آزمایشی ستاره" in t and "شهر نمونه، خیابان یکم" in t and "۱۲۳۴۵" in t, t[:300])
        check("نام نمونه دیگر نیست", "موسسه نمونه" not in t)
        check("لوگوی عمومی پیش‌فرض", c.get("/settings/logo/image").status_code == 200 and not c.get("/settings/institute").json()["has_logo"])
        from PIL import Image
        b = io.BytesIO()
        Image.new("RGB", (80, 80), (200, 30, 30)).save(b, "PNG")
        r = c.post("/settings/logo", files={"file": ("l.png", b.getvalue(), "image/png")})
        check("بارگذاری لوگو", r.status_code == 200 and r.json()["has_logo"], r.text)
        check("قرارداد با لوگوی خود موسسه ساخته می‌شود", de.logo_path().parent.name == "_تنظیمات" and bool(contract_text()))
        check("حذف لوگو", c.delete("/settings/logo").json()["has_logo"] is False and de.logo_path() == de.DEFAULT_LOGO)
        # کاربر غیر «دسترسی کل» نمی‌تواند تغییر دهد
        c.post("/users", json={"full_name": "کارشناس", "username": "k1", "password": "secret1", "role": "کارشناس"})
        tok = c.post("/auth/login", json={"username": "k1", "password": "secret1"}).json().get("token")
        r = c.put("/settings/institute", json=body, headers={"Authorization": f"Bearer {tok}"})
        check("کارشناس اجازه‌ی تغییر ندارد", bool(tok) and r.status_code == 403, (tok, r.status_code))
    if FAILED:
        print("شکست:", FAILED)
        sys.exit(1)
    print("همه موفق ✔")


if __name__ == "__main__":
    main()

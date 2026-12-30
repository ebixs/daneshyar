"""
D-202: «دو نفر جدا هستند» — هشدار «هم‌نام با کد ملی دیگر — شاید تکراری» برای جفتِ تأییدشده در جستجو و
«اصلاح داده» دیگر نمی‌آید؛ فقط مدیر/دسترسی کل؛ برگشت‌پذیر. داده‌ها ساختگی است.

    python -m tests.test_d202
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_202_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["EXCEL_WRITEBACK"] = "0"
os.environ["AUTO_BACKUP"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:400])
    if not cond:
        FAILED.append(name)


def main():
    with TestClient(app) as c:
        s = c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()
        A = {"Authorization": "Bearer " + s["token"]}
        me = s["user"]["id"]
        c.post("/users", headers=A, json={"full_name": "کارشناس", "role": "کارشناس", "username": "k1", "password": "secret1"})
        K = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "k1", "password": "secret1"}).json()["token"]}
        n1, n2 = "1640336555", "9900000064"
        for n in (n1, n2):
            pid = c.post("/people", headers=A, json={"first_name": "امیرحسین", "last_name": "آزمونی", "national_id": n}).json()["id"]
            c.post("/cases", headers=A, json={"person_id": pid, "level": "03", "advisor_id": me})

        def warned():
            rows = c.get("/cases/whereis", headers=A, params={"q": "آزمونی"}).json()
            return [w for g in rows for w in g["warnings"] if w.startswith("هم‌نام")]

        def dq():
            return [{d["a"]["national_id"], d["b"]["national_id"]} for d in c.get("/data-quality", headers=A).json()["sections"]["duplicates"]]

        check("پیش از تأیید: هشدار هم‌نامی هست", len(warned()) == 2, warned())
        check("پیش از تأیید: در «اصلاح داده» هست", {n1, n2} in dq(), dq())
        r = c.post("/people/distinct", headers=K, json={"nids": [n1, n2]})
        check("کارشناس نمی‌تواند", r.status_code == 403, r.status_code)
        r = c.post("/people/distinct", headers=A, json={"nids": [n2, n1]})
        check("دسترسی کل تأیید می‌کند", r.status_code == 200, r.text)
        check("بعد از تأیید: هشدار نیست", warned() == [], warned())
        r = c.post("/people/distinct", headers=A, json={"nids": [n1, n2]})
        check("دوباره زدن بی‌خطر است", r.status_code == 200, r.text)
        check("در «اصلاح داده» هم نیست", {n1, n2} not in dq(), dq())
        r = c.post("/people/distinct", headers=A, json={"nids": [n1, "0000000000"]})
        check("کد ملی ناموجود رد می‌شود", r.status_code == 404, r.status_code)
        r = c.delete("/people/distinct", headers=A, params={"a": n1, "b": n2})
        check("برگشت", r.status_code == 200 and r.json()["removed"] == 1, r.text)
        check("بعد از برگشت: هشدار دوباره هست", len(warned()) == 2, warned())

    print("\nنتیجه:", "همه درست" if not FAILED else f"{len(FAILED)} خطا: {FAILED}")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

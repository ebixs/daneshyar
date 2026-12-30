"""
D-185: نقش «مهندس ناظر» — همه‌چیز را می‌بیند، هیچ تغییری نمی‌دهد.
همه‌ی مسیرهای تغییر (POST/PUT/PATCH/DELETE) سامانه با کاربر ناظر صدا زده می‌شوند و باید ۴۰۳ بگیرند.
داده‌ها ساختگی است.

    python -m tests.test_d185
"""
import os
import re
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_185_"))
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
PUBLIC_WRITES = {"/auth/setup", "/auth/login"}  # بدون ورود؛ ربطی به نقش ندارد
ALLOWED = {"/auth/change-password"}  # رمز خودش


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:600])
    if not cond:
        FAILED.append(name)


def main():
    with TestClient(app) as c:
        s = c.post("/auth/setup", json={"full_name": "مالک", "username": "admin", "password": "secret1"}).json()
        c.headers["Authorization"] = "Bearer " + s["token"]
        uid = s["user"]["id"]
        r = c.post("/users", json={"full_name": "ناظر", "username": "nazer", "role": "مهندس_ناظر", "password": "secret1"})
        check("دسترسی کل کاربر «مهندس ناظر» می‌سازد", r.status_code == 200, r.text)
        p = c.post("/people", json={"first_name": "محمد", "last_name": "آزمون", "national_id": "0012345679", "gender": "مرد"}).json()
        case = c.post("/cases", json={"person_id": p["id"], "level": "04", "advisor_id": uid, "status": "SANJESH"}).json()

        login = c.post("/auth/login", json={"username": "nazer", "password": "secret1"})
        check("ناظر وارد می‌شود", login.status_code == 200, login.text)
        N = {"Authorization": "Bearer " + login.json()["token"]}

        # ---- دیدن
        for path in ("/auth/me", "/cases", f"/cases/{case['id']}", f"/people/{p['id']}", "/users", "/sanjesh/periods",
                     "/dashboard/summary", "/withdrawals", "/audit", "/wosool/runs", "/feedback", "/graduates",
                     f"/cases/{case['id']}/delete-preview"):
            rr = c.get(path, headers=N)
            check(f"ناظر می‌بیند: GET {path}", rr.status_code == 200, f"{rr.status_code} {rr.text}")
        perms = c.get("/auth/me", headers=N).json().get("perms") or {}
        from app import auth as A
        check("D-186: perms ناظر = perms پیش‌فرض مدیر (نه دسترسی کل)",
              perms == {k: A.role_default("مدیر", k) for k in A.PERM_KEYS}, perms)
        for path in ("/users/permission-defs", "/admin/backup/auto", f"/users/{uid}/usage"):
            rr = c.get(path, headers=N)
            check(f"D-186: آنچه فقط دسترسی کل می‌بیند برای ناظر بسته: GET {path}", rr.status_code == 403, f"{rr.status_code} {rr.text}")

        # ---- هیچ تغییری: همه‌ی مسیرهای نوشتن
        leaks = []
        n = 0
        for path0, ops in app.openapi()["paths"].items():  # همه‌ی مسیرها (روترهای تودرتو هم)
            for m in ops:
                m = m.upper()
                if m in ("GET", "HEAD", "OPTIONS") or path0 in PUBLIC_WRITES or path0 in ALLOWED:
                    continue
                path = re.sub(r"\{[^}]+\}", "1", path0)
                rr = c.request(m, path, headers=N, json={})
                n += 1
                if rr.status_code != 403:
                    leaks.append(f"{m} {path0} → {rr.status_code}")
        check(f"همه‌ی {n} مسیر تغییر برای ناظر ۴۰۳", n > 100 and not leaks, leaks or n)

        before = c.get(f"/people/{p['id']}").json()
        rr = c.patch(f"/people/{p['id']}", headers=N, json={"first_name": "تغییر"})
        check("ویرایش شخص رد می‌شود با پیام فقط‌خواندنی", rr.status_code == 403 and "فقط خواندنی" in rr.text, rr.text)
        check("داده دست نخورد", c.get(f"/people/{p['id']}").json()["first_name"] == before["first_name"])
        rr = c.post("/auth/change-password", headers=N, json={"old_password": "secret1", "new_password": "secret2"})
        check("ناظر رمز خودش را عوض می‌کند", rr.status_code == 200, rr.text)
    print("\nنتیجه:", "همه درست" if not FAILED else f"{len(FAILED)} خطا")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())

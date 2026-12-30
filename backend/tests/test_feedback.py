"""
D-116: گزارش اشکال / پیشنهاد کاربران.

    python -m tests.test_feedback
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_fb_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:400])
    if not cond:
        FAILED.append(name)


PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")


def main():
    with TestClient(app) as c:
        A = {"Authorization": "Bearer " + c.post("/auth/setup", json={"full_name": "مدیر کل", "username": "owner", "password": "secret1"}).json()["token"]}
        for u in ("k1", "k2"):
            c.post("/users", headers=A, json={"full_name": u, "username": u, "role": "کارشناس", "password": "secret1"})
        K1 = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "k1", "password": "secret1"}).json()["token"]}
        K2 = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "k2", "password": "secret1"}).json()["token"]}
        r = c.post("/feedback", headers=K1, data={"kind": "اشکال", "text": "دکمه‌ی ذخیره کار نمی‌کند", "page": "/cases/3"},
                   files={"image": ("shot.png", PNG, "image/png")})
        check("کارشناس گزارش اشکال با تصویر می‌فرستد", r.status_code == 200, r.text)
        fid = r.json()["id"]
        check("گزارش کوتاه رد می‌شود", c.post("/feedback", headers=K1, data={"text": "x"}).status_code == 422)
        check("هر کارشناس فقط گزارش خودش را می‌بیند", len(c.get("/feedback", headers=K1).json()) == 1 and len(c.get("/feedback", headers=K2).json()) == 0)
        check("تصویر برای دیگری نیست", c.get(f"/feedback/{fid}/image", headers=K2).status_code == 403
              and c.get(f"/feedback/{fid}/image", headers=A).status_code == 200)
        check("مدیر همه را می‌بیند + تعداد باز", c.get("/feedback/open-count", headers=A).json()["open"] == 1 and c.get("/feedback", headers=A).json()[0]["user"] == "k1")
        check("کارشناس رسیدگی نمی‌کند", c.post(f"/feedback/{fid}/resolve", headers=K1, json={"reply": "x"}).status_code == 403)
        c.post(f"/feedback/{fid}/resolve", headers=A, json={"reply": "درست شد، به‌روزرسانی کنید"})
        mine = c.get("/feedback", headers=K1).json()[0]
        check("پاسخ مدیر برای فرستنده دیده می‌شود", mine["status"] == "DONE" and mine["reply"].startswith("درست شد"), mine)
    print()
    if FAILED:
        print("شکست:", FAILED)
        sys.exit(1)
    print("همه موفق ✔")


if __name__ == "__main__":
    main()

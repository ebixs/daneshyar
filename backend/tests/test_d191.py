"""
D-188/D-191: هشدار «پرونده‌ی در سنجش بدون ردیف در هیچ لیست سنجش».
ردیفی که از اکسل آمده case_id ندارد و فقط با person_id / کد ملی به شخص وصل است — نباید هشدار بگیرد.
داده‌ها ساختگی است.

    python -m tests.test_d191
"""
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mosa_191_"))
os.environ["DATABASE_URL"] = f"sqlite:///{TMP / 'test.db'}"
os.environ["FILES_ROOT"] = str(TMP / "Mossese")
os.environ["NEWS_POLL_MINUTES"] = "0"
os.environ["DOCS_PDF"] = "0"
os.environ["EXCEL_WRITEBACK"] = "0"
os.environ["AUTO_BACKUP"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app import models  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402

FAILED = []


def check(name, cond, extra=""):
    print(("✔" if cond else "✘"), name, "" if cond else str(extra)[:600])
    if not cond:
        FAILED.append(name)


def main():
    with TestClient(app) as c:
        s = c.post("/auth/setup", json={"full_name": "مالک", "username": "admin", "password": "secret1"}).json()
        c.headers["Authorization"] = "Bearer " + s["token"]
        uid = s["user"]["id"]
        ids = {}
        for key, nid in (("linked", "0012345679"), ("by_person", "0012345687"), ("by_nid", "0012345695"), ("none", "0012345709")):
            p = c.post("/people", json={"first_name": key, "last_name": "آزمون", "national_id": nid, "gender": "مرد"}).json()
            cs = c.post("/cases", json={"person_id": p["id"], "level": "04", "advisor_id": uid, "status": "SANJESH"}).json()
            ids[key] = (cs["id"], p["id"], nid)

        db = SessionLocal()
        per = models.SanjeshPeriod(title="سنجش آزمون", season="مهر")
        db.add(per)
        db.flush()
        cid, pid, nid = ids["linked"]
        db.add(models.SanjeshEntry(period_id=per.id, case_id=cid, person_id=pid, full_name="linked", national_id=nid, phone="09120000000", level="04", advisor_id=uid))
        cid, pid, nid = ids["by_person"]  # مثل ورود از اکسل: case_id خالی
        db.add(models.SanjeshEntry(period_id=per.id, person_id=pid, full_name="by_person", national_id=nid, phone="09120000000", level="04", advisor_id=uid))
        cid, pid, nid = ids["by_nid"]  # فقط کد ملی
        db.add(models.SanjeshEntry(period_id=per.id, full_name="by_nid", national_id=nid, phone="09120000000", level="04", advisor_id=uid))
        db.commit()
        db.close()

        orph = c.get("/sanjesh/orphans")
        check("GET /sanjesh/orphans", orph.status_code == 200, orph.text)
        got = {o["case_id"] for o in orph.json()}
        check("فقط پرونده‌ی واقعاً بی‌ردیف هشدار می‌گیرد", got == {ids["none"][0]}, got)

        for key in ("linked", "by_person", "by_nid"):
            summ = c.get(f"/cases/{ids[key][0]}/summary")
            sj = summ.json().get("sanjesh") if summ.status_code == 200 else None
            check(f"پروفایل «{key}» ردیف سنجش را پیدا می‌کند", bool(sj) and sj.get("period") == "سنجش آزمون", f"{summ.status_code} {summ.text[:300]}")
        summ = c.get(f"/cases/{ids['none'][0]}/summary").json()
        check("پروفایل پرونده‌ی بی‌ردیف ردیف سنجش ندارد", not summ.get("sanjesh"), summ.get("sanjesh"))

    print()
    print("همه موفق ✔" if not FAILED else f"✘ {len(FAILED)} شکست")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()

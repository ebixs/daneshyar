"""همه‌ی تست‌ها با یک دستور (از پوشه‌ی backend):  python run_tests.py"""
import importlib.util
import os
import subprocess
import sys

# ویندوز با زبان non-Unicode انگلیسی (cp1252) خروجی فارسی تست‌ها را نمی‌خواند؛ همه‌جا UTF-8
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
ENV = {**os.environ, "DOCS_PDF": "0", "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}

# TestClient در starlette تازه به httpx2 نیاز دارد که فقط برای تست لازم است (requirements-dev.txt)
if importlib.util.find_spec("httpx2") is None:
    print("نصب وابستگی‌های تست (requirements-dev.txt)...")
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r", "requirements-dev.txt"], check=False)

SUITES = [
    "app.engines.code_engine", "app.engines.installment_engine", "app.engines.news_engine", "app.engines.doc_engine",
    "tests.test_folder_engine", "tests.test_api_flow", "tests.test_auth", "tests.test_news",
    "tests.test_documents", "tests.test_reports", "tests.test_archive", "tests.test_purge", "tests.test_withdrawals", "tests.test_contract_rules", "tests.test_wosool", "tests.test_import_tracking", "tests.test_d114", "tests.test_feedback", "tests.test_import_d117", "tests.test_d117", "tests.test_d118", "tests.test_d119", "tests.test_d120", "tests.test_d122", "tests.test_d123", "tests.test_d126", "tests.test_d128", "tests.test_d130",
    "tests.test_institute_settings",
    "tests.test_d136",
    "tests.test_d137",
    "tests.test_d138",
    "tests.test_d139",
    "tests.test_d142",
    "tests.test_d143",
    "tests.test_d144",
    "tests.test_d146",
    "tests.test_d147",
    "tests.test_d148",
    "tests.test_d149",
    "tests.test_d150",
    "tests.test_d151",
    "tests.test_d152",
    "tests.test_d153",
    "tests.test_d154",
    "tests.test_d156",
    "tests.test_d157",
    "tests.test_d158",
    "tests.test_d161",
    "tests.test_d163",
    "tests.test_d166",
    "tests.test_d167",
    "tests.test_d168",
    "tests.test_d169",
    "tests.test_d170",
    "tests.test_d171",
    "tests.test_d173",
    "tests.test_d175",
    "tests.test_d185",
    "tests.test_d191",
    "tests.test_d192",
    "tests.test_d194",
    "tests.test_d195",
    "tests.test_d198",
    "tests.test_d200",
    "tests.test_d201",
    "tests.test_d202",
    "tests.test_d203",
    "tests.test_d204",
    "tests.test_d205",
    "tests.test_d206",
    "tests.test_d212",
    "tests.test_d213",
]
failed = []
for s in SUITES:
    r = subprocess.run([sys.executable, "-m", s], capture_output=True, text=True, encoding="utf-8", errors="replace", env=ENV)
    last = (r.stdout.strip().splitlines() or [""])[-1]
    print(("✔ " if r.returncode == 0 else "✘ ") + s + ("" if r.returncode == 0 else "\n" + (r.stdout + r.stderr)[-1500:]))
    if r.returncode:
        failed.append(s)
print("\nهمه موفق ✔" if not failed else f"\nشکست: {failed}")
sys.exit(1 if failed else 0)

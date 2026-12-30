"""
تنظیمات محیطی.

FILES_ROOT: ریشه‌ی بایگانی دیجیتال (همان Mossese/ در FILE_STRUCTURE.md).
در حالت توسعه پیش‌فرض ./Mossese کنار پروژه است؛ برای استفاده‌ی واقعی مسیر مطلق
را ست کن (مثلاً در ویندوز:  set FILES_ROOT=D:/Mossese).
"""
import os
from pathlib import Path

FILES_ROOT = Path(os.getenv("FILES_ROOT", "./Mossese")).resolve()

# قالب‌های Word خود موسسه با جای‌نگهدار {{...}} (اختیاری؛ app/engines/doc_engine.py)
TEMPLATES_DIR = Path(os.getenv("TEMPLATES_DIR", Path(__file__).resolve().parents[1] / "templates")).resolve()

# D-89: تصویر مهر و امضای موسسه (PNG شفاف) — داخل بایگانی، نه در گیت
SETTINGS_DIR = FILES_ROOT / "_تنظیمات"
STAMP_PATH = SETTINGS_DIR / "مهر_و_امضای_موسسه.png"

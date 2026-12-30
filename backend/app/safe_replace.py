"""D-190: os.replace با چند بار تلاش دوباره.

ویندوز فایلی را که همین الان نوشته شده، گاهی چند صدم ثانیه قفل نگه می‌دارد (آنتی‌ویروس، Windows Search، OneDrive)
و os.replace با «Access is denied» رد می‌شود. چند بار با فاصله‌ی کوتاه دوباره امتحان می‌کنیم؛ اگر فایل واقعاً
(مثلاً در Excel) باز باشد، بعد از تلاش‌ها همان PermissionError بالا می‌رود و رفتار قبلی (ماندن در صف) حفظ می‌شود.
"""
import os
import time

TRIES = 12
WAIT = 0.25  # ثانیه؛ رویهم حدود ۳ ثانیه


def replace(src, dst, tries: int = TRIES, wait: float = WAIT) -> None:
    for i in range(tries):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(wait)

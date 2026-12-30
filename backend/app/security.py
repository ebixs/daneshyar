"""
هش پسورد و توکن فراموشی/ریست (D-66).

ترجیح با کتابخانه‌ی bcrypt (در requirements.txt هست)؛ اگر نصب نبود، به
hashlib.pbkdf2_hmac (استاندارد پایتون، بدون نیاز به نصب چیزی) سقوط می‌کند تا
سامانه از کار نیفتد.

نکته (B1، بازبینی 1405/07/20): قبلاً از passlib استفاده می‌شد، ولی passlib 1.7.4
با bcrypt 4.1 به بالا سازگار نیست و ساخت هر کاربر خطای ۵۰۰ می‌داد. حالا bcrypt
مستقیم صدا زده می‌شود؛ هش‌های قدیمی ‎$2b$‎ و pbkdf2 هر دو هنوز قابل بررسی‌اند.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone

RESET_TOKEN_TTL_MINUTES = 30

try:
    import bcrypt as _bcrypt
except ModuleNotFoundError:  # bcrypt نصب نیست؛ فقط pbkdf2 استاندارد پایتون
    _bcrypt = None

_PBKDF2_ITERATIONS = 390_000
# bcrypt فقط ۷۲ بایت اول پسورد را می‌بیند؛ بلندتر را صریحاً رد می‌کنیم تا
# دو پسورد متفاوت با ۷۲ بایت اول یکسان، یکی حساب نشوند.
MAX_PASSWORD_BYTES = 72


class PasswordTooLong(ValueError):
    pass


def _pbkdf2_hash(raw: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", raw.encode("utf-8"), bytes.fromhex(salt), _PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt}${digest.hex()}"


def _pbkdf2_verify(raw: str, hashed: str) -> bool:
    try:
        scheme, iterations, salt, digest_hex = hashed.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        calc = hashlib.pbkdf2_hmac("sha256", raw.encode("utf-8"), bytes.fromhex(salt), int(iterations))
        return hmac.compare_digest(calc.hex(), digest_hex)
    except (ValueError, AttributeError):
        return False


def hash_password(raw: str) -> str:
    data = raw.encode("utf-8")
    if len(data) > MAX_PASSWORD_BYTES:
        raise PasswordTooLong(f"پسورد نباید بیشتر از {MAX_PASSWORD_BYTES} بایت باشد")
    if _bcrypt is not None:
        return _bcrypt.hashpw(data, _bcrypt.gensalt()).decode("ascii")
    return _pbkdf2_hash(raw)


def verify_password(raw: str, hashed: str) -> bool:
    if not hashed:
        return False
    if hashed.startswith("pbkdf2_sha256$"):
        return _pbkdf2_verify(raw, hashed)
    if _bcrypt is None:
        return False
    try:
        return _bcrypt.checkpw(raw.encode("utf-8"), hashed.encode("ascii"))
    except ValueError:
        return False


def generate_reset_token() -> tuple[str, datetime]:
    """توکن تصادفیِ امن + زمان انقضا (UTC)."""
    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=RESET_TOKEN_TTL_MINUTES)
    return token, expires_at


def as_utc(dt: datetime) -> datetime:
    """
    SQLite مقدار tzinfo را موقع ذخیره دور می‌ریزد؛ این‌جا همیشه UTC ذخیره شده
    (نه وقت تهران)، پس هر datetime بدون tzinfo اینجا «UTC» فرض می‌شود — برخلاف
    services.as_tehran که برای تاریخ‌های کسب‌وکاریِ شمسی (مثل اعلام نتایج سنجش) است.
    """
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)

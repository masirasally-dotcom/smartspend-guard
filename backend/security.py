import hashlib
import hmac
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt

ALGORITHM = "HS256"
PBKDF2_ITERATIONS = 600_000
MAX_PASSWORD_LENGTH = 128
JWT_ISSUER = "smartspend-guard"
JWT_AUDIENCE = "smartspend-client"
SECRET_FILE = Path(__file__).parent / ".secret_key"


def _get_secret_key() -> str:
    """Reads signing secret from env var, or generates a local dev key ignored by Git."""
    env_key = os.environ.get("SMARTSPEND_SECRET_KEY")
    if env_key:
        return env_key
    if SECRET_FILE.exists():
        existing = SECRET_FILE.read_text(encoding="utf-8").strip()
        if existing:
            return existing
    key = secrets.token_urlsafe(48)
    SECRET_FILE.write_text(key, encoding="utf-8")
    os.chmod(SECRET_FILE, 0o600)
    return key


def get_secret_key_bytes() -> bytes:
    """Expose signing secret as bytes for HMAC helpers (e.g., OtpGuard)."""
    return _get_secret_key().encode("utf-8")


def hash_password(password: str) -> str:
    if len(password) > MAX_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at most {MAX_PASSWORD_LENGTH} characters.")
    salt_hex = secrets.token_hex(16)
    digest_hex = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt_hex),
        PBKDF2_ITERATIONS,
    ).hex()
    return f"{salt_hex}${digest_hex}"


# Precomputed dummy hash to keep login response timing uniform for missing users.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(24))


def verify_password(password: str, stored_hash: str) -> bool:
    if len(password) > MAX_PASSWORD_LENGTH:
        return False
    try:
        salt_hex, expected_hex = stored_hash.split("$", 1)
        salt = bytes.fromhex(salt_hex)
    except ValueError:
        return False
    actual_hex = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PBKDF2_ITERATIONS,
    ).hex()
    return hmac.compare_digest(actual_hex, expected_hex)


def verify_dummy_password(password: str) -> None:
    """Run a PBKDF2 check against a dummy hash to prevent user-enumeration timing leaks."""
    verify_password(password, _DUMMY_HASH)


def create_access_token(user_id: int, username: str, expires_minutes: int = 60) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "username": username,
        "jti": uuid.uuid4().hex,
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
        "iat": now,
        "exp": now + timedelta(minutes=expires_minutes),
    }
    return jwt.encode(payload, _get_secret_key(), algorithm=ALGORITHM)


def verify_access_token(token: str) -> dict:
    return jwt.decode(
        token,
        _get_secret_key(),
        algorithms=[ALGORITHM],
        issuer=JWT_ISSUER,
        audience=JWT_AUDIENCE,
        options={"require": ["sub", "jti", "exp", "iat", "iss", "aud"]},
    )

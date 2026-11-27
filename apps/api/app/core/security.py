import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash

from app.core.config import get_settings

# Argon2id password hasher (ADR-005)
_password_hasher = PasswordHash.recommended()


def hash_password(plain_password: str) -> str:
    """Hash a plain-text password using Argon2id."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plain-text password against a stored Argon2id hash."""
    return _password_hasher.verify(plain_password, password_hash)


def generate_refresh_token() -> str:
    """Generate a high-entropy opaque refresh token (>= 256 bits)."""
    return secrets.token_urlsafe(32)


def hash_token(raw_token: str) -> str:
    """One-way SHA-256 hash for storing refresh/reset tokens safely in Postgres."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_access_token(user_id: uuid.UUID, role: str) -> str:
    """Create a short-lived signed JWT access token (ADR-005)."""
    settings = get_settings()
    now = datetime.now(UTC)
    expires = now + timedelta(minutes=settings.access_token_ttl_min)
    payload = {
        "sub": str(user_id),
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(expires.timestamp()),
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, object]:
    """Decode and validate a JWT access token; raises jwt.PyJWTError on failure."""
    settings = get_settings()
    return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])


def sign_cookie_value(value: str) -> str:
    """Sign an identifier (e.g. guest cart_id) with HMAC-SHA256 so clients cannot forge it."""
    settings = get_settings()
    sig = hmac.new(
        settings.jwt_secret.encode("utf-8"),
        value.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:32]
    return f"{value}.{sig}"


def verify_signed_cookie_value(signed: str | None) -> str | None:
    """Verify an HMAC-signed cookie value and return the original payload, or None."""
    if not signed or "." not in signed:
        return None
    value, provided_sig = signed.rsplit(".", 1)
    expected = sign_cookie_value(value)
    _, expected_sig = expected.rsplit(".", 1)
    if hmac.compare_digest(provided_sig, expected_sig):
        return value
    return None

"""Path validation for workspace files (security boundary, unit-tested)."""
from fastapi import HTTPException

RESERVED_FILENAMES = {"conftest.py", "sitecustomize.py", "usercustomize.py"}
MAX_PATH_LENGTH = 300
MAX_CONTENT_BYTES = 256 * 1024


def validate_path(path: str) -> str:
    """Return the normalised relative path or raise HTTP 400."""
    if path is None or not str(path).strip():
        raise HTTPException(status_code=400, detail="Path must not be empty")
    path = str(path).strip()
    if len(path) > MAX_PATH_LENGTH:
        raise HTTPException(status_code=400, detail="Path too long (max 300 chars)")
    if "\\" in path:
        raise HTTPException(status_code=400, detail="Backslashes are not allowed in paths")
    if path.startswith("/") or path.startswith("~"):
        raise HTTPException(status_code=400, detail="Absolute paths are not allowed")
    if any(ord(c) < 32 or ord(c) == 127 for c in path):
        raise HTTPException(status_code=400, detail="Control characters are not allowed in paths")
    parts = path.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise HTTPException(status_code=400, detail="Path traversal is not allowed")
    if parts[-1] in RESERVED_FILENAMES:
        raise HTTPException(
            status_code=400,
            detail=f"'{parts[-1]}' is reserved to protect the trusted test harness",
        )
    return path


def validate_content_size(content: str) -> None:
    if len((content or "").encode("utf-8")) > MAX_CONTENT_BYTES:
        raise HTTPException(status_code=413, detail="File content exceeds 256KB limit")


# --- Authentication cryptography -------------------------------------------
import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone

import jwt as _jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from .config import access_token_minutes, jwt_secret

import os as _os
# Argon2id; parameters env-tunable (tests use low cost, production defaults
# are the library's OWASP-aligned values).
_ph = PasswordHasher(
    time_cost=int(_os.environ.get("ARGON2_TIME_COST", "3")),
    memory_cost=int(_os.environ.get("ARGON2_MEMORY_COST", "65536")),
    parallelism=int(_os.environ.get("ARGON2_PARALLELISM", "4")))
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def valid_email(email: str) -> bool:
    return bool(_EMAIL_RE.match(normalize_email(email)))


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        return _ph.verify(password_hash, password)
    except (VerifyMismatchError, Exception):
        return False


def validate_password_strength(password: str) -> None:
    if len(password or "") < 10:
        raise HTTPException(status_code=422,
                            detail="Password must be at least 10 characters")
    if not any(c.isdigit() for c in password) or not any(c.isalpha() for c in password):
        raise HTTPException(status_code=422,
                            detail="Password must contain letters and digits")


def new_opaque_token() -> str:
    return secrets.token_urlsafe(48)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_access_token(user_id: str, session_id: str | None = None) -> str:
    now = datetime.now(timezone.utc)
    claims = {
        "sub": user_id, "type": "access", "sid": session_id,
        "iat": now, "exp": now + timedelta(minutes=access_token_minutes()),
        "jti": secrets.token_hex(16),
    }
    return _jwt.encode(claims, jwt_secret(), algorithm="HS256")


def decode_access_token(token: str) -> dict:
    """Raise HTTP 401 on any invalid/expired token."""
    try:
        claims = _jwt.decode(token, jwt_secret(), algorithms=["HS256"])
    except _jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Access token expired")
    except _jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid access token")
    if claims.get("type") != "access":
        raise HTTPException(status_code=401, detail="Invalid token type")
    return claims

from datetime import datetime, timedelta, timezone
import threading
import time
from typing import Any
from uuid import uuid4

import jwt
from pwdlib import PasswordHash

from app.config import settings


password_hasher = PasswordHash.recommended()
_REVOKED_LOCK = threading.Lock()
_REVOKED_TOKENS: dict[str, float] = {}


def _prune_revoked_locked(now: float) -> None:
    expired = [jti for jti, exp in _REVOKED_TOKENS.items() if exp <= now]
    for jti in expired:
        _REVOKED_TOKENS.pop(jti, None)


def revoke_token(jti: str, exp: float | int | datetime | None) -> None:
    if not jti:
        return
    if isinstance(exp, datetime):
        exp_ts = exp.timestamp()
    elif isinstance(exp, (int, float)):
        exp_ts = float(exp)
    else:
        exp_ts = time.time() + settings.refresh_token_expire_minutes * 60
    now = time.time()
    with _REVOKED_LOCK:
        _prune_revoked_locked(now)
        if exp_ts > now:
            _REVOKED_TOKENS[jti] = exp_ts


def is_token_revoked(jti: str | None) -> bool:
    if not jti:
        return False
    now = time.time()
    with _REVOKED_LOCK:
        _prune_revoked_locked(now)
        exp_ts = _REVOKED_TOKENS.get(jti)
        return exp_ts is not None and exp_ts > now


def clear_revoked_tokens() -> None:
    with _REVOKED_LOCK:
        _REVOKED_TOKENS.clear()


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return password_hasher.verify(password, password_hash)


def create_access_token(subject: str, role: str) -> str:
    issued_at = datetime.now(timezone.utc)
    expires = issued_at + timedelta(
        minutes=settings.access_token_expire_minutes
    )
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "type": "access",
        "jti": str(uuid4()),
        "iat": issued_at,
        "exp": expires,
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def create_refresh_token(subject: str, role: str) -> str:
    issued_at = datetime.now(timezone.utc)
    expires = issued_at + timedelta(
        minutes=settings.refresh_token_expire_minutes
    )
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "type": "refresh",
        "jti": str(uuid4()),
        "iat": issued_at,
        "exp": expires,
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    payload = jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
        options={"require": ["sub", "role", "iat", "exp"]},
    )
    if payload.get("type") == "refresh":
        raise jwt.InvalidTokenError("Refresh token cannot be used as an access token.")
    if is_token_revoked(payload.get("jti")):
        raise jwt.InvalidTokenError("Token has been revoked.")
    return payload


def decode_refresh_token(token: str) -> dict[str, Any]:
    payload = jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
        options={"require": ["sub", "role", "iat", "exp", "jti", "type"]},
    )
    if payload.get("type") != "refresh":
        raise jwt.InvalidTokenError("Invalid refresh token type.")
    if is_token_revoked(payload.get("jti")):
        raise jwt.InvalidTokenError("Refresh token has been revoked.")
    return payload

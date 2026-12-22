"""Signed session cookies and password checks for optional single-user login."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time

SESSION_COOKIE = "lifeorg_session"
_SESSION_PREFIX = "v1"


def tokens_match(provided: str, expected: str) -> bool:
    """Compare secrets without leaking length via digest equality."""
    left = hashlib.sha256(provided.encode("utf-8")).digest()
    right = hashlib.sha256(expected.encode("utf-8")).digest()
    return secrets.compare_digest(left, right)


def issue_session_token(secret: str, *, ttl_seconds: int, now: int | None = None) -> str:
    expires_at = int(now if now is not None else time.time()) + ttl_seconds
    payload = f"{_SESSION_PREFIX}.{expires_at}"
    signature = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{signature}"


def session_token_valid(token: str, secret: str, *, now: int | None = None) -> bool:
    try:
        prefix, expires_raw, signature = token.split(".", 2)
        expires_at = int(expires_raw)
    except ValueError:
        return False
    if prefix != _SESSION_PREFIX:
        return False
    payload = f"{prefix}.{expires_raw}"
    expected = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    if not secrets.compare_digest(signature, expected):
        return False
    current = int(now if now is not None else time.time())
    return current < expires_at

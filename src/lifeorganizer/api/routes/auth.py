"""Login, logout, and session status for the web UI."""

from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field

from lifeorganizer.api.auth import SESSION_COOKIE, issue_session_token, tokens_match
from lifeorganizer.api.deps import _bearer_scheme, get_app_settings, request_is_authenticated
from lifeorganizer.config import Settings

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

_LOGIN_WINDOW_SEC = 300
_LOGIN_MAX_FAILURES = 8
_failed_logins: dict[str, deque[float]] = defaultdict(deque)


class LoginRequest(BaseModel):
    password: str = Field(min_length=1, max_length=512)


class SessionStatus(BaseModel):
    auth_required: bool
    authenticated: bool


def _client_key(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",", 1)[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _too_many_failures(key: str) -> bool:
    now = time.time()
    bucket = _failed_logins[key]
    while bucket and now - bucket[0] > _LOGIN_WINDOW_SEC:
        bucket.popleft()
    return len(bucket) >= _LOGIN_MAX_FAILURES


def _record_failure(key: str) -> None:
    _failed_logins[key].append(time.time())


def _cookie_secure(request: Request) -> bool:
    forwarded = request.headers.get("x-forwarded-proto", "")
    if forwarded.split(",", 1)[0].strip().lower() == "https":
        return True
    return request.url.scheme == "https"


def _set_session_cookie(response: Response, request: Request, settings: Settings) -> None:
    ttl = settings.session_days * 24 * 60 * 60
    token = issue_session_token(settings.api_token or "", ttl_seconds=ttl)
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=ttl,
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(request),
        path="/",
    )


@router.get(
    "/session",
    response_model=SessionStatus,
    summary="Get authentication session status",
)
def get_session(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    settings: Settings = Depends(get_app_settings),
) -> SessionStatus:
    """Check whether authentication is required and whether the current request is authenticated."""
    authenticated = request_is_authenticated(request, credentials, settings)
    return SessionStatus(auth_required=settings.auth_required, authenticated=authenticated)


@router.post(
    "/login",
    response_model=SessionStatus,
    summary="Log in with API token",
)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_app_settings),
) -> SessionStatus:
    """Validate `LIFEORG_API_TOKEN` and issue an HTTP-only `lifeorg_session` cookie."""
    if not settings.auth_required:
        return SessionStatus(auth_required=False, authenticated=True)

    key = _client_key(request)
    if _too_many_failures(key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Try again later.",
        )

    if not tokens_match(body.password, settings.api_token or ""):
        _record_failure(key)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid password",
        )

    _failed_logins.pop(key, None)
    _set_session_cookie(response, request, settings)
    return SessionStatus(auth_required=True, authenticated=True)


@router.post(
    "/logout",
    response_model=SessionStatus,
    summary="Clear session cookie",
)
def logout(
    response: Response,
    settings: Settings = Depends(get_app_settings),
) -> SessionStatus:
    """Delete the browser `lifeorg_session` cookie."""
    response.delete_cookie(SESSION_COOKIE, path="/")
    return SessionStatus(
        auth_required=settings.auth_required,
        authenticated=not settings.auth_required,
    )

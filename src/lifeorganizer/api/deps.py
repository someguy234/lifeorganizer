"""FastAPI dependencies (DB session, settings, optional bearer/session authentication)."""

from __future__ import annotations

from collections.abc import Generator

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from lifeorganizer.api.auth import SESSION_COOKIE, session_token_valid, tokens_match
from lifeorganizer.config import Settings

_bearer_scheme = HTTPBearer(
    auto_error=False,
    scheme_name="BearerAuth",
    description=(
        "Bearer token matching `LIFEORG_API_TOKEN`. Required only when `LIFEORG_API_TOKEN` "
        "is configured on the server; browser sessions may also authenticate via the "
        "`lifeorg_session` cookie set by `POST /api/v1/auth/login`."
    ),
)


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> Generator[Session, None, None]:
    session = request.app.state.session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def request_is_authenticated(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None,
    settings: Settings,
) -> bool:
    if not settings.auth_required:
        return True
    expected = settings.api_token or ""
    if credentials is not None and tokens_match(credentials.credentials, expected):
        return True
    cookie = request.cookies.get(SESSION_COOKIE)
    if cookie and session_token_valid(cookie, expected):
        return True
    return False


def require_api_auth(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    settings: Settings = Depends(get_app_settings),
) -> None:
    if request_is_authenticated(request, credentials, settings):
        return
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing credentials",
    )

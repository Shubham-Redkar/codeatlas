import logging
from typing import Annotated
from uuid import UUID

import httpx
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.security import decode_access_token
from ..database.models import User
from ..database.session import get_db

logger = logging.getLogger(__name__)

# Sensible connection pool and timeout defaults
DEFAULT_TIMEOUT = httpx.Timeout(
    connect=10.0,
    read=30.0,
    write=10.0,
    pool=10.0,
)

DEFAULT_LIMITS = httpx.Limits(
    max_connections=100,
    max_keepalive_connections=20,
    keepalive_expiry=30.0,
)

_HTTP_CLIENT: httpx.AsyncClient | None = None


def create_http_client() -> httpx.AsyncClient:
    """
    Create a configured httpx.AsyncClient instance with connection pooling.
    """
    return httpx.AsyncClient(
        timeout=DEFAULT_TIMEOUT,
        limits=DEFAULT_LIMITS,
        follow_redirects=True,
    )


def set_http_client(client: httpx.AsyncClient | None) -> None:
    """Set the application-scoped shared HTTP client."""
    global _HTTP_CLIENT
    _HTTP_CLIENT = client


def get_http_client() -> httpx.AsyncClient:
    """
    Retrieve the application-scoped shared HTTP client.
    If not initialized or closed, lazily creates an instance.
    """
    global _HTTP_CLIENT
    if _HTTP_CLIENT is None or _HTTP_CLIENT.is_closed:
        _HTTP_CLIENT = create_http_client()
    return _HTTP_CLIENT


async def close_http_client() -> None:
    """Safely close the application-scoped shared HTTP client."""
    global _HTTP_CLIENT
    if _HTTP_CLIENT is not None:
        if not _HTTP_CLIENT.is_closed:
            try:
                await _HTTP_CLIENT.aclose()
            except Exception as exc:
                logger.warning("Error closing shared HTTP client: %s", exc)
        _HTTP_CLIENT = None


SessionDep = Annotated[
    AsyncSession,
    Depends(get_db),
]

HttpClientDep = Annotated[
    httpx.AsyncClient,
    Depends(get_http_client),
]

_auth_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_auth_scheme)],
) -> User:
    """Validate bearer access token and return the active authenticated user."""
    from ..database.repositories.user import get_user_by_id

    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_access_token(credentials.credentials)
    user_id_str = payload.get("sub")
    if not user_id_str:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        user_id = UUID(str(user_id_str))
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user = await get_user_by_id(session, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive.",
        )

    return user


async def get_optional_current_user(
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_auth_scheme)],
) -> User | None:
    """Optionally validate bearer token. Returns User if valid, None otherwise."""
    from ..database.repositories.user import get_user_by_id

    if credentials is None or not credentials.credentials:
        return None

    try:
        payload = decode_access_token(credentials.credentials)
        user_id_str = payload.get("sub")
        if not user_id_str:
            return None
        user_id = UUID(str(user_id_str))
        user = await get_user_by_id(session, user_id)
        if user is None or not user.is_active:
            return None
        return user
    except Exception:
        return None


CurrentUserDep = Annotated[User, Depends(get_current_user)]
OptionalUserDep = Annotated[User | None, Depends(get_optional_current_user)]

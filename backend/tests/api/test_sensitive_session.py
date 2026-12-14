from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch
from uuid import uuid4

import httpx
import jwt
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_sensitive_session
from app.core.config import Settings, get_settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_secure_random_token,
    hash_password,
    hash_token,
)
from app.database.models import RefreshTokenSession, User
from app.database.repositories import create_refresh_token
from app.schemas.auth import UserLoginRequest, UserRegisterRequest
from app.services.auth import (
    authenticate_user,
    handle_github_oauth_callback,
    handle_google_oauth_callback,
    refresh_user_session,
    register_user,
)


@pytest.mark.asyncio
async def test_password_register_login_and_refresh_bind_session_family(
    db_session: AsyncSession,
) -> None:
    settings = get_settings()
    email = f"sid-pwd-{uuid4()}@codeatlas.dev"

    user, reg_access, reg_refresh, _ = await register_user(
        session=db_session,
        request=UserRegisterRequest(
            email=email,
            password="SecurePass123",
            display_name="SID User",
        ),
    )
    reg_payload = decode_access_token(reg_access, settings=settings)
    assert "sid" in reg_payload

    stored_reg = (
        await db_session.execute(
            select(RefreshTokenSession).where(
                RefreshTokenSession.token_hash == hash_token(reg_refresh)
            )
        )
    ).scalar_one()
    assert str(stored_reg.token_family) == reg_payload["sid"]
    assert stored_reg.auth_method == "password"

    _, login_access, login_refresh, _ = await authenticate_user(
        session=db_session,
        request=UserLoginRequest(email=email, password="SecurePass123"),
    )
    login_payload = decode_access_token(login_access, settings=settings)
    assert login_payload["sid"] != reg_payload["sid"]

    _, rot_access, _, _ = await refresh_user_session(
        session=db_session,
        raw_refresh_token=login_refresh,
    )
    rot_payload = decode_access_token(rot_access, settings=settings)
    assert rot_payload["sid"] == login_payload["sid"]
    assert rot_payload["sub"] == str(user.id)


@pytest.mark.asyncio
async def test_oauth_logins_issue_session_bound_tokens(db_session: AsyncSession) -> None:
    settings = Settings.model_validate(
        {
            "app_name": "CodeAtlas Test",
            "environment": "testing",
            "log_level": "INFO",
            "database_url": "postgresql+asyncpg://codeatlas:codeatlas@localhost:5432/codeatlas_test",
            "ollama_base_url": "http://localhost:11434",
            "ollama_embedding_model": "test-embed",
            "ollama_llm_model": "test-llm",
            "jwt_secret_key": "test-jwt-secret-key-at-least-32-chars-long",
            "google_client_id": "test-google-client-id.apps.googleusercontent.com",
            "google_client_secret": "test-google-client-secret",
            "frontend_origin": "http://localhost:3000",
        }
    )

    with patch(
        "app.services.auth.validate_google_id_token",
        return_value={
            "sub": f"google-sub-{uuid4()}",
            "email": f"g-{uuid4()}@gmail.com",
            "email_verified": True,
            "name": "Google SID",
        },
    ):
        _, g_access, g_refresh, _ = await handle_google_oauth_callback(
            session=db_session,
            id_token="fake-id-token",
            expected_nonce="nonce",
            settings=settings,
        )
    g_payload = decode_access_token(g_access, settings=settings)
    g_stored = (
        await db_session.execute(
            select(RefreshTokenSession).where(
                RefreshTokenSession.token_hash == hash_token(g_refresh)
            )
        )
    ).scalar_one()
    assert g_payload["sid"] == str(g_stored.token_family)
    assert g_stored.auth_method == "google"

    mock_http = MagicMock(spec=httpx.AsyncClient)
    user_res = MagicMock(status_code=200)
    user_res.json.return_value = {"id": 99887766, "login": "ghsid", "name": "GitHub SID"}
    emails_res = MagicMock(status_code=200)
    emails_res.json.return_value = [
        {"email": f"gh-{uuid4()}@example.com", "primary": True, "verified": True}
    ]

    async def _mock_get(url, headers=None):
        return user_res if url.endswith("/user") else emails_res

    mock_http.get = _mock_get

    _, gh_access, gh_refresh, _ = await handle_github_oauth_callback(
        session=db_session,
        github_access_token="gh-token",
        settings=settings,
        http_client=mock_http,
    )
    gh_payload = decode_access_token(gh_access, settings=settings)
    gh_stored = (
        await db_session.execute(
            select(RefreshTokenSession).where(
                RefreshTokenSession.token_hash == hash_token(gh_refresh)
            )
        )
    ).scalar_one()
    assert gh_payload["sid"] == str(gh_stored.token_family)
    assert gh_stored.auth_method == "github"


@pytest.mark.asyncio
async def test_get_sensitive_session_enforcement(db_session: AsyncSession) -> None:
    settings = get_settings()
    user = User(
        email=f"sens-{uuid4()}@codeatlas.dev",
        hashed_password=hash_password("SecurePass123"),
        display_name="Sensitive User",
        is_active=True,
        is_verified=True,
    )
    other = User(
        email=f"sens-other-{uuid4()}@codeatlas.dev",
        hashed_password=hash_password("SecurePass123"),
        display_name="Other",
        is_active=True,
        is_verified=True,
    )
    db_session.add_all([user, other])
    await db_session.flush()

    family_a = uuid4()
    family_b = uuid4()
    raw_a = generate_secure_random_token()
    raw_b = generate_secure_random_token()
    raw_other = generate_secure_random_token()
    future = datetime.now(UTC) + timedelta(days=7)

    sess_a = await create_refresh_token(
        db_session, user.id, hash_token(raw_a), future, token_family=family_a
    )
    await create_refresh_token(
        db_session, user.id, hash_token(raw_b), future, token_family=family_b
    )
    await create_refresh_token(
        db_session, other.id, hash_token(raw_other), future, token_family=uuid4()
    )
    await db_session.flush()

    bound_token = create_access_token(
        user.id,
        user.email,
        settings=settings,
        session_family=family_a,
        security_version=user.security_version,
    )
    legacy_token = create_access_token(user.id, user.email, settings=settings, session_family=None)

    # 1. Valid bound token + matching refresh cookie succeeds
    ctx = await get_sensitive_session(
        session=db_session,
        credentials=HTTPAuthorizationCredentials(scheme="Bearer", credentials=bound_token),
        refresh_cookie=raw_a,
    )
    assert ctx.user.id == user.id
    assert ctx.session_family == family_a

    # 2. Legacy token without sid rejected
    with pytest.raises(HTTPException) as exc:
        await get_sensitive_session(
            session=db_session,
            credentials=HTTPAuthorizationCredentials(scheme="Bearer", credentials=legacy_token),
            refresh_cookie=raw_a,
        )
    assert exc.value.status_code == 401

    # 3. Missing refresh cookie rejected
    with pytest.raises(HTTPException) as exc:
        await get_sensitive_session(
            session=db_session,
            credentials=HTTPAuthorizationCredentials(scheme="Bearer", credentials=bound_token),
            refresh_cookie=None,
        )
    assert exc.value.status_code == 401

    # 4. Same user, different session family rejected
    with pytest.raises(HTTPException) as exc:
        await get_sensitive_session(
            session=db_session,
            credentials=HTTPAuthorizationCredentials(scheme="Bearer", credentials=bound_token),
            refresh_cookie=raw_b,
        )
    assert exc.value.status_code == 401

    # 5. Different user's refresh cookie rejected
    with pytest.raises(HTTPException) as exc:
        await get_sensitive_session(
            session=db_session,
            credentials=HTTPAuthorizationCredentials(scheme="Bearer", credentials=bound_token),
            refresh_cookie=raw_other,
        )
    assert exc.value.status_code == 401

    # 6. Revoked refresh session rejected
    sess_a.is_revoked = True
    await db_session.flush()
    with pytest.raises(HTTPException) as exc:
        await get_sensitive_session(
            session=db_session,
            credentials=HTTPAuthorizationCredentials(scheme="Bearer", credentials=bound_token),
            refresh_cookie=raw_a,
        )
    assert exc.value.status_code == 401

    # 7. Expired refresh session rejected
    sess_a.is_revoked = False
    sess_a.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    await db_session.flush()
    with pytest.raises(HTTPException) as exc:
        await get_sensitive_session(
            session=db_session,
            credentials=HTTPAuthorizationCredentials(scheme="Bearer", credentials=bound_token),
            refresh_cookie=raw_a,
        )
    assert exc.value.status_code == 401

    # 8. Inactive user rejected
    sess_a.expires_at = future
    user.is_active = False
    await db_session.flush()
    with pytest.raises(HTTPException) as exc:
        await get_sensitive_session(
            session=db_session,
            credentials=HTTPAuthorizationCredentials(scheme="Bearer", credentials=bound_token),
            refresh_cookie=raw_a,
        )
    assert exc.value.status_code == 403
    assert jwt.decode(bound_token, options={"verify_signature": False})["sid"] == str(family_a)

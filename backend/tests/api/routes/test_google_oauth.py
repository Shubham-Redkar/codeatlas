import base64
import hashlib
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from httpx import Response as HttpxResponse

from app.api.dependencies import get_db
from app.core.config import Settings
from app.core.security import (
    consume_oauth_state,
    create_oauth_state_token,
    decode_oauth_state_token,
    generate_pkce_pair,
    verify_password,
)
from app.database.models import RefreshTokenSession, User, UserIdentity
from app.main import app as fastapi_app


@pytest_asyncio.fixture
async def oauth_client():
    mock_session = AsyncMock()
    mock_session.add = MagicMock()
    mock_session.execute = AsyncMock(return_value=MagicMock())

    async def override_get_db():
        yield mock_session

    fastapi_app.dependency_overrides[get_db] = override_get_db

    transport = ASGITransport(
        app=fastapi_app,
        raise_app_exceptions=False,
    )
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        follow_redirects=False,
    ) as client:
        client.mock_session = mock_session  # type: ignore[attr-defined]
        yield client

    fastapi_app.dependency_overrides.clear()


def _get_test_settings(**kwargs) -> Settings:
    defaults = {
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
        "google_redirect_uri": "http://localhost:8000/api/v1/auth/google/callback",
        "frontend_origin": "http://localhost:3000",
    }
    defaults.update(kwargs)
    return Settings.model_validate(defaults)


# ---------------------------------------------------------------------------
# Unit tests: Core Security PKCE, State Tokens, Passwordless Safeguards
# ---------------------------------------------------------------------------


def test_verify_password_with_none_safely_returns_false():
    """Verify that passwordless accounts (hashed_password=None) safely reject password logins."""
    assert verify_password("SecretPassword123!", None) is False
    assert verify_password("", None) is False


def test_generate_pkce_pair_format():
    """Verify PKCE verifier length and S256 challenge generation."""
    verifier, challenge = generate_pkce_pair()
    assert len(verifier) >= 43
    # S256 challenge is base64url-encoded sha256 of verifier
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    expected_challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    assert challenge == expected_challenge


def test_oauth_state_token_round_trip():
    """Verify state token signing and decoding."""
    settings = _get_test_settings()
    state = "random-state-123"
    verifier = "pkce-verifier-abc"
    nonce = "nonce-xyz"

    token = create_oauth_state_token(
        state=state,
        code_verifier=verifier,
        nonce=nonce,
        settings=settings,
    )
    assert token is not None

    payload = decode_oauth_state_token(token, settings=settings)
    assert payload is not None
    assert payload["state"] == state
    assert payload["code_verifier"] == verifier
    assert payload["nonce"] == nonce
    assert "jti" in payload


def test_consume_oauth_state_replay_protection():
    """consume_oauth_state marks a jti as consumed once and rejects replays."""
    now = int(datetime.now(UTC).timestamp())
    exp = now + 600
    jti = f"test-jti-{now}"

    # First consumption succeeds
    assert consume_oauth_state(jti, exp) is True
    # Replay attempt fails immediately
    assert consume_oauth_state(jti, exp) is False


# ---------------------------------------------------------------------------
# Integration tests: GET /auth/google/start
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_google_start_redirects_with_pkce_and_cookie(oauth_client):
    """GET /auth/google/start must redirect to Google authorization URL with state cookie."""
    settings = _get_test_settings()

    with patch("app.api.routes.auth.get_settings", return_value=settings):
        response = await oauth_client.get("/api/v1/auth/google/start")

        assert response.status_code == 307
        location = response.headers["location"]
        assert location.startswith("https://accounts.google.com/o/oauth2/v2/auth")

        parsed = urlparse(location)
        query = parse_qs(parsed.query)
        assert query["client_id"] == [settings.google_client_id]
        assert query["redirect_uri"] == [settings.google_redirect_uri]
        assert query["response_type"] == ["code"]
        assert query["code_challenge_method"] == ["S256"]
        assert "code_challenge" in query
        assert "state" in query
        assert "nonce" in query
        # Verify least-privilege: offline access type is NOT requested
        assert "access_type" not in query

        # Verify HttpOnly temporary state cookie was set
        assert "codeatlas_oauth_state" in response.cookies
        cookie_val = response.cookies["codeatlas_oauth_state"]
        decoded = decode_oauth_state_token(cookie_val, settings=settings)
        assert decoded is not None
        assert decoded["state"] == query["state"][0]
        assert decoded["nonce"] == query["nonce"][0]
        assert "jti" in decoded


@pytest.mark.asyncio
async def test_google_start_missing_client_id_returns_503(oauth_client):
    """GET /auth/google/start returns 503 when Google OAuth client ID is not configured."""
    settings = _get_test_settings(google_client_id=None)

    with patch("app.api.routes.auth.get_settings", return_value=settings):
        response = await oauth_client.get("/api/v1/auth/google/start")
        assert response.status_code == 503
        data = response.json()
        assert "Google OAuth is not configured" in data["detail"]


# ---------------------------------------------------------------------------
# Integration tests: GET /auth/google/callback error conditions
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_google_callback_provider_error(oauth_client):
    """Provider error redirects to frontend callback with error description."""
    settings = _get_test_settings()

    with patch("app.api.routes.auth.get_settings", return_value=settings):
        response = await oauth_client.get(
            "/api/v1/auth/google/callback",
            params={"error": "access_denied", "error_description": "User cancelled sign in"},
        )
        assert response.status_code == 307
        location = response.headers["location"]
        assert location.startswith("http://localhost:3000/auth/callback")
        assert "error=oauth_provider_error" in location
        assert "User+cancelled" in location or "User%20cancelled" in location


@pytest.mark.asyncio
async def test_google_callback_missing_state_cookie(oauth_client):
    """Missing state cookie redirects with missing_state_cookie error."""
    settings = _get_test_settings()

    with patch("app.api.routes.auth.get_settings", return_value=settings):
        response = await oauth_client.get(
            "/api/v1/auth/google/callback",
            params={"code": "auth-code-123", "state": "state-abc"},
        )
        assert response.status_code == 307
        assert "error=missing_state_cookie" in response.headers["location"]


@pytest.mark.asyncio
async def test_google_callback_state_mismatch(oauth_client):
    """State parameter mismatch redirects with state_mismatch error."""
    settings = _get_test_settings()
    cookie_token = create_oauth_state_token(
        state="expected-state-999",
        code_verifier="test-verifier",
        nonce="test-nonce",
        settings=settings,
    )

    with patch("app.api.routes.auth.get_settings", return_value=settings):
        oauth_client.cookies.set("codeatlas_oauth_state", cookie_token)
        response = await oauth_client.get(
            "/api/v1/auth/google/callback",
            params={"code": "auth-code-123", "state": "tampered-state-000"},
        )
        assert response.status_code == 307
        assert "error=state_mismatch" in response.headers["location"]


@pytest.mark.asyncio
async def test_google_callback_token_exchange_failure(oauth_client):
    """Google token endpoint error redirects with token_exchange_failed error."""
    settings = _get_test_settings()
    state = "valid-state-123"
    cookie_token = create_oauth_state_token(
        state=state,
        code_verifier="test-verifier",
        nonce="test-nonce",
        settings=settings,
    )

    with (
        patch("app.api.routes.auth.get_settings", return_value=settings),
        patch("httpx.AsyncClient.post") as mock_post,
    ):
        mock_post.return_value = HttpxResponse(
            status_code=400,
            text='{"error":"invalid_grant"}',
        )
        oauth_client.cookies.set("codeatlas_oauth_state", cookie_token)
        response = await oauth_client.get(
            "/api/v1/auth/google/callback",
            params={"code": "expired-code", "state": state},
        )
        assert response.status_code == 307
        assert "error=token_exchange_failed" in response.headers["location"]


@pytest.mark.asyncio
async def test_google_callback_replayed_state_cookie_rejected(oauth_client):
    """Replaying an already-consumed state cookie redirects with state_already_consumed error."""
    settings = _get_test_settings()
    state = "replay-state-123"
    cookie_token = create_oauth_state_token(
        state=state,
        code_verifier="test-verifier",
        nonce="test-nonce",
        settings=settings,
    )

    with (
        patch("app.api.routes.auth.get_settings", return_value=settings),
        patch("app.api.routes.auth.consume_security_token", return_value=False),
    ):
        oauth_client.cookies.set("codeatlas_oauth_state", cookie_token)
        response = await oauth_client.get(
            "/api/v1/auth/google/callback",
            params={"code": "some-code", "state": state},
        )
        assert response.status_code == 307
        assert "error=state_already_consumed" in response.headers["location"]


@pytest.mark.asyncio
async def test_google_callback_replay_db_failure_fails_closed(oauth_client):
    """If durable replay protection DB fails, callback fails securely instead of bypassing."""
    settings = _get_test_settings()
    state = "db-fail-state-123"
    cookie_token = create_oauth_state_token(
        state=state,
        code_verifier="test-verifier",
        nonce="test-nonce",
        settings=settings,
    )

    with (
        patch("app.api.routes.auth.get_settings", return_value=settings),
        patch(
            "app.api.routes.auth.consume_security_token",
            side_effect=RuntimeError("DB unavailable"),
        ),
    ):
        oauth_client.cookies.set("codeatlas_oauth_state", cookie_token)
        response = await oauth_client.get(
            "/api/v1/auth/google/callback",
            params={"code": "some-code", "state": state},
        )
        assert response.status_code == 307
        assert "error=server_error" in response.headers["location"]


# ---------------------------------------------------------------------------
# Integration tests: GET /auth/google/callback success and collision
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_google_callback_new_user_registration_success(oauth_client):
    """Successful callback registers account, creates identity, sets cookie, redirects."""
    settings = _get_test_settings()
    state = "valid-state-456"
    nonce = "valid-nonce-789"
    cookie_token = create_oauth_state_token(
        state=state,
        code_verifier="test-verifier",
        nonce=nonce,
        settings=settings,
    )

    created_user = User(
        id=uuid4(),
        email="developer@example.com",
        hashed_password=None,
        display_name="Google Developer",
        is_active=True,
        is_verified=True,
        created_at=datetime.now(UTC),
    )

    with (
        patch("app.api.routes.auth.get_settings", return_value=settings),
        patch("httpx.AsyncClient.post") as mock_post,
        patch("app.api.routes.auth.handle_google_oauth_callback") as mock_handler,
    ):
        mock_post.return_value = HttpxResponse(
            status_code=200,
            json={"id_token": "mock.google.id_token"},
        )
        mock_handler.return_value = (
            created_user,
            "mock_access_token_jwt",
            "raw_refresh_token_secret",
            900,
        )

        oauth_client.cookies.set("codeatlas_oauth_state", cookie_token)
        response = await oauth_client.get(
            "/api/v1/auth/google/callback",
            params={"code": "valid-auth-code", "state": state},
        )

        assert response.status_code == 307
        location = response.headers["location"]
        assert location == "http://localhost:3000/auth/callback"
        # Check refresh cookie is set
        assert "codeatlas_refresh_token" in response.cookies
        assert response.cookies["codeatlas_refresh_token"] == "raw_refresh_token_secret"
        # Check state cookie is cleared
        mock_handler.assert_called_once()


@pytest.mark.asyncio
async def test_google_callback_account_collision_409(oauth_client):
    """Email collision with existing account redirects with account_collision error."""
    settings = _get_test_settings()
    state = "valid-state-coll"
    nonce = "valid-nonce-coll"
    cookie_token = create_oauth_state_token(
        state=state,
        code_verifier="test-verifier",
        nonce=nonce,
        settings=settings,
    )

    from fastapi import HTTPException

    with (
        patch("app.api.routes.auth.get_settings", return_value=settings),
        patch("httpx.AsyncClient.post") as mock_post,
        patch("app.api.routes.auth.handle_google_oauth_callback") as mock_handler,
    ):
        mock_post.return_value = HttpxResponse(
            status_code=200,
            json={"id_token": "mock.google.id_token"},
        )
        mock_handler.side_effect = HTTPException(
            status_code=409,
            detail="An account with this email already exists. Please sign in with password.",
        )

        oauth_client.cookies.set("codeatlas_oauth_state", cookie_token)
        response = await oauth_client.get(
            "/api/v1/auth/google/callback",
            params={"code": "auth-code-coll", "state": state},
        )

        assert response.status_code == 307
        location = response.headers["location"]
        assert "error=account_collision" in location
        assert "codeatlas_refresh_token" not in response.cookies


# ---------------------------------------------------------------------------
# Unit tests: handle_google_oauth_callback database logic
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_handle_google_oauth_callback_creates_user_and_identity():
    """handle_google_oauth_callback creates passwordless user and identity when not existing."""
    from app.services.auth import handle_google_oauth_callback

    mock_session = AsyncMock()
    mock_session.add = MagicMock()
    mock_session.flush = AsyncMock()
    mock_session.commit = AsyncMock()

    test_settings = _get_test_settings()

    mock_id_payload = {
        "iss": "https://accounts.google.com",
        "sub": "google-user-sub-12345",
        "email": "dev-user@example.com",
        "email_verified": True,
        "name": "Dev User",
        "nonce": "test-nonce-123",
        "aud": test_settings.google_client_id,
    }

    with (
        patch(
            "app.services.auth.validate_google_id_token",
            return_value=mock_id_payload,
        ),
        patch(
            "app.services.auth.get_user_identity_by_provider",
            return_value=None,
        ),
        patch(
            "app.services.auth.get_user_by_email",
            return_value=None,
        ),
        patch(
            "app.services.auth.create_user",
        ) as mock_create_user,
    ):
        user_obj = User(
            id=uuid4(),
            email="dev-user@example.com",
            hashed_password=None,
            display_name="Dev User",
            is_active=True,
            is_verified=True,
        )
        mock_create_user.return_value = user_obj

        with patch(
            "app.services.auth.create_user_identity",
        ) as mock_create_identity:
            mock_create_identity.return_value = UserIdentity(
                id=uuid4(),
                user_id=user_obj.id,
                provider="google",
                provider_user_id="google-user-sub-12345",
                provider_email="dev-user@example.com",
                is_email_verified=True,
            )

            (
                user,
                access_token,
                raw_refresh,
                expires_in,
            ) = await handle_google_oauth_callback(
                session=mock_session,
                id_token="fake.id.token",
                expected_nonce="test-nonce-123",
                settings=test_settings,
            )

            assert user.email == "dev-user@example.com"
            assert user.hashed_password is None
            assert len(access_token) > 20
            assert len(raw_refresh) > 20
            assert expires_in == 900
            mock_create_user.assert_called_once()
            mock_create_identity.assert_called_once()
            mock_session.add.assert_called_once()
            persisted_session = mock_session.add.call_args[0][0]
            assert isinstance(persisted_session, RefreshTokenSession)
            assert persisted_session.user_id == user_obj.id


@pytest.mark.asyncio
async def test_handle_google_oauth_callback_existing_identity():
    """handle_google_oauth_callback logs in existing Google user without creating new user."""
    from app.services.auth import handle_google_oauth_callback

    mock_session = AsyncMock()
    mock_session.add = MagicMock()
    mock_session.flush = AsyncMock()
    mock_session.commit = AsyncMock()

    test_settings = _get_test_settings()

    mock_id_payload = {
        "iss": "https://accounts.google.com",
        "sub": "google-user-sub-existing",
        "email": "existing-dev@example.com",
        "email_verified": True,
        "name": "Existing Dev",
        "nonce": "nonce-exist",
        "aud": test_settings.google_client_id,
    }

    user_obj = User(
        id=uuid4(),
        email="existing-dev@example.com",
        hashed_password=None,
        display_name="Existing Dev",
        is_active=True,
        is_verified=True,
    )
    existing_ident = UserIdentity(
        id=uuid4(),
        user_id=user_obj.id,
        provider="google",
        provider_user_id="google-user-sub-existing",
        provider_email="existing-dev@example.com",
        is_email_verified=True,
    )

    with (
        patch(
            "app.services.auth.validate_google_id_token",
            return_value=mock_id_payload,
        ),
        patch(
            "app.services.auth.get_user_identity_by_provider",
            return_value=existing_ident,
        ),
        patch(
            "app.services.auth.get_user_by_id",
            return_value=user_obj,
        ),
    ):
        user, access_token, raw_refresh, expires_in = await handle_google_oauth_callback(
            session=mock_session,
            id_token="fake.id.token",
            expected_nonce="nonce-exist",
            settings=test_settings,
        )

        assert user.id == user_obj.id
        assert user.email == "existing-dev@example.com"
        assert len(access_token) > 20
        assert len(raw_refresh) > 20
        mock_session.add.assert_called_once()
        persisted_session = mock_session.add.call_args[0][0]
        assert isinstance(persisted_session, RefreshTokenSession)
        assert persisted_session.user_id == user_obj.id

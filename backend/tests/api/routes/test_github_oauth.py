from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest
import pytest_asyncio
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from httpx import Response as HttpxResponse

from app.api.dependencies import get_db
from app.core.config import Settings
from app.core.security import create_oauth_state_token
from app.database.models import RefreshTokenSession, User, UserIdentity
from app.main import app as fastapi_app
from app.services.auth import (
    extract_verified_github_email,
    handle_github_oauth_callback,
)


@pytest_asyncio.fixture
async def github_oauth_client():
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
        "github_client_id": "test-github-client-id",
        "github_client_secret": "test-github-client-secret",
        "github_redirect_uri": "http://localhost:8000/api/v1/auth/github/callback",
        "frontend_origin": "http://localhost:3000",
    }
    defaults.update(kwargs)
    return Settings.model_validate(defaults)


# ---------------------------------------------------------------------------
# Unit tests: extract_verified_github_email
# ---------------------------------------------------------------------------


def test_extract_verified_github_email_primary_verified():
    emails = [
        {"email": "secondary@example.com", "primary": False, "verified": True},
        {"email": "primary@example.com", "primary": True, "verified": True},
        {"email": "unverified@example.com", "primary": False, "verified": False},
    ]
    assert extract_verified_github_email(emails) == "primary@example.com"


def test_extract_verified_github_email_any_verified_when_no_primary():
    emails = [
        {"email": "unverified@example.com", "primary": True, "verified": False},
        {"email": "verified-secondary@example.com", "primary": False, "verified": True},
    ]
    assert extract_verified_github_email(emails) == "verified-secondary@example.com"


def test_extract_verified_github_email_fallback_matching_verified():
    emails = [
        {"email": "public@example.com", "primary": False, "verified": True},
        {"email": "other@example.com", "primary": False, "verified": True},
    ]
    assert (
        extract_verified_github_email(emails, fallback_email="public@example.com")
        == "public@example.com"
    )


def test_extract_verified_github_email_raises_400_when_no_verified_emails():
    emails = [
        {"email": "unverified1@example.com", "primary": True, "verified": False},
        {"email": "unverified2@example.com", "primary": False, "verified": False},
    ]
    with pytest.raises(HTTPException) as exc_info:
        extract_verified_github_email(emails)
    assert exc_info.value.status_code == 400
    assert "No verified email address found" in exc_info.value.detail


# ---------------------------------------------------------------------------
# Route tests: GET /auth/github/start
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_github_auth_start_unconfigured_returns_503(github_oauth_client):
    settings = _get_test_settings(github_client_id=None)
    with patch("app.api.routes.auth.get_settings", return_value=settings):
        response = await github_oauth_client.get("/api/v1/auth/github/start")
        assert response.status_code == 503
        assert "GitHub OAuth is not configured" in response.json()["detail"]


@pytest.mark.asyncio
async def test_github_auth_start_success_redirect_and_cookie(github_oauth_client):
    settings = _get_test_settings()
    with patch("app.api.routes.auth.get_settings", return_value=settings):
        response = await github_oauth_client.get("/api/v1/auth/github/start")
        assert response.status_code == 307

        location = response.headers.get("location")
        assert location is not None
        parsed = urlparse(location)
        assert parsed.netloc == "github.com"
        assert parsed.path == "/login/oauth/authorize"

        query_params = parse_qs(parsed.query)
        assert query_params["client_id"] == [settings.github_client_id]
        assert query_params["redirect_uri"] == [settings.github_redirect_uri]
        # Minimal scopes check: strictly read-only identity, NO repo scopes
        assert query_params["scope"] == ["read:user user:email"]
        assert "state" in query_params

        # Verify state cookie
        assert "codeatlas_oauth_state" in response.cookies
        state_cookie = response.cookies["codeatlas_oauth_state"]
        assert len(state_cookie) > 20


# ---------------------------------------------------------------------------
# Route tests: GET /auth/github/callback Error Paths
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_github_callback_user_denied_access(github_oauth_client):
    settings = _get_test_settings()
    with patch("app.api.routes.auth.get_settings", return_value=settings):
        response = await github_oauth_client.get(
            "/api/v1/auth/github/callback",
            params={
                "error": "access_denied",
                "error_description": "The user has denied your application access.",
            },
        )
        assert response.status_code == 307
        location = response.headers["location"]
        assert "error=github_access_denied" in location
        assert "codeatlas_oauth_state" in response.headers.get("set-cookie", "")


@pytest.mark.asyncio
async def test_github_callback_missing_code_or_state(github_oauth_client):
    settings = _get_test_settings()
    with patch("app.api.routes.auth.get_settings", return_value=settings):
        response = await github_oauth_client.get(
            "/api/v1/auth/github/callback",
            params={"code": "auth-code-only"},
        )
        assert response.status_code == 307
        assert "error=missing_parameters" in response.headers["location"]


@pytest.mark.asyncio
async def test_github_callback_missing_state_cookie(github_oauth_client):
    settings = _get_test_settings()
    with patch("app.api.routes.auth.get_settings", return_value=settings):
        response = await github_oauth_client.get(
            "/api/v1/auth/github/callback",
            params={"code": "auth-code", "state": "some-state"},
        )
        assert response.status_code == 307
        assert "error=missing_state_cookie" in response.headers["location"]


@pytest.mark.asyncio
async def test_github_callback_state_mismatch(github_oauth_client):
    settings = _get_test_settings()
    cookie_token = create_oauth_state_token(
        state="legitimate-state-value",
        code_verifier="test-verifier",
        nonce="test-nonce",
        settings=settings,
    )
    with patch("app.api.routes.auth.get_settings", return_value=settings):
        github_oauth_client.cookies.set("codeatlas_oauth_state", cookie_token)
        response = await github_oauth_client.get(
            "/api/v1/auth/github/callback",
            params={"code": "valid-code", "state": "attacker-tampered-state"},
        )
        assert response.status_code == 307
        assert "error=state_mismatch" in response.headers["location"]


@pytest.mark.asyncio
async def test_github_callback_state_already_consumed_replay(github_oauth_client):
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
        github_oauth_client.cookies.set("codeatlas_oauth_state", cookie_token)
        response = await github_oauth_client.get(
            "/api/v1/auth/github/callback",
            params={"code": "some-code", "state": state},
        )
        assert response.status_code == 307
        assert "error=state_already_consumed" in response.headers["location"]


@pytest.mark.asyncio
async def test_github_callback_replay_db_failure_fails_closed(github_oauth_client):
    settings = _get_test_settings()
    state = "db-fail-gh-123"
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
        github_oauth_client.cookies.set("codeatlas_oauth_state", cookie_token)
        response = await github_oauth_client.get(
            "/api/v1/auth/github/callback",
            params={"code": "some-code", "state": state},
        )
        assert response.status_code == 307
        assert "error=server_error" in response.headers["location"]


@pytest.mark.asyncio
async def test_github_callback_token_exchange_network_error(github_oauth_client):
    settings = _get_test_settings()
    state = "state-network-fail"
    cookie_token = create_oauth_state_token(
        state=state,
        code_verifier="verifier",
        nonce="nonce",
        settings=settings,
    )
    with (
        patch("app.api.routes.auth.get_settings", return_value=settings),
        patch("httpx.AsyncClient.post", side_effect=Exception("Connection reset")),
    ):
        github_oauth_client.cookies.set("codeatlas_oauth_state", cookie_token)
        response = await github_oauth_client.get(
            "/api/v1/auth/github/callback",
            params={"code": "code-123", "state": state},
        )
        assert response.status_code == 307
        assert "error=network_error" in response.headers["location"]


@pytest.mark.asyncio
async def test_github_callback_token_exchange_returned_error(github_oauth_client):
    settings = _get_test_settings()
    state = "state-token-err"
    cookie_token = create_oauth_state_token(
        state=state,
        code_verifier="verifier",
        nonce="nonce",
        settings=settings,
    )
    with (
        patch("app.api.routes.auth.get_settings", return_value=settings),
        patch("httpx.AsyncClient.post") as mock_post,
    ):
        mock_post.return_value = HttpxResponse(
            status_code=200,
            json={
                "error": "bad_verification_code",
                "error_description": "The code passed is incorrect or expired.",
            },
        )
        github_oauth_client.cookies.set("codeatlas_oauth_state", cookie_token)
        response = await github_oauth_client.get(
            "/api/v1/auth/github/callback",
            params={"code": "invalid-code", "state": state},
        )
        assert response.status_code == 307
        assert "error=github_token_exchange_failed" in response.headers["location"]


# ---------------------------------------------------------------------------
# Route tests: GET /auth/github/callback Success & Collision
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_github_callback_success_sets_refresh_cookie_and_redirects(github_oauth_client):
    settings = _get_test_settings()
    state = "valid-github-state"
    cookie_token = create_oauth_state_token(
        state=state,
        code_verifier="test-verifier",
        nonce="test-nonce",
        settings=settings,
    )

    user_obj = User(
        id=uuid4(),
        email="octocat@github.com",
        hashed_password=None,
        display_name="Mona Lisa Octocat",
        is_active=True,
        is_verified=True,
    )

    with (
        patch("app.api.routes.auth.get_settings", return_value=settings),
        patch("httpx.AsyncClient.post") as mock_post,
        patch("app.api.routes.auth.handle_github_oauth_callback") as mock_handler,
    ):
        mock_post.return_value = HttpxResponse(
            status_code=200,
            json={
                "access_token": "gho_mock_access_token_12345",
                "token_type": "bearer",
                "scope": "read:user,user:email",
            },
        )
        mock_handler.return_value = (
            user_obj,
            "access_token_mock",
            "raw_refresh_token_secret",
            900,
        )

        github_oauth_client.cookies.set("codeatlas_oauth_state", cookie_token)
        response = await github_oauth_client.get(
            "/api/v1/auth/github/callback",
            params={"code": "gh-code-success", "state": state},
        )

        assert response.status_code == 307
        location = response.headers["location"]
        assert location == "http://localhost:3000/auth/callback"
        assert "codeatlas_refresh_token" in response.cookies
        assert response.cookies["codeatlas_refresh_token"] == "raw_refresh_token_secret"
        mock_handler.assert_called_once()


@pytest.mark.asyncio
async def test_github_callback_account_collision_409_redirects(github_oauth_client):
    settings = _get_test_settings()
    state = "state-gh-collision"
    cookie_token = create_oauth_state_token(
        state=state,
        code_verifier="test-verifier",
        nonce="test-nonce",
        settings=settings,
    )

    with (
        patch("app.api.routes.auth.get_settings", return_value=settings),
        patch("httpx.AsyncClient.post") as mock_post,
        patch("app.api.routes.auth.handle_github_oauth_callback") as mock_handler,
    ):
        mock_post.return_value = HttpxResponse(
            status_code=200,
            json={"access_token": "gho_mock_token"},
        )
        mock_handler.side_effect = HTTPException(
            status_code=409,
            detail=(
                "An account with this email address already exists. "
                "Please sign in using your existing email and password."
            ),
        )

        github_oauth_client.cookies.set("codeatlas_oauth_state", cookie_token)
        response = await github_oauth_client.get(
            "/api/v1/auth/github/callback",
            params={"code": "auth-code-coll", "state": state},
        )

        assert response.status_code == 307
        location = response.headers["location"]
        assert "error=account_collision" in location
        assert "codeatlas_refresh_token" not in response.cookies


# ---------------------------------------------------------------------------
# Unit tests: handle_github_oauth_callback Service Logic
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_handle_github_oauth_callback_creates_user_and_identity():
    mock_session = AsyncMock()
    mock_session.add = MagicMock()
    mock_session.flush = AsyncMock()
    mock_session.commit = AsyncMock()

    test_settings = _get_test_settings()

    mock_user_data = {
        "id": 98765432,
        "login": "octocat",
        "name": "The Octocat",
        "email": "octocat@github.com",
    }
    mock_emails_data = [
        {"email": "secondary@github.com", "primary": False, "verified": True},
        {"email": "octocat@github.com", "primary": True, "verified": True},
    ]

    mock_client = AsyncMock()
    user_resp = MagicMock()
    user_resp.status_code = 200
    user_resp.json.return_value = mock_user_data

    emails_resp = MagicMock()
    emails_resp.status_code = 200
    emails_resp.json.return_value = mock_emails_data

    mock_client.get.side_effect = [user_resp, emails_resp]

    with (
        patch("app.services.auth.get_user_identity_by_provider", return_value=None),
        patch("app.services.auth.get_user_by_email", return_value=None),
        patch("app.services.auth.create_user") as mock_create_user,
        patch("app.services.auth.create_user_identity") as mock_create_identity,
    ):
        user_obj = User(
            id=uuid4(),
            email="octocat@github.com",
            hashed_password=None,
            display_name="The Octocat",
            is_active=True,
            is_verified=True,
        )
        mock_create_user.return_value = user_obj
        mock_create_identity.return_value = UserIdentity(
            id=uuid4(),
            user_id=user_obj.id,
            provider="github",
            provider_user_id="98765432",
            provider_email="octocat@github.com",
            is_email_verified=True,
        )

        user, access_token, raw_refresh, expires_in = await handle_github_oauth_callback(
            session=mock_session,
            github_access_token="gho_test_access_token",
            settings=test_settings,
            http_client=mock_client,
        )

        assert user.email == "octocat@github.com"
        assert user.hashed_password is None
        assert len(access_token) > 20
        assert len(raw_refresh) > 20
        assert expires_in == 900
        mock_create_user.assert_called_once()
        mock_create_identity.assert_called_once()
        mock_session.add.assert_called_once()
        persisted = mock_session.add.call_args[0][0]
        assert isinstance(persisted, RefreshTokenSession)
        assert persisted.user_id == user_obj.id


@pytest.mark.asyncio
async def test_handle_github_oauth_callback_existing_identity_logs_in():
    mock_session = AsyncMock()
    mock_session.add = MagicMock()
    mock_session.flush = AsyncMock()
    mock_session.commit = AsyncMock()

    test_settings = _get_test_settings()

    mock_user_data = {"id": 11223344, "login": "existing_dev", "name": "Existing Developer"}
    mock_emails_data = [{"email": "existing_dev@example.com", "primary": True, "verified": True}]

    mock_client = AsyncMock()
    mock_client.get.side_effect = [
        MagicMock(status_code=200, json=lambda: mock_user_data),
        MagicMock(status_code=200, json=lambda: mock_emails_data),
    ]

    user_obj = User(
        id=uuid4(),
        email="existing_dev@example.com",
        hashed_password=None,
        display_name="Existing Developer",
        is_active=True,
        is_verified=True,
    )
    existing_ident = UserIdentity(
        id=uuid4(),
        user_id=user_obj.id,
        provider="github",
        provider_user_id="11223344",
        provider_email="existing_dev@example.com",
        is_email_verified=True,
    )

    with (
        patch("app.services.auth.get_user_identity_by_provider", return_value=existing_ident),
        patch("app.services.auth.get_user_by_id", return_value=user_obj),
    ):
        user, access_token, raw_refresh, expires_in = await handle_github_oauth_callback(
            session=mock_session,
            github_access_token="gho_test_token",
            settings=test_settings,
            http_client=mock_client,
        )

        assert user.id == user_obj.id
        assert user.email == "existing_dev@example.com"
        assert len(access_token) > 20
        assert len(raw_refresh) > 20
        mock_session.add.assert_called_once()
        persisted = mock_session.add.call_args[0][0]
        assert isinstance(persisted, RefreshTokenSession)
        assert persisted.user_id == user_obj.id


@pytest.mark.asyncio
async def test_handle_github_oauth_callback_email_collision_raises_409():
    """Verify that when a verified email matches an existing account, auto-linking is rejected."""
    mock_session = AsyncMock()
    mock_session.add = MagicMock()

    test_settings = _get_test_settings()

    mock_user_data = {"id": 99998888, "login": "collision_user", "name": "Collision User"}
    mock_emails_data = [{"email": "collision@example.com", "primary": True, "verified": True}]

    mock_client = AsyncMock()
    mock_client.get.side_effect = [
        MagicMock(status_code=200, json=lambda: mock_user_data),
        MagicMock(status_code=200, json=lambda: mock_emails_data),
    ]

    existing_user_obj = User(
        id=uuid4(),
        email="collision@example.com",
        hashed_password="some_argon2_hash",
        display_name="Original User",
        is_active=True,
        is_verified=True,
    )

    with (
        patch("app.services.auth.get_user_identity_by_provider", return_value=None),
        patch("app.services.auth.get_user_by_email", return_value=existing_user_obj),
    ):
        with pytest.raises(HTTPException) as exc_info:
            await handle_github_oauth_callback(
                session=mock_session,
                github_access_token="gho_collision_token",
                settings=test_settings,
                http_client=mock_client,
            )
        assert exc_info.value.status_code == 409
        assert "An account with this email address already exists" in exc_info.value.detail

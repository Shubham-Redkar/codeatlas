from unittest.mock import patch

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_db
from app.core.config import Settings
from app.core.security import create_oauth_state_token
from app.main import app as fastapi_app


def _get_test_settings() -> Settings:
    return Settings.model_validate(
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
            "google_redirect_uri": "http://localhost:8000/api/v1/auth/google/callback",
            "github_client_id": "test-github-client-id",
            "github_client_secret": "test-github-client-secret",
            "github_redirect_uri": "http://localhost:8000/api/v1/auth/github/callback",
            "frontend_origin": "http://localhost:3000",
        }
    )


@pytest_asyncio.fixture
async def real_db_oauth_client(db_session: AsyncSession):
    async def override_get_db():
        yield db_session

    fastapi_app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=fastapi_app, raise_app_exceptions=False)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        follow_redirects=False,
    ) as client:
        yield client
    fastapi_app.dependency_overrides.clear()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("callback_path", "expected_first_error"),
    [
        ("/api/v1/auth/google/callback", "network_error"),
        ("/api/v1/auth/github/callback", "network_error"),
    ],
)
async def test_oauth_state_remains_consumed_after_downstream_provider_failure(
    real_db_oauth_client: AsyncClient,
    callback_path: str,
    expected_first_error: str,
) -> None:
    """
    Verify real PostgreSQL persistence:
    1. Valid OAuth state is consumed and committed before external HTTP token exchange.
    2. Downstream provider HTTP failure returns an error redirect.
    3. Replaying the same OAuth state is rejected with state_already_consumed.
    """
    settings = _get_test_settings()
    state = f"persist-fail-{callback_path.split('/')[-2]}"
    cookie_token = create_oauth_state_token(
        state=state,
        code_verifier="test-verifier-123",
        nonce="test-nonce-123",
        settings=settings,
    )

    with (
        patch("app.api.routes.auth.get_settings", return_value=settings),
        patch("httpx.AsyncClient.post", side_effect=RuntimeError("Simulated provider outage")),
    ):
        real_db_oauth_client.cookies.set("codeatlas_oauth_state", cookie_token)
        first_res = await real_db_oauth_client.get(
            callback_path,
            params={"code": "auth-code-1", "state": state},
        )
        assert first_res.status_code == 307
        assert f"error={expected_first_error}" in first_res.headers["location"]

        # Replay attempt with the same state cookie must be rejected
        real_db_oauth_client.cookies.set("codeatlas_oauth_state", cookie_token)
        replay_res = await real_db_oauth_client.get(
            callback_path,
            params={"code": "auth-code-1", "state": state},
        )
        assert replay_res.status_code == 307
        assert "error=state_already_consumed" in replay_res.headers["location"]

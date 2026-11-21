from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
import pytest_asyncio
from fastapi import HTTPException, status
from httpx import ASGITransport, AsyncClient

from app.api.dependencies import get_current_user, get_db
from app.database.models import User
from app.main import app as fastapi_app


@pytest_asyncio.fixture
async def auth_client():
    async def override_get_db():
        yield AsyncMock()

    fastapi_app.dependency_overrides[get_db] = override_get_db

    transport = ASGITransport(
        app=fastapi_app,
        raise_app_exceptions=False,
    )
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client

    fastapi_app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_register_endpoint_success(auth_client):
    test_user = User(
        id=uuid4(),
        email="newuser@codeatlas.dev",
        hashed_password="hashed_argon2_password",
        display_name="New User",
        is_active=True,
        is_verified=False,
        created_at=datetime.now(UTC),
    )

    with patch("app.api.routes.auth.register_user") as mock_reg:
        mock_reg.return_value = (test_user, "mock_access_token", "mock_raw_refresh", 900)

        response = await auth_client.post(
            "/api/v1/auth/register",
            json={
                "email": "newuser@codeatlas.dev",
                "password": "ValidPassword123!",
                "display_name": "New User",
            },
        )

        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        assert data["access_token"] == "mock_access_token"
        assert data["user"]["email"] == "newuser@codeatlas.dev"
        assert data["expires_in"] == 900
        # Check cookie
        assert "codeatlas_refresh_token" in response.cookies


@pytest.mark.asyncio
async def test_register_endpoint_duplicate_conflict(auth_client):
    with patch("app.api.routes.auth.register_user") as mock_reg:
        mock_reg.side_effect = HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email address already exists.",
        )

        response = await auth_client.post(
            "/api/v1/auth/register",
            json={
                "email": "existing@codeatlas.dev",
                "password": "ValidPassword123!",
                "display_name": "Existing User",
            },
        )

        assert response.status_code == status.HTTP_409_CONFLICT
        assert "already exists" in response.json()["detail"]


@pytest.mark.asyncio
async def test_login_endpoint_success(auth_client):
    test_user = User(
        id=uuid4(),
        email="developer@codeatlas.dev",
        hashed_password="hash",
        display_name="Developer",
        is_active=True,
        is_verified=True,
        created_at=datetime.now(UTC),
    )

    with patch("app.api.routes.auth.authenticate_user") as mock_auth:
        mock_auth.return_value = (test_user, "login_access_token", "login_refresh_token", 900)

        response = await auth_client.post(
            "/api/v1/auth/login",
            json={
                "email": "developer@codeatlas.dev",
                "password": "Password123!",
            },
        )

        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["access_token"] == "login_access_token"
        assert data["user"]["email"] == "developer@codeatlas.dev"
        assert "codeatlas_refresh_token" in response.cookies


@pytest.mark.asyncio
async def test_login_endpoint_invalid_credentials(auth_client):
    with patch("app.api.routes.auth.authenticate_user") as mock_auth:
        mock_auth.side_effect = HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

        response = await auth_client.post(
            "/api/v1/auth/login",
            json={
                "email": "developer@codeatlas.dev",
                "password": "WrongPassword123!",
            },
        )

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert "Invalid email or password" in response.json()["detail"]


@pytest.mark.asyncio
async def test_refresh_endpoint_cookie_success(auth_client):
    test_user = User(
        id=uuid4(),
        email="developer@codeatlas.dev",
        hashed_password="hash",
        display_name="Developer",
        is_active=True,
        is_verified=True,
        created_at=datetime.now(UTC),
    )

    with patch("app.api.routes.auth.refresh_user_session") as mock_refresh:
        mock_refresh.return_value = (test_user, "new_access_token", "rotated_refresh_token", 900)

        response = await auth_client.post(
            "/api/v1/auth/refresh",
            headers={"Cookie": "codeatlas_refresh_token=valid_refresh_cookie"},
        )

        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["access_token"] == "new_access_token"
        assert response.cookies.get("codeatlas_refresh_token") == "rotated_refresh_token"


@pytest.mark.asyncio
async def test_refresh_endpoint_missing_token(auth_client):
    response = await auth_client.post("/api/v1/auth/refresh")
    assert response.status_code == status.HTTP_401_UNAUTHORIZED
    assert "Refresh token required" in response.json()["detail"]


@pytest.mark.asyncio
async def test_logout_endpoint(auth_client):
    with patch("app.api.routes.auth.logout_user_session") as mock_logout:
        mock_logout.return_value = None

        response = await auth_client.post(
            "/api/v1/auth/logout",
            headers={"Cookie": "codeatlas_refresh_token=some_token"},
        )

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["message"] == "Logged out successfully."
        # Refresh cookie should be cleared (empty or expired max-age 0)
        set_cookie_header = response.headers.get("set-cookie", "")
        is_cleared = (
            'codeatlas_refresh_token=""' in set_cookie_header
            or "max-age=0" in set_cookie_header.lower()
        )
        assert is_cleared


@pytest.mark.asyncio
async def test_me_endpoint_authenticated(auth_client):
    test_user = User(
        id=uuid4(),
        email="developer@codeatlas.dev",
        hashed_password="hash",
        display_name="Developer",
        is_active=True,
        is_verified=True,
        created_at=datetime.now(UTC),
    )

    async def override_get_current_user():
        return test_user

    fastapi_app.dependency_overrides[get_current_user] = override_get_current_user
    try:
        response = await auth_client.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer mock_valid_jwt"},
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["email"] == "developer@codeatlas.dev"
        assert response.json()["display_name"] == "Developer"
    finally:
        del fastapi_app.dependency_overrides[get_current_user]


@pytest.mark.asyncio
async def test_me_endpoint_unauthenticated(auth_client):
    response = await auth_client.get("/api/v1/auth/me")
    assert response.status_code == status.HTTP_401_UNAUTHORIZED

from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
import pytest_asyncio
from fastapi import HTTPException, status
from httpx import ASGITransport, AsyncClient

from app.api.dependencies import get_current_user, get_db
from app.api.routes import dependency_graph
from app.database.models.user import User
from app.main import app as fastapi_app

TEST_USER = User(
    id=UUID("00000000-0000-0000-0000-000000000001"),
    email="testuser@example.com",
    display_name="Test User",
    hashed_password="hash",
    is_active=True,
)


@pytest_asyncio.fixture
async def api_client(monkeypatch):
    """Create an API test client with mocked DB session and auth dependencies."""

    async def override_get_db():
        yield None

    async def override_get_current_user():
        return TEST_USER

    monkeypatch.setitem(
        fastapi_app.dependency_overrides,
        get_db,
        override_get_db,
    )
    monkeypatch.setitem(
        fastapi_app.dependency_overrides,
        get_current_user,
        override_get_current_user,
    )

    transport = ASGITransport(
        app=fastapi_app,
        raise_app_exceptions=False,
    )

    async with AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        yield client


@pytest.mark.asyncio
async def test_get_file_dependencies_endpoint_success(monkeypatch):
    """Returns direct and transitive dependencies and dependents."""
    file_id = UUID("12345678-1234-5678-1234-567812345678")

    file = SimpleNamespace(
        id=file_id,
        path="src/main.py",
        repository_id=UUID("99999999-9999-9999-9999-999999999999"),
    )
    repo = SimpleNamespace(
        id=file.repository_id,
        name="test-repo",
        user_id=TEST_USER.id,
    )
    monkeypatch.setattr(
        dependency_graph,
        "_verify_file_access",
        AsyncMock(return_value=(file, repo)),
    )
    direct_dependency = SimpleNamespace(path="src/helpers.py")
    transitive_dependency = SimpleNamespace(path="src/config.py")
    direct_dependent = SimpleNamespace(path="src/cli.py")
    transitive_dependent = SimpleNamespace(path="src/app.py")

    monkeypatch.setattr(
        dependency_graph,
        "get_file_dependency_details",
        AsyncMock(
            return_value={
                "file": file,
                "dependencies": [direct_dependency],
                "transitive_dependencies": [
                    direct_dependency,
                    transitive_dependency,
                ],
                "dependents": [direct_dependent],
                "transitive_dependents": [
                    direct_dependent,
                    transitive_dependent,
                ],
            },
        ),
    )

    response = await dependency_graph.get_file_dependencies(
        file_id=file_id,
        session=AsyncMock(),
        current_user=TEST_USER,
    )

    assert response.model_dump(mode="json") == {
        "file_id": str(file_id),
        "path": "src/main.py",
        "dependencies": ["src/helpers.py"],
        "transitive_dependencies": [
            "src/helpers.py",
            "src/config.py",
        ],
        "dependents": ["src/cli.py"],
        "transitive_dependents": [
            "src/cli.py",
            "src/app.py",
        ],
    }


@pytest.mark.asyncio
async def test_get_file_dependencies_returns_404_when_file_not_found(
    api_client,
    monkeypatch,
):
    """Returns 404 when the requested repository file does not exist."""
    file_id = UUID("12345678-1234-5678-1234-567812345678")

    monkeypatch.setattr(
        dependency_graph,
        "_verify_file_access",
        AsyncMock(
            side_effect=HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Repository file not found.",
            )
        ),
    )

    response = await api_client.get(f"/api/v1/repositories/files/{file_id}/dependencies")

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Repository file not found.",
    }


@pytest.mark.asyncio
async def test_get_file_dependencies_returns_200_with_dependency_details(
    api_client,
    monkeypatch,
):
    """Returns dependency details through the HTTP API."""
    file_id = UUID("12345678-1234-5678-1234-567812345678")

    file = SimpleNamespace(
        id=file_id,
        path="src/main.py",
        repository_id=UUID("99999999-9999-9999-9999-999999999999"),
    )
    repo = SimpleNamespace(
        id=file.repository_id,
        name="test-repo",
        user_id=TEST_USER.id,
    )
    monkeypatch.setattr(
        dependency_graph,
        "_verify_file_access",
        AsyncMock(return_value=(file, repo)),
    )
    direct_dependency = SimpleNamespace(path="src/helpers.py")
    transitive_dependency = SimpleNamespace(path="src/config.py")
    direct_dependent = SimpleNamespace(path="src/cli.py")
    transitive_dependent = SimpleNamespace(path="src/app.py")

    monkeypatch.setattr(
        dependency_graph,
        "get_file_dependency_details",
        AsyncMock(
            return_value={
                "file": file,
                "dependencies": [direct_dependency],
                "transitive_dependencies": [
                    direct_dependency,
                    transitive_dependency,
                ],
                "dependents": [direct_dependent],
                "transitive_dependents": [
                    direct_dependent,
                    transitive_dependent,
                ],
            },
        ),
    )

    response = await api_client.get(f"/api/v1/repositories/files/{file_id}/dependencies")

    assert response.status_code == 200
    assert response.json() == {
        "file_id": str(file_id),
        "path": "src/main.py",
        "dependencies": ["src/helpers.py"],
        "transitive_dependencies": [
            "src/helpers.py",
            "src/config.py",
        ],
        "dependents": ["src/cli.py"],
        "transitive_dependents": [
            "src/cli.py",
            "src/app.py",
        ],
    }

from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch
from uuid import UUID

import pytest
import pytest_asyncio
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient

from app.api.dependencies import get_current_user, get_db
from app.api.routes import dependency_graph, repositories
from app.database.models import Repository, RepositoryFile, User
from app.main import app as fastapi_app
from app.schemas.repositories import RepositoryFileContentResponse

TEST_USER_ID = UUID("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")
TEST_USER = User(
    id=TEST_USER_ID,
    email="tester@codeatlas.dev",
    hashed_password="hash",
    display_name="Tester",
    is_active=True,
    is_verified=True,
    created_at=datetime.now(UTC),
)


@pytest_asyncio.fixture
async def api_client(monkeypatch):
    """Create an API client with dependency overrides for get_db and get_current_user."""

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

    fastapi_app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_get_file_content_endpoint_success(api_client, monkeypatch):
    file_id = UUID("11111111-2222-3333-4444-555555555555")
    repo_id = UUID("66666666-7777-8888-9999-000000000000")

    mock_repo = Repository(
        id=repo_id,
        name="test-repo",
        url="https://github.com/owner/repo",
        branch="main",
        user_id=TEST_USER_ID,
    )
    monkeypatch.setattr(repositories, "get_repository", AsyncMock(return_value=mock_repo))

    expected_resp = RepositoryFileContentResponse(
        file_id=file_id,
        repository_id=repo_id,
        path="app/main.py",
        language="python",
        size_bytes=150,
        content="print('CodeAtlas verified')\n",
        encoding="utf-8",
        commit_sha="c9d286c72c5bbde1cf8f14f33956e5f676dc8bc2",
    )

    mock_get_content = AsyncMock(return_value=expected_resp)
    monkeypatch.setattr(repositories, "get_repository_file_content", mock_get_content)

    response = await api_client.get(f"/api/v1/repositories/{repo_id}/files/{file_id}/content")

    assert response.status_code == 200
    data = response.json()
    assert data["file_id"] == str(file_id)
    assert data["repository_id"] == str(repo_id)
    assert data["path"] == "app/main.py"
    assert data["content"] == "print('CodeAtlas verified')\n"
    assert data["commit_sha"] == "c9d286c72c5bbde1cf8f14f33956e5f676dc8bc2"


@pytest.mark.asyncio
async def test_get_file_content_endpoint_file_scoped(api_client, monkeypatch):
    file_id = UUID("11111111-2222-3333-4444-555555555555")
    repo_id = UUID("66666666-7777-8888-9999-000000000000")

    mock_file = RepositoryFile(
        id=file_id,
        repository_id=repo_id,
        path="README.md",
        content_hash="mockhash",
        size_bytes=42,
    )
    mock_repo = Repository(
        id=repo_id,
        name="test-repo",
        url="https://github.com/owner/repo",
        branch="main",
        user_id=TEST_USER_ID,
    )
    monkeypatch.setattr(dependency_graph, "get_repository_file", AsyncMock(return_value=mock_file))
    monkeypatch.setattr(dependency_graph, "get_repository", AsyncMock(return_value=mock_repo))

    expected_resp = RepositoryFileContentResponse(
        file_id=file_id,
        repository_id=repo_id,
        path="README.md",
        language="markdown",
        size_bytes=42,
        content="# Readme content\n",
        encoding="utf-8",
        commit_sha="c9d286c72c5bbde1cf8f14f33956e5f676dc8bc2",
    )

    with patch(
        "app.api.routes.dependency_graph.get_repository_file_content",
        AsyncMock(return_value=expected_resp),
    ):
        response = await api_client.get(f"/api/v1/repositories/files/{file_id}/content")
        assert response.status_code == 200
        assert response.json()["content"] == "# Readme content\n"


@pytest.mark.asyncio
async def test_get_file_content_endpoint_cross_repository_mismatch(api_client, monkeypatch):
    file_id = UUID("11111111-2222-3333-4444-555555555555")
    repo_id = UUID("66666666-7777-8888-9999-000000000000")

    mock_repo = Repository(
        id=repo_id,
        name="test-repo",
        url="https://github.com/owner/repo",
        branch="main",
        user_id=TEST_USER_ID,
    )
    monkeypatch.setattr(repositories, "get_repository", AsyncMock(return_value=mock_repo))

    mock_get_content = AsyncMock(
        side_effect=HTTPException(
            status_code=404,
            detail="Repository file not found in the specified repository.",
        )
    )
    monkeypatch.setattr(repositories, "get_repository_file_content", mock_get_content)

    response = await api_client.get(f"/api/v1/repositories/{repo_id}/files/{file_id}/content")

    assert response.status_code == 404
    assert "Repository file not found in the specified repository" in response.json()["detail"]
    mock_get_content.assert_called_once()
    _, kwargs = mock_get_content.call_args
    assert kwargs["file_id"] == file_id
    assert kwargs["repository_id"] == repo_id


@pytest.mark.asyncio
async def test_get_file_content_endpoint_nonexistent_repository(api_client, monkeypatch):
    file_id = UUID("11111111-2222-3333-4444-555555555555")
    repo_id = UUID("66666666-7777-8888-9999-000000000000")

    # get_repository returns None
    monkeypatch.setattr(repositories, "get_repository", AsyncMock(return_value=None))

    response = await api_client.get(f"/api/v1/repositories/{repo_id}/files/{file_id}/content")

    assert response.status_code == 404
    assert "Repository not found" in response.json()["detail"]


@pytest.mark.asyncio
async def test_get_file_content_endpoint_nonexistent_file(api_client, monkeypatch):
    file_id = UUID("11111111-2222-3333-4444-555555555555")
    repo_id = UUID("66666666-7777-8888-9999-000000000000")

    mock_repo = Repository(
        id=repo_id,
        name="test-repo",
        url="https://github.com/owner/repo",
        branch="main",
        user_id=TEST_USER_ID,
    )
    monkeypatch.setattr(repositories, "get_repository", AsyncMock(return_value=mock_repo))

    mock_get_content = AsyncMock(
        side_effect=HTTPException(
            status_code=404,
            detail="Repository file not found.",
        )
    )
    monkeypatch.setattr(repositories, "get_repository_file_content", mock_get_content)

    response = await api_client.get(f"/api/v1/repositories/{repo_id}/files/{file_id}/content")

    assert response.status_code == 404
    assert "Repository file not found" in response.json()["detail"]

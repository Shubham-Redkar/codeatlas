from unittest.mock import AsyncMock, patch
from uuid import UUID

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.api.dependencies import get_db
from app.api.routes import repositories
from app.main import app as fastapi_app
from app.schemas.repositories import RepositoryFileContentResponse


@pytest_asyncio.fixture
async def api_client(monkeypatch):
    """Create an API client with dependency override for get_db."""

    async def override_get_db():
        yield None

    monkeypatch.setitem(
        fastapi_app.dependency_overrides,
        get_db,
        override_get_db,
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
async def test_get_file_content_endpoint_success(api_client, monkeypatch):
    file_id = UUID("11111111-2222-3333-4444-555555555555")
    repo_id = UUID("66666666-7777-8888-9999-000000000000")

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

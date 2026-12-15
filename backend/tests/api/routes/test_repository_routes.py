from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from pydantic import HttpUrl, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user, get_db
from app.api.routes import repositories
from app.core.exceptions import GitCloneError
from app.database.models.user import User
from app.main import app as fastapi_app
from app.schemas.repositories import RepositoryCreateRequest

TEST_USER = User(
    id=UUID("00000000-0000-0000-0000-000000000001"),
    email="testuser@example.com",
    display_name="Test User",
    hashed_password="hash",
    is_active=True,
)


@pytest.mark.asyncio
async def test_create_repository_success(monkeypatch):
    """Returns the created repository and indexed file count."""
    repository = SimpleNamespace(
        id=UUID("12345678-1234-5678-1234-567812345678"),
        name="example-repo",
        url=HttpUrl("https://github.com/example/example-repo"),
        branch="main",
        user_id=TEST_USER.id,
    )
    file_count = 12

    mock_ingest = AsyncMock(return_value=(repository, file_count))
    monkeypatch.setattr(repositories, "ingest_repository", mock_ingest)

    request = RepositoryCreateRequest(
        url=HttpUrl("https://github.com/example/example-repo"),
        branch="main",
    )
    session = AsyncMock(spec=AsyncSession)
    session.execute = AsyncMock(return_value=MagicMock(all=MagicMock(return_value=[])))

    response = await repositories.create_repository(
        request=request,
        session=session,
        current_user=TEST_USER,
    )

    assert response.id == UUID("12345678-1234-5678-1234-567812345678")
    assert response.name == "example-repo"
    assert str(response.url).rstrip("/") == ("https://github.com/example/example-repo")
    assert response.branch == "main"
    assert response.file_count == 12

    mock_ingest.assert_awaited_once_with(
        session=session,
        url="https://github.com/example/example-repo",
        branch="main",
        user_id=TEST_USER.id,
    )


@pytest.mark.asyncio
async def test_create_repository_propagates_ingestion_error(monkeypatch):
    """Propagates errors raised by the ingestion service."""
    mock_ingest = AsyncMock(
        side_effect=RuntimeError("Repository ingestion failed"),
    )
    monkeypatch.setattr(repositories, "ingest_repository", mock_ingest)

    request = RepositoryCreateRequest(
        url=HttpUrl("https://github.com/example/example-repo"),
        branch="main",
    )
    session = AsyncMock(spec=AsyncSession)
    session.execute = AsyncMock(return_value=MagicMock(all=MagicMock(return_value=[])))

    with pytest.raises(
        RuntimeError,
        match="Repository ingestion failed",
    ):
        await repositories.create_repository(
            request=request,
            session=session,
            current_user=TEST_USER,
        )

    mock_ingest.assert_awaited_once_with(
        session=session,
        url="https://github.com/example/example-repo",
        branch="main",
        user_id=TEST_USER.id,
    )


@pytest_asyncio.fixture
async def api_client(monkeypatch):
    """Create an API client without opening a database connection."""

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
async def test_create_repository_endpoint_success(
    api_client,
    monkeypatch,
):
    """Returns HTTP 201 with the repository and indexed file count."""
    repository = SimpleNamespace(
        id=UUID("12345678-1234-5678-1234-567812345678"),
        name="example-repo",
        url=HttpUrl("https://github.com/example/example-repo"),
        branch="main",
    )

    mock_ingest = AsyncMock(return_value=(repository, 12))
    monkeypatch.setattr(
        repositories,
        "ingest_repository",
        mock_ingest,
    )

    response = await api_client.post(
        "/api/v1/repositories",
        json={
            "url": "https://github.com/example/example-repo",
            "branch": "main",
        },
    )

    assert response.status_code == 201
    assert response.json() == {
        "id": "12345678-1234-5678-1234-567812345678",
        "name": "example-repo",
        "url": "https://github.com/example/example-repo",
        "branch": "main",
        "file_count": 12,
        "commit_sha": None,
        "embedding_model": None,
        "embedding_status": "unavailable",
        "total_chunks": 0,
        "embedded_chunks": 0,
    }

    mock_ingest.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_repository_endpoint_invalid_url(
    api_client,
    monkeypatch,
):
    """Returns HTTP 422 without invoking ingestion for an invalid URL."""
    mock_ingest = AsyncMock()
    monkeypatch.setattr(
        repositories,
        "ingest_repository",
        mock_ingest,
    )

    response = await api_client.post(
        "/api/v1/repositories",
        json={"url": "not-a-url"},
    )

    assert response.status_code == 422
    assert response.json()["detail"]
    mock_ingest.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_repository_endpoint_git_clone_failure(
    api_client,
    monkeypatch,
):
    """Returns HTTP 400 when Git cloning fails."""
    mock_ingest = AsyncMock(
        side_effect=GitCloneError("clone failed"),
    )
    monkeypatch.setattr(
        repositories,
        "ingest_repository",
        mock_ingest,
    )

    response = await api_client.post(
        "/api/v1/repositories",
        json={
            "url": "https://github.com/example/example-repo",
            "branch": "main",
        },
    )

    assert response.status_code == 400
    assert response.json() == {
        "detail": "Failed to clone repository.",
        "code": "GIT_CLONE_ERROR",
    }

    mock_ingest.assert_awaited_once()


@pytest.mark.asyncio
async def test_list_repository_files_endpoint_success(
    api_client,
    monkeypatch,
):
    """Returns HTTP 200 with list of repository files."""
    repo_id = UUID("12345678-1234-5678-1234-567812345678")
    file_id = UUID("87654321-4321-8765-4321-876543210987")
    mock_repo = SimpleNamespace(id=repo_id, name="example", user_id=TEST_USER.id)
    mock_file = SimpleNamespace(
        id=file_id,
        path="app/main.py",
        language="python",
        size_bytes=1024,
    )

    monkeypatch.setattr(repositories, "get_repository", AsyncMock(return_value=mock_repo))
    monkeypatch.setattr(repositories, "get_repository_files", AsyncMock(return_value=[mock_file]))

    response = await api_client.get(f"/api/v1/repositories/{repo_id}/files")
    assert response.status_code == 200
    assert response.json() == [
        {
            "id": str(file_id),
            "path": "app/main.py",
            "language": "python",
            "size_bytes": 1024,
        }
    ]


@pytest.mark.asyncio
async def test_list_repository_files_endpoint_not_found(
    api_client,
    monkeypatch,
):
    """Returns HTTP 404 when repository does not exist."""
    repo_id = UUID("12345678-1234-5678-1234-567812345678")
    monkeypatch.setattr(repositories, "get_repository", AsyncMock(return_value=None))

    response = await api_client.get(f"/api/v1/repositories/{repo_id}/files")
    assert response.status_code == 404
    assert response.json() == {"detail": "Repository not found."}


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://127.0.0.1:8000/owner/repo",
        "http://localhost:11434/owner/repo",
        "http://169.254.169.254/latest/meta-data",
        "http://10.0.0.1/internal/repo",
        "https://user:secret@github.com/owner/repo",
        "http://github.com/owner/repo",
        "https://gitlab.com/org/repo",
        "https://github.com:8443/owner/repo",
        "https://github.com/owner/repo?tab=readme",
        "https://github.com/owner",
        "https://github.com/owner/repo/tree/main",
        "https://github.com/../repo",
    ],
)
def test_repository_create_request_rejects_unsafe_urls(bad_url: str) -> None:
    """Reject non-GitHub hosts, http scheme, custom ports, credentials, and invalid paths."""
    with pytest.raises(ValidationError):
        RepositoryCreateRequest(url=HttpUrl(bad_url))


def test_repository_create_request_rejects_dash_branch() -> None:
    """Reject branch names starting with '-' to prevent git option injection."""
    with pytest.raises(ValidationError):
        RepositoryCreateRequest(
            url=HttpUrl("https://github.com/example/repo"),
            branch="--upload-pack=evil",
        )


def test_compute_embedding_status_variants() -> None:
    """Verify completed, partial, and unavailable embedding status mapping."""
    assert repositories._compute_embedding_status("qwen3-embedding:0.6b", 10, 10) == "completed"
    assert repositories._compute_embedding_status("qwen3-embedding:0.6b", 0, 0) == "completed"
    assert repositories._compute_embedding_status(None, 0, 0) == "unavailable"
    assert repositories._compute_embedding_status(None, 10, 0) == "unavailable"
    assert repositories._compute_embedding_status(None, 10, 4) == "partial"
    assert repositories._compute_embedding_status("qwen3-embedding:0.6b", 10, 4) == "partial"

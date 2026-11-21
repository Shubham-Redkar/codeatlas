from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.api.dependencies import get_current_user, get_db
from app.api.routes import dependency_graph, repositories
from app.database.models import Repository, RepositoryFile, User
from app.database.repositories.repository import get_repositories_for_user
from app.main import app as fastapi_app

USER_A_ID = UUID("aaaaaaaa-1111-2222-3333-aaaaaaaaaaaa")
USER_A = User(
    id=USER_A_ID,
    email="user_a@codeatlas.dev",
    hashed_password="hash",
    display_name="User A",
    is_active=True,
    is_verified=True,
    created_at=datetime.now(UTC),
)

USER_B_ID = UUID("bbbbbbbb-1111-2222-3333-bbbbbbbbbbbb")
USER_B = User(
    id=USER_B_ID,
    email="user_b@codeatlas.dev",
    hashed_password="hash",
    display_name="User B",
    is_active=True,
    is_verified=True,
    created_at=datetime.now(UTC),
)


@pytest_asyncio.fixture
async def unauth_client():
    """Client with no authentication headers or overrides."""

    async def override_get_db():
        yield None

    fastapi_app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=fastapi_app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    fastapi_app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def user_a_client():
    """Client authenticated as User A."""

    async def override_get_db():
        yield None

    async def override_get_current_user():
        return USER_A

    fastapi_app.dependency_overrides[get_db] = override_get_db
    fastapi_app.dependency_overrides[get_current_user] = override_get_current_user
    transport = ASGITransport(app=fastapi_app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    fastapi_app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def user_b_client():
    """Client authenticated as User B."""

    async def override_get_db():
        yield None

    async def override_get_current_user():
        return USER_B

    fastapi_app.dependency_overrides[get_db] = override_get_db
    fastapi_app.dependency_overrides[get_current_user] = override_get_current_user
    transport = ASGITransport(app=fastapi_app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    fastapi_app.dependency_overrides.clear()


# ============================================================================
# 1. Backend Unauthenticated Access Tests (Verify HTTP 401)
# ============================================================================


@pytest.mark.asyncio
async def test_unauthenticated_create_repository_returns_401(unauth_client):
    response = await unauth_client.post(
        "/api/v1/repositories",
        json={"url": "https://github.com/org/repo", "branch": "main"},
    )
    assert response.status_code == 401
    assert "Authentication required" in response.json()["detail"]


@pytest.mark.asyncio
async def test_unauthenticated_list_repositories_returns_401(unauth_client):
    response = await unauth_client.get("/api/v1/repositories")
    assert response.status_code == 401
    assert "Authentication required" in response.json()["detail"]


@pytest.mark.asyncio
async def test_unauthenticated_list_repository_files_returns_401(unauth_client):
    repo_id = uuid4()
    response = await unauth_client.get(f"/api/v1/repositories/{repo_id}/files")
    assert response.status_code == 401
    assert "Authentication required" in response.json()["detail"]


@pytest.mark.asyncio
async def test_unauthenticated_get_scoped_file_content_returns_401(unauth_client):
    repo_id = uuid4()
    file_id = uuid4()
    response = await unauth_client.get(f"/api/v1/repositories/{repo_id}/files/{file_id}/content")
    assert response.status_code == 401
    assert "Authentication required" in response.json()["detail"]


@pytest.mark.asyncio
async def test_unauthenticated_query_repository_returns_401(unauth_client):
    repo_id = uuid4()
    response = await unauth_client.post(
        f"/api/v1/repositories/{repo_id}/query",
        json={"query": "How does authentication work?"},
    )
    assert response.status_code == 401
    assert "Authentication required" in response.json()["detail"]


@pytest.mark.asyncio
async def test_unauthenticated_get_file_dependencies_returns_401(unauth_client):
    file_id = uuid4()
    response = await unauth_client.get(f"/api/v1/repositories/files/{file_id}/dependencies")
    assert response.status_code == 401
    assert "Authentication required" in response.json()["detail"]


@pytest.mark.asyncio
async def test_unauthenticated_get_unscoped_file_content_returns_401(unauth_client):
    file_id = uuid4()
    response = await unauth_client.get(f"/api/v1/repositories/files/{file_id}/content")
    assert response.status_code == 401
    assert "Authentication required" in response.json()["detail"]


# ============================================================================
# 2. Backend Ownership Isolation Tests (User A vs User B)
# ============================================================================


@pytest.mark.asyncio
async def test_ownership_isolation_file_listing(user_a_client, monkeypatch):
    repo_b_id = uuid4()
    repo_b = Repository(
        id=repo_b_id,
        name="repo-b",
        url="https://github.com/user-b/repo",
        branch="main",
        user_id=USER_B_ID,  # Owned by User B
    )
    monkeypatch.setattr(repositories, "get_repository", AsyncMock(return_value=repo_b))

    # User A attempts to list files of User B's repository -> must return 404
    response = await user_a_client.get(f"/api/v1/repositories/{repo_b_id}/files")
    assert response.status_code == 404
    assert response.json()["detail"] == "Repository not found."


@pytest.mark.asyncio
async def test_ownership_isolation_scoped_source_retrieval(user_a_client, monkeypatch):
    repo_b_id = uuid4()
    file_id = uuid4()
    repo_b = Repository(
        id=repo_b_id,
        name="repo-b",
        url="https://github.com/user-b/repo",
        branch="main",
        user_id=USER_B_ID,  # Owned by User B
    )
    monkeypatch.setattr(repositories, "get_repository", AsyncMock(return_value=repo_b))

    # User A attempts to read source code of User B's repository -> must return 404
    response = await user_a_client.get(f"/api/v1/repositories/{repo_b_id}/files/{file_id}/content")
    assert response.status_code == 404
    assert response.json()["detail"] == "Repository not found."


@pytest.mark.asyncio
async def test_ownership_isolation_reasoning_query(user_a_client, monkeypatch):
    repo_b_id = uuid4()
    repo_b = Repository(
        id=repo_b_id,
        name="repo-b",
        url="https://github.com/user-b/repo",
        branch="main",
        user_id=USER_B_ID,
    )
    monkeypatch.setattr(repositories, "get_repository", AsyncMock(return_value=repo_b))

    # User A attempts to query User B's repository -> must return 404
    response = await user_a_client.post(
        f"/api/v1/repositories/{repo_b_id}/query",
        json={"query": "Explain architecture"},
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "Repository not found."


@pytest.mark.asyncio
async def test_ownership_isolation_dependency_graph(user_a_client, monkeypatch):
    file_b_id = uuid4()
    repo_b_id = uuid4()

    file_b = RepositoryFile(
        id=file_b_id,
        repository_id=repo_b_id,
        path="service.py",
        content_hash="hash",
        size_bytes=100,
    )
    repo_b = Repository(
        id=repo_b_id,
        name="repo-b",
        url="https://github.com/user-b/repo",
        branch="main",
        user_id=USER_B_ID,  # Owned by User B
    )

    monkeypatch.setattr(dependency_graph, "get_repository_file", AsyncMock(return_value=file_b))
    monkeypatch.setattr(dependency_graph, "get_repository", AsyncMock(return_value=repo_b))

    # User A attempts to inspect User B's file dependencies -> must return 404
    response = await user_a_client.get(f"/api/v1/repositories/files/{file_b_id}/dependencies")
    assert response.status_code == 404
    assert response.json()["detail"] == "Repository file not found."


@pytest.mark.asyncio
async def test_ownership_isolation_unscoped_file_content(user_a_client, monkeypatch):
    file_b_id = uuid4()
    repo_b_id = uuid4()

    file_b = RepositoryFile(
        id=file_b_id,
        repository_id=repo_b_id,
        path="secret.py",
        content_hash="hash",
        size_bytes=100,
    )
    repo_b = Repository(
        id=repo_b_id,
        name="repo-b",
        url="https://github.com/user-b/repo",
        branch="main",
        user_id=USER_B_ID,
    )

    monkeypatch.setattr(dependency_graph, "get_repository_file", AsyncMock(return_value=file_b))
    monkeypatch.setattr(dependency_graph, "get_repository", AsyncMock(return_value=repo_b))

    # User A attempts to read User B's file content via unscoped endpoint -> must return 404
    response = await user_a_client.get(f"/api/v1/repositories/files/{file_b_id}/content")
    assert response.status_code == 404
    assert response.json()["detail"] == "Repository file not found."


@pytest.mark.asyncio
async def test_user_can_access_own_repository(user_a_client, monkeypatch):
    repo_a_id = uuid4()
    repo_a = Repository(
        id=repo_a_id,
        name="repo-a",
        url="https://github.com/user-a/repo",
        branch="main",
        user_id=USER_A_ID,  # Owned by User A
    )
    monkeypatch.setattr(repositories, "get_repository", AsyncMock(return_value=repo_a))
    monkeypatch.setattr(repositories, "get_repository_files", AsyncMock(return_value=[]))

    # User A accesses User A's repository -> 200 OK
    response = await user_a_client.get(f"/api/v1/repositories/{repo_a_id}/files")
    assert response.status_code == 200
    assert response.json() == []


# ============================================================================
# 3. Legacy NULL-Ownership Protection Tests
# ============================================================================


@pytest.mark.asyncio
async def test_legacy_null_owned_repo_inaccessible_to_unauthenticated(unauth_client):
    legacy_repo_id = uuid4()
    response = await unauth_client.get(f"/api/v1/repositories/{legacy_repo_id}/files")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_legacy_null_owned_repo_inaccessible_to_auth_users(
    user_a_client,
    monkeypatch,
):
    legacy_repo_id = uuid4()
    legacy_repo = Repository(
        id=legacy_repo_id,
        name="pulseops",
        url="https://github.com/owner/pulseops",
        branch="main",
        user_id=None,  # Legacy NULL ownership
    )
    monkeypatch.setattr(repositories, "get_repository", AsyncMock(return_value=legacy_repo))

    # Authenticated user cannot access NULL-owned repository -> returns 404
    response = await user_a_client.get(f"/api/v1/repositories/{legacy_repo_id}/files")
    assert response.status_code == 404
    assert response.json()["detail"] == "Repository not found."


@pytest.mark.asyncio
async def test_database_get_repositories_for_user_filters_strictly():
    session = AsyncMock()
    repo_a = Repository(
        id=uuid4(),
        name="repo-a",
        url="https://github.com/user-a/repo",
        branch="main",
        user_id=USER_A_ID,
    )
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = [repo_a]
    session.execute.return_value = mock_result

    repos = await get_repositories_for_user(session, user_id=USER_A_ID)
    assert len(repos) == 1
    assert repos[0].user_id == USER_A_ID

    # Verify query generated
    call_args = session.execute.call_args[0][0]
    query_str = str(call_args)
    assert "repositories.user_id = :user_id_1" in query_str
    assert "is_null" not in query_str.lower()

from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException

from app.database.models import Repository, RepositoryFile
from app.services.source_code import (
    MAX_CACHE_ENTRIES,
    MAX_FILE_SIZE_BYTES,
    _cache_get,
    _cache_set,
    fetch_fallback_file_content,
    fetch_github_blob_content,
    get_repository_file_content,
    validate_file_path,
)


def test_validate_file_path_edge_cases() -> None:
    # Null byte injection
    with pytest.raises(HTTPException) as exc:
        validate_file_path("path/\x00evil.py")
    assert exc.value.status_code == 400
    assert "Invalid or empty" in exc.value.detail

    # Absolute path rejected
    with pytest.raises(HTTPException) as exc:
        validate_file_path("/etc/passwd")
    assert exc.value.status_code == 400
    assert "Security violation" in exc.value.detail

    # Dot path rejected
    with pytest.raises(HTTPException) as exc:
        validate_file_path(".")
    assert exc.value.status_code == 400

    # Dot-dot path rejected
    with pytest.raises(HTTPException) as exc:
        validate_file_path("..")
    assert exc.value.status_code == 400


def test_cache_eviction_when_exceeding_max() -> None:
    for i in range(MAX_CACHE_ENTRIES + 10):
        _cache_set(f"key_{i}", f"content_{i}")

    # Oldest key should have been evicted
    assert _cache_get("key_0") is None
    # Latest key should be present
    assert _cache_get(f"key_{MAX_CACHE_ENTRIES + 9}") == f"content_{MAX_CACHE_ENTRIES + 9}"


@pytest.mark.asyncio
async def test_fetch_github_blob_content_edge_cases() -> None:
    # Empty blob SHA
    with pytest.raises(HTTPException) as exc:
        await fetch_github_blob_content("owner", "repo", "", "file.py")
    assert exc.value.status_code == 502

    mock_client = AsyncMock()

    # Timeout
    mock_client.get.side_effect = httpx.TimeoutException("Timeout")
    with pytest.raises(HTTPException) as exc:
        await fetch_github_blob_content(
            "owner", "repo", "sha123", "file.py", http_client=mock_client
        )
    assert exc.value.status_code == 504

    # RequestError
    mock_client.get.side_effect = httpx.RequestError("Network error")
    with pytest.raises(HTTPException) as exc:
        await fetch_github_blob_content(
            "owner", "repo", "sha123", "file.py", http_client=mock_client
        )
    assert exc.value.status_code == 502

    # Malformed JSON
    resp = MagicMock()
    resp.status_code = 200
    resp.json.side_effect = ValueError("Malformed JSON")
    mock_client.get.side_effect = None
    mock_client.get.return_value = resp
    with pytest.raises(HTTPException) as exc:
        await fetch_github_blob_content(
            "owner", "repo", "sha123", "file.py", http_client=mock_client
        )
    assert exc.value.status_code == 502

    # Non-dict JSON
    resp.json.side_effect = None
    resp.json.return_value = ["list", "not", "dict"]
    with pytest.raises(HTTPException) as exc:
        await fetch_github_blob_content(
            "owner", "repo", "sha123", "file.py", http_client=mock_client
        )
    assert exc.value.status_code == 502


@pytest.mark.asyncio
async def test_fetch_fallback_file_content_gitlab_edge_cases() -> None:
    mock_client = AsyncMock()

    # GitLab Timeout
    mock_client.get.side_effect = httpx.TimeoutException("Timeout")
    with pytest.raises(HTTPException) as exc:
        await fetch_fallback_file_content(
            "https://gitlab.com/owner/repo.git",
            "main.py",
            "main",
            http_client=mock_client,
        )
    assert exc.value.status_code == 504

    # GitLab RequestError
    mock_client.get.side_effect = httpx.RequestError("GitLab error")
    with pytest.raises(HTTPException) as exc:
        await fetch_fallback_file_content(
            "https://gitlab.com/owner/repo.git",
            "main.py",
            "main",
            http_client=mock_client,
        )
    assert exc.value.status_code == 502

    # GitLab 404
    resp = MagicMock()
    resp.status_code = 404
    mock_client.get.side_effect = None
    mock_client.get.return_value = resp
    with pytest.raises(HTTPException) as exc:
        await fetch_fallback_file_content(
            "https://gitlab.com/owner/repo.git",
            "main.py",
            "main",
            http_client=mock_client,
        )
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_fetch_fallback_file_content_bitbucket_edge_cases() -> None:
    mock_client = AsyncMock()

    # Bitbucket Timeout
    mock_client.get.side_effect = httpx.TimeoutException("Timeout")
    with pytest.raises(HTTPException) as exc:
        await fetch_fallback_file_content(
            "https://bitbucket.org/owner/repo.git",
            "main.py",
            "main",
            http_client=mock_client,
        )
    assert exc.value.status_code == 504

    # Bitbucket RequestError
    mock_client.get.side_effect = httpx.RequestError("Bitbucket error")
    with pytest.raises(HTTPException) as exc:
        await fetch_fallback_file_content(
            "https://bitbucket.org/owner/repo.git",
            "main.py",
            "main",
            http_client=mock_client,
        )
    assert exc.value.status_code == 502

    # Bitbucket 404
    resp = MagicMock()
    resp.status_code = 404
    mock_client.get.side_effect = None
    mock_client.get.return_value = resp
    with pytest.raises(HTTPException) as exc:
        await fetch_fallback_file_content(
            "https://bitbucket.org/owner/repo.git",
            "main.py",
            "main",
            http_client=mock_client,
        )
    assert exc.value.status_code == 404

    # Unsupported host
    with pytest.raises(HTTPException) as exc:
        await fetch_fallback_file_content(
            "https://unsupported-git-host.com/owner/repo.git",
            "main.py",
            "main",
            http_client=mock_client,
        )
    assert exc.value.status_code == 501


@pytest.mark.asyncio
async def test_get_repository_file_content_unscoped_and_size_validation() -> None:
    session = AsyncMock()
    repo_id = uuid4()
    file_id = uuid4()

    repo = Repository(
        id=repo_id,
        name="pulseops",
        url="https://github.com/org/pulseops",
        commit_sha="a" * 40,
    )
    oversized_file = RepositoryFile(
        id=file_id,
        repository_id=repo_id,
        path="huge.json",
        language="json",
        size_bytes=MAX_FILE_SIZE_BYTES + 100,
    )

    # 1. Unscoped retrieval: file not found
    mock_none = MagicMock()
    mock_none.scalar_one_or_none.return_value = None
    session.execute = AsyncMock(return_value=mock_none)
    with pytest.raises(HTTPException) as exc:
        await get_repository_file_content(session, file_id, repository_id=None)
    assert exc.value.status_code == 404

    # 2. Unscoped retrieval: owning repo not found
    r_file = MagicMock()
    r_file.scalar_one_or_none.return_value = oversized_file
    r_none = MagicMock()
    r_none.scalar_one_or_none.return_value = None
    session.execute = AsyncMock(side_effect=[r_file, r_none])
    with pytest.raises(HTTPException) as exc:
        await get_repository_file_content(session, file_id, repository_id=None)
    assert exc.value.status_code == 404
    assert "Owning repository not found" in exc.value.detail

    # 3. Size validation rejects oversized file
    r_repo = MagicMock()
    r_repo.scalar_one_or_none.return_value = repo
    session.execute = AsyncMock(side_effect=[r_file, r_repo])
    with pytest.raises(HTTPException) as exc:
        await get_repository_file_content(session, file_id, repository_id=None)
    assert exc.value.status_code == 413

    # 4. Unscoped retrieval: successful fetch with fallback repo
    normal_file = RepositoryFile(
        id=file_id,
        repository_id=repo_id,
        path="main.py",
        language="python",
        size_bytes=100,
    )
    gitlab_repo = Repository(
        id=repo_id,
        name="gitlab-repo",
        url="https://gitlab.com/org/gitlab-repo.git",
        commit_sha="b" * 40,
    )
    r_normal = MagicMock()
    r_normal.scalar_one_or_none.return_value = normal_file
    r_gl = MagicMock()
    r_gl.scalar_one_or_none.return_value = gitlab_repo

    session.execute = AsyncMock(side_effect=[r_normal, r_gl])
    with patch(
        "app.services.source_code.fetch_fallback_file_content",
        return_value="print('hello gitlab')",
    ):
        result = await get_repository_file_content(session, file_id, repository_id=None)
        assert result.content == "print('hello gitlab')"
        assert result.path == "main.py"

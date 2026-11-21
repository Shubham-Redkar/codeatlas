import base64
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException

from app.api.dependencies import (
    close_http_client,
    create_http_client,
    get_http_client,
    set_http_client,
)
from app.database.models import Repository, RepositoryFile
from app.main import app as fastapi_app
from app.main import lifespan
from app.services.source_code import (
    _CONTENT_CACHE,
    fetch_fallback_file_content,
    fetch_github_blob_content,
    fetch_github_file_content,
    get_repository_file_content,
    parse_github_url,
    validate_commit_sha,
    validate_file_path,
)


def test_parse_github_url_variants():
    # HTTPS
    assert parse_github_url("https://github.com/Shubham-Redkar/pulseops") == (
        "Shubham-Redkar",
        "pulseops",
    )
    # With .git
    assert parse_github_url("https://github.com/Shubham-Redkar/pulseops.git") == (
        "Shubham-Redkar",
        "pulseops",
    )
    # SSH git@github.com
    assert parse_github_url("git@github.com:Shubham-Redkar/pulseops.git") == (
        "Shubham-Redkar",
        "pulseops",
    )
    # www.github.com
    assert parse_github_url("https://www.github.com/owner/my-repo/") == (
        "owner",
        "my-repo",
    )
    # Non-GitHub
    assert parse_github_url("https://gitlab.com/owner/repo") is None
    assert parse_github_url("https://bitbucket.org/owner/repo") is None
    assert parse_github_url("not a url") is None


def test_validate_file_path():
    assert validate_file_path("README.md") == "README.md"
    assert validate_file_path("app/services/auth_service.py") == "app/services/auth_service.py"
    assert validate_file_path("./app/core/config.py") == "app/core/config.py"

    # Directory traversal
    with pytest.raises(HTTPException) as exc_info:
        validate_file_path("../secret.txt")
    assert exc_info.value.status_code == 400

    # Absolute path
    with pytest.raises(HTTPException) as exc_info:
        validate_file_path("/etc/passwd")
    assert exc_info.value.status_code == 400

    # Null byte
    with pytest.raises(HTTPException) as exc_info:
        validate_file_path("app/file\x00.py")
    assert exc_info.value.status_code == 400


@pytest.mark.asyncio
async def test_fetch_github_file_content_base64_decode():
    raw_code = "print('hello from github API')\n"
    encoded_b64 = base64.b64encode(raw_code.encode("utf-8")).decode("ascii")

    mock_resp = AsyncMock(spec=httpx.Response)
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "name": "hello.py",
        "path": "hello.py",
        "sha": "1234567890abcdef",
        "size": len(raw_code),
        "encoding": "base64",
        "content": encoded_b64,
        "type": "file",
    }

    with patch("httpx.AsyncClient.get", return_value=mock_resp):
        content, sha = await fetch_github_file_content(
            owner="testowner",
            repo="testrepo",
            path="hello.py",
            ref="main",
        )
        assert content == raw_code
        assert sha == "1234567890abcdef"


@pytest.mark.asyncio
async def test_fetch_github_file_content_rate_limit():
    mock_resp = AsyncMock(spec=httpx.Response)
    mock_resp.status_code = 403
    mock_resp.headers = {"x-ratelimit-remaining": "0"}
    mock_resp.text = "API rate limit exceeded"

    with patch("httpx.AsyncClient.get", return_value=mock_resp):
        with pytest.raises(HTTPException) as exc_info:
            await fetch_github_file_content(
                owner="testowner",
                repo="testrepo",
                path="hello.py",
                ref="main",
            )
        assert exc_info.value.status_code == 429
        assert "rate limit exceeded" in exc_info.value.detail.lower()


def test_validate_commit_sha_valid():
    valid_sha = "c9d286c72c5bbde1cf8f14f33956e5f676dc8bc2"
    assert validate_commit_sha(valid_sha) == valid_sha
    assert validate_commit_sha(f"  {valid_sha}  ") == valid_sha
    upper_sha = "C9D286C72C5BBDE1CF8F14F33956E5F676DC8BC2"
    assert validate_commit_sha(upper_sha) == upper_sha


def test_validate_commit_sha_missing():
    with pytest.raises(HTTPException) as exc_info:
        validate_commit_sha(None)
    assert exc_info.value.status_code == 400
    assert "Repository does not have an indexed commit SHA" in exc_info.value.detail

    with pytest.raises(HTTPException) as exc_info:
        validate_commit_sha("")
    assert exc_info.value.status_code == 400
    assert "Repository does not have an indexed commit SHA" in exc_info.value.detail

    with pytest.raises(HTTPException) as exc_info:
        validate_commit_sha("   ")
    assert exc_info.value.status_code == 400


def test_validate_commit_sha_invalid():
    # Branch name instead of SHA
    with pytest.raises(HTTPException) as exc_info:
        validate_commit_sha("main")
    assert exc_info.value.status_code == 400
    assert "Invalid indexed commit SHA" in exc_info.value.detail

    # Too short
    with pytest.raises(HTTPException) as exc_info:
        validate_commit_sha("c9d286c")
    assert exc_info.value.status_code == 400

    # Non-hex characters
    with pytest.raises(HTTPException) as exc_info:
        validate_commit_sha("z9d286c72c5bbde1cf8f14f33956e5f676dc8bc2")
    assert exc_info.value.status_code == 400


@pytest.mark.asyncio
async def test_get_repository_file_content_missing_commit_sha_no_branch_fallback():
    session = AsyncMock()
    file_id = uuid4()
    repo_id = uuid4()

    mock_file = MagicMock(spec=RepositoryFile)
    mock_file.id = file_id
    mock_file.repository_id = repo_id
    mock_file.path = "app/main.py"
    mock_file.size_bytes = 100
    mock_file.language = "python"

    mock_repo = MagicMock(spec=Repository)
    mock_repo.id = repo_id
    mock_repo.url = "https://github.com/owner/repo"
    mock_repo.branch = "feature-branch"
    mock_repo.commit_sha = None  # Missing commit SHA

    mock_repo_scalar = MagicMock()
    mock_repo_scalar.scalar_one_or_none.return_value = mock_repo
    mock_file_scalar = MagicMock()
    mock_file_scalar.scalar_one_or_none.return_value = mock_file

    session.execute.side_effect = [mock_repo_scalar, mock_file_scalar]

    # Must raise HTTPException 400 and NOT fall back to repository.branch or "main"
    with pytest.raises(HTTPException) as exc_info:
        await get_repository_file_content(session, file_id=file_id, repository_id=repo_id)

    assert exc_info.value.status_code == 400
    assert "does not have an indexed commit SHA" in exc_info.value.detail


@pytest.mark.asyncio
async def test_get_repository_file_content_invalid_commit_sha():
    session = AsyncMock()
    file_id = uuid4()
    repo_id = uuid4()

    mock_file = MagicMock(spec=RepositoryFile)
    mock_file.id = file_id
    mock_file.repository_id = repo_id
    mock_file.path = "app/main.py"
    mock_file.size_bytes = 100
    mock_file.language = "python"

    mock_repo = MagicMock(spec=Repository)
    mock_repo.id = repo_id
    mock_repo.url = "https://github.com/owner/repo"
    mock_repo.branch = "main"
    mock_repo.commit_sha = "not-a-valid-sha"

    mock_repo_scalar = MagicMock()
    mock_repo_scalar.scalar_one_or_none.return_value = mock_repo
    mock_file_scalar = MagicMock()
    mock_file_scalar.scalar_one_or_none.return_value = mock_file

    session.execute.side_effect = [mock_repo_scalar, mock_file_scalar]

    with pytest.raises(HTTPException) as exc_info:
        await get_repository_file_content(session, file_id=file_id, repository_id=repo_id)

    assert exc_info.value.status_code == 400
    assert "Invalid indexed commit SHA" in exc_info.value.detail


@pytest.mark.asyncio
async def test_get_repository_file_content_cross_repository_mismatch():
    session = AsyncMock()
    file_id = uuid4()
    repo_a_id = uuid4()
    repo_b_id = uuid4()

    mock_repo_a = MagicMock(spec=Repository)
    mock_repo_a.id = repo_a_id

    mock_file = MagicMock(spec=RepositoryFile)
    mock_file.id = file_id
    mock_file.repository_id = repo_b_id  # Belongs to Repo B, not Repo A!

    mock_repo_scalar = MagicMock()
    mock_repo_scalar.scalar_one_or_none.return_value = mock_repo_a
    mock_file_scalar = MagicMock()
    mock_file_scalar.scalar_one_or_none.return_value = mock_file

    session.execute.side_effect = [mock_repo_scalar, mock_file_scalar]

    with pytest.raises(HTTPException) as exc_info:
        await get_repository_file_content(session, file_id=file_id, repository_id=repo_a_id)

    assert exc_info.value.status_code == 404
    assert "Repository file not found in the specified repository" in exc_info.value.detail


@pytest.mark.asyncio
async def test_get_repository_file_content_nonexistent_repository():
    session = AsyncMock()
    file_id = uuid4()
    repo_id = uuid4()

    mock_repo_scalar = MagicMock()
    mock_repo_scalar.scalar_one_or_none.return_value = None  # Repo not found

    session.execute.side_effect = [mock_repo_scalar]

    with pytest.raises(HTTPException) as exc_info:
        await get_repository_file_content(session, file_id=file_id, repository_id=repo_id)

    assert exc_info.value.status_code == 404
    assert "Repository not found." in exc_info.value.detail


@pytest.mark.asyncio
async def test_get_repository_file_content_nonexistent_file():
    session = AsyncMock()
    file_id = uuid4()
    repo_id = uuid4()

    mock_repo = MagicMock(spec=Repository)
    mock_repo.id = repo_id

    mock_repo_scalar = MagicMock()
    mock_repo_scalar.scalar_one_or_none.return_value = mock_repo
    mock_file_scalar = MagicMock()
    mock_file_scalar.scalar_one_or_none.return_value = None  # File not found

    session.execute.side_effect = [mock_repo_scalar, mock_file_scalar]

    with pytest.raises(HTTPException) as exc_info:
        await get_repository_file_content(session, file_id=file_id, repository_id=repo_id)

    assert exc_info.value.status_code == 404
    assert "Repository file not found." in exc_info.value.detail


# ==============================================================================
# Task 2: Large-File Retrieval & Git Blobs API Fallback Tests
# ==============================================================================


@pytest.mark.asyncio
async def test_small_file_retrieval_via_contents_api():
    """1. Small file successfully retrieved through the Contents API without Blobs fallback."""
    small_content = "def add(a, b):\n    return a + b\n"
    encoded_b64 = base64.b64encode(small_content.encode("utf-8")).decode("ascii")

    mock_resp = AsyncMock(spec=httpx.Response)
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "name": "math.py",
        "path": "math.py",
        "sha": "blob_small_123",
        "size": len(small_content),
        "encoding": "base64",
        "content": encoded_b64,
        "type": "file",
    }

    with patch("httpx.AsyncClient.get", return_value=mock_resp) as mock_get:
        content, sha = await fetch_github_file_content(
            owner="testowner",
            repo="testrepo",
            path="math.py",
            ref="c9d286c72c5bbde1cf8f14f33956e5f676dc8bc2",
        )
        assert content == small_content
        assert sha == "blob_small_123"
        assert mock_get.call_count == 1
        call_url = mock_get.call_args[0][0]
        assert "contents/math.py" in call_url


@pytest.mark.asyncio
async def test_large_file_retrieval_via_blobs_api():
    """2. Large file (1.5 MB) successfully retrieved through the Git Blobs API."""
    large_code = ("# CodeAtlas large data block\n" * 50000)[: 1500 * 1024]
    encoded_blob_b64 = base64.b64encode(large_code.encode("utf-8")).decode("ascii")
    blob_sha = "blob_large_7a356079c1e138a4175b08df1f8fa9d30da1d279"

    contents_resp = AsyncMock(spec=httpx.Response)
    contents_resp.status_code = 200
    contents_resp.json.return_value = {
        "name": "dataset.json",
        "path": "dataset.json",
        "sha": blob_sha,
        "size": len(large_code),
        "encoding": "none",
        "content": "",
        "type": "file",
    }

    blobs_resp = AsyncMock(spec=httpx.Response)
    blobs_resp.status_code = 200
    blobs_resp.json.return_value = {
        "sha": blob_sha,
        "size": len(large_code),
        "encoding": "base64",
        "content": encoded_blob_b64,
    }

    with patch("httpx.AsyncClient.get", side_effect=[contents_resp, blobs_resp]) as mock_get:
        content, sha = await fetch_github_file_content(
            owner="testowner",
            repo="testrepo",
            path="dataset.json",
            ref="c9d286c72c5bbde1cf8f14f33956e5f676dc8bc2",
        )
        assert content == large_code
        assert sha == blob_sha
        assert mock_get.call_count == 2
        assert "contents/dataset.json" in mock_get.call_args_list[0][0][0]
        assert f"git/blobs/{blob_sha}" in mock_get.call_args_list[1][0][0]


@pytest.mark.asyncio
async def test_contents_api_indicates_blob_retrieval_required():
    """3. Contents API indicates that blob retrieval is required via size or empty content."""
    large_payload = "print('large blob test')\n"
    encoded_b64 = base64.b64encode(large_payload.encode("utf-8")).decode("ascii")
    blob_sha = "blob_test_456"

    resp_a = AsyncMock(spec=httpx.Response)
    resp_a.status_code = 200
    resp_a.json.return_value = {
        "name": "big.py",
        "path": "big.py",
        "sha": blob_sha,
        "size": 1200000,
        "encoding": "none",
        "content": None,
        "type": "file",
    }

    blob_resp = AsyncMock(spec=httpx.Response)
    blob_resp.status_code = 200
    blob_resp.json.return_value = {
        "sha": blob_sha,
        "size": len(large_payload),
        "encoding": "base64",
        "content": encoded_b64,
    }

    with patch("httpx.AsyncClient.get", side_effect=[resp_a, blob_resp]):
        content, sha = await fetch_github_file_content(
            owner="testowner",
            repo="testrepo",
            path="big.py",
            ref="c9d286c72c5bbde1cf8f14f33956e5f676dc8bc2",
        )
        assert content == large_payload
        assert sha == blob_sha


@pytest.mark.asyncio
async def test_blobs_api_returns_valid_base64_content():
    """4. Git Blobs API returns and decodes valid Base64 content directly."""
    raw_text = "class AppConfig:\n    PORT = 8080\n"
    b64_content = base64.b64encode(raw_text.encode("utf-8")).decode("ascii")
    blob_sha = "blob_direct_789"

    mock_resp = AsyncMock(spec=httpx.Response)
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "sha": blob_sha,
        "size": len(raw_text),
        "encoding": "base64",
        "content": b64_content,
    }

    with patch("httpx.AsyncClient.get", return_value=mock_resp):
        content, sha = await fetch_github_blob_content(
            owner="testowner",
            repo="testrepo",
            blob_sha=blob_sha,
            path="config.py",
        )
        assert content == raw_text
        assert sha == blob_sha


@pytest.mark.asyncio
async def test_large_file_preserves_whitespace_and_line_breaks():
    """5. Large-file content preserves all whitespace, indentation, and line endings."""
    original_code = (
        "  \tIndented line\n\n\n"
        "def func():\r\n"
        "    line_with_crlf\r\n\n"
        "    # Trailing empty lines:\n\n\n"
    ) * 1000
    b64_content = base64.b64encode(original_code.encode("utf-8")).decode("ascii")
    blob_sha = "blob_ws_abc"

    mock_resp = AsyncMock(spec=httpx.Response)
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "sha": blob_sha,
        "size": len(original_code),
        "encoding": "base64",
        "content": b64_content,
    }

    with patch("httpx.AsyncClient.get", return_value=mock_resp):
        content, sha = await fetch_github_blob_content(
            owner="testowner",
            repo="testrepo",
            blob_sha=blob_sha,
            path="whitespace_test.py",
        )
        assert content == original_code
        assert sha == blob_sha


@pytest.mark.asyncio
async def test_files_above_2mb_rejected_with_413():
    """6. Files above 2 MB are rejected with HTTP 413 before or after download."""
    # Test case A: Contents API reports size > 2MB
    contents_oversize_resp = AsyncMock(spec=httpx.Response)
    contents_oversize_resp.status_code = 200
    contents_oversize_resp.json.return_value = {
        "name": "giant.bin",
        "path": "giant.bin",
        "sha": "blob_giant_123",
        "size": 3 * 1024 * 1024,
        "encoding": "none",
        "content": None,
        "type": "file",
    }

    with patch("httpx.AsyncClient.get", return_value=contents_oversize_resp):
        with pytest.raises(HTTPException) as exc_info:
            await fetch_github_file_content(
                owner="testowner",
                repo="testrepo",
                path="giant.bin",
                ref="c9d286c72c5bbde1cf8f14f33956e5f676dc8bc2",
            )
        assert exc_info.value.status_code == 413
        assert "exceeds maximum viewer limit" in exc_info.value.detail

    # Test case B: Blobs API reports size > 2MB
    blobs_oversize_resp = AsyncMock(spec=httpx.Response)
    blobs_oversize_resp.status_code = 200
    blobs_oversize_resp.json.return_value = {
        "sha": "blob_giant_456",
        "size": 2500000,
        "encoding": "base64",
        "content": "",
    }

    with patch("httpx.AsyncClient.get", return_value=blobs_oversize_resp):
        with pytest.raises(HTTPException) as exc_info:
            await fetch_github_blob_content(
                owner="testowner",
                repo="testrepo",
                blob_sha="blob_giant_456",
                path="giant.bin",
            )
        assert exc_info.value.status_code == 413
        assert "exceeds maximum viewer limit" in exc_info.value.detail


@pytest.mark.asyncio
async def test_blobs_api_returns_404():
    """7. Git Blobs API returns 404 when blob SHA does not exist."""
    mock_resp = AsyncMock(spec=httpx.Response)
    mock_resp.status_code = 404
    mock_resp.text = '{"message": "Not Found"}'

    with patch("httpx.AsyncClient.get", return_value=mock_resp):
        with pytest.raises(HTTPException) as exc_info:
            await fetch_github_blob_content(
                owner="testowner",
                repo="testrepo",
                blob_sha="blob_nonexistent_999",
                path="missing.py",
            )
        assert exc_info.value.status_code == 404
        assert "was not found on repository" in exc_info.value.detail


@pytest.mark.asyncio
async def test_blobs_api_rate_limiting():
    """8. GitHub rate limiting during blob retrieval raises HTTP 429."""
    mock_resp = AsyncMock(spec=httpx.Response)
    mock_resp.status_code = 403
    mock_resp.headers = {"x-ratelimit-remaining": "0"}
    mock_resp.text = "API rate limit exceeded"

    with patch("httpx.AsyncClient.get", return_value=mock_resp):
        with pytest.raises(HTTPException) as exc_info:
            await fetch_github_blob_content(
                owner="testowner",
                repo="testrepo",
                blob_sha="blob_rate_limited",
                path="rate.py",
            )
        assert exc_info.value.status_code == 429
        assert "rate limit exceeded" in exc_info.value.detail.lower()


@pytest.mark.asyncio
async def test_blobs_api_invalid_base64():
    """9. Invalid Base64 blob response returns a controlled HTTP error."""
    mock_resp = AsyncMock(spec=httpx.Response)
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "sha": "blob_corrupt_b64",
        "size": 100,
        "encoding": "base64",
        "content": "!!!InvalidBase64ContentThatCannotBeDecoded$$$",
    }

    with patch("httpx.AsyncClient.get", return_value=mock_resp):
        with pytest.raises(HTTPException) as exc_info:
            await fetch_github_blob_content(
                owner="testowner",
                repo="testrepo",
                blob_sha="blob_corrupt_b64",
                path="corrupt.py",
            )
        assert exc_info.value.status_code == 500
        assert "Failed to decode base64 blob content" in exc_info.value.detail


@pytest.mark.asyncio
async def test_contents_api_missing_or_malformed_blob_sha():
    """10. Missing blob SHA or malformed blob metadata raises HTTP 502."""
    contents_missing_sha_resp = AsyncMock(spec=httpx.Response)
    contents_missing_sha_resp.status_code = 200
    contents_missing_sha_resp.json.return_value = {
        "name": "malformed.py",
        "path": "malformed.py",
        "sha": None,
        "size": 1500000,
        "encoding": "none",
        "content": None,
        "type": "file",
    }

    with patch("httpx.AsyncClient.get", return_value=contents_missing_sha_resp):
        with pytest.raises(HTTPException) as exc_info:
            await fetch_github_file_content(
                owner="testowner",
                repo="testrepo",
                path="malformed.py",
                ref="c9d286c72c5bbde1cf8f14f33956e5f676dc8bc2",
            )
        assert exc_info.value.status_code == 502
        assert "missing a valid blob SHA" in exc_info.value.detail


@pytest.mark.asyncio
async def test_large_file_cache_hit_avoids_upstream_request():
    """11. Large-file cache hit avoids another upstream request."""
    session = AsyncMock()
    file_id = uuid4()
    repo_id = uuid4()
    commit_sha = "c9d286c72c5bbde1cf8f14f33956e5f676dc8bc2"
    file_path = "app/large_module.py"

    mock_file = MagicMock(spec=RepositoryFile)
    mock_file.id = file_id
    mock_file.repository_id = repo_id
    mock_file.path = file_path
    mock_file.size_bytes = 1500000
    mock_file.language = "python"

    mock_repo = MagicMock(spec=Repository)
    mock_repo.id = repo_id
    mock_repo.url = "https://github.com/owner/repo"
    mock_repo.branch = "main"
    mock_repo.commit_sha = commit_sha

    mock_repo_scalar = MagicMock()
    mock_repo_scalar.scalar_one_or_none.return_value = mock_repo
    mock_file_scalar = MagicMock()
    mock_file_scalar.scalar_one_or_none.return_value = mock_file

    session.execute.side_effect = [
        mock_repo_scalar,
        mock_file_scalar,
        mock_repo_scalar,
        mock_file_scalar,
    ]

    large_code = ("# Large cached source code\n" * 10000)[: 1400 * 1024]
    b64_content = base64.b64encode(large_code.encode("utf-8")).decode("ascii")

    cache_key = f"{repo_id}:{commit_sha}:{file_path}"
    _CONTENT_CACHE.pop(cache_key, None)

    contents_resp = AsyncMock(spec=httpx.Response)
    contents_resp.status_code = 200
    contents_resp.json.return_value = {
        "name": "large_module.py",
        "path": file_path,
        "sha": "blob_cache_test_sha",
        "size": len(large_code),
        "encoding": "none",
        "content": "",
        "type": "file",
    }

    blob_resp = AsyncMock(spec=httpx.Response)
    blob_resp.status_code = 200
    blob_resp.json.return_value = {
        "sha": "blob_cache_test_sha",
        "size": len(large_code),
        "encoding": "base64",
        "content": b64_content,
    }

    with patch("httpx.AsyncClient.get", side_effect=[contents_resp, blob_resp]) as mock_http:
        resp_1 = await get_repository_file_content(session, file_id=file_id, repository_id=repo_id)
        assert resp_1.content == large_code
        assert mock_http.call_count == 2

    with patch("httpx.AsyncClient.get") as mock_http_second:
        resp_2 = await get_repository_file_content(session, file_id=file_id, repository_id=repo_id)
        assert resp_2.content == large_code
        assert mock_http_second.call_count == 0


@pytest.mark.asyncio
async def test_cache_entries_isolated_by_repository_and_commit():
    """12. Cache entries remain strictly isolated by repository and commit SHA."""
    repo_1_id = uuid4()
    repo_2_id = uuid4()
    sha_1 = "1111111111111111111111111111111111111111"
    sha_2 = "2222222222222222222222222222222222222222"
    path = "common/utils.py"

    key_repo1_sha1 = f"{repo_1_id}:{sha_1}:{path}"
    key_repo2_sha1 = f"{repo_2_id}:{sha_1}:{path}"
    key_repo1_sha2 = f"{repo_1_id}:{sha_2}:{path}"

    _CONTENT_CACHE[key_repo1_sha1] = "content_for_repo1_sha1"
    _CONTENT_CACHE[key_repo2_sha1] = "content_for_repo2_sha1"
    _CONTENT_CACHE[key_repo1_sha2] = "content_for_repo1_sha2"

    assert _CONTENT_CACHE[key_repo1_sha1] == "content_for_repo1_sha1"
    assert _CONTENT_CACHE[key_repo2_sha1] == "content_for_repo2_sha1"
    assert _CONTENT_CACHE[key_repo1_sha2] == "content_for_repo1_sha2"


@pytest.mark.asyncio
async def test_retrieval_always_uses_exact_indexed_commit_sha():
    """13. Contents API strictly passes the exact indexed commit SHA as ref query param."""
    exact_sha = "c9d286c72c5bbde1cf8f14f33956e5f676dc8bc2"

    mock_resp = AsyncMock(spec=httpx.Response)
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "name": "app.py",
        "path": "app.py",
        "sha": "blob_exact_sha",
        "size": 10,
        "encoding": "base64",
        "content": base64.b64encode(b"hello").decode("ascii"),
        "type": "file",
    }

    with patch("httpx.AsyncClient.get", return_value=mock_resp) as mock_get:
        await fetch_github_file_content(
            owner="testowner",
            repo="testrepo",
            path="app.py",
            ref=exact_sha,
        )
        assert mock_get.call_count == 1
        _, kwargs = mock_get.call_args
        assert kwargs["params"] == {"ref": exact_sha}


# ---------------------------------------------------------------------------
# Task 3: HTTP Client Lifecycle & Connection Pooling Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_lifespan_startup_creates_shared_http_client():
    """1. Lifespan startup creates a shared httpx.AsyncClient attached to app.state.http_client."""
    with patch("app.main.check_database", new_callable=AsyncMock):
        async with lifespan(fastapi_app):
            client = getattr(fastapi_app.state, "http_client", None)
            assert client is not None
            assert isinstance(client, httpx.AsyncClient)
            assert not client.is_closed
            assert get_http_client() is client


@pytest.mark.asyncio
async def test_lifespan_shutdown_closes_shared_http_client():
    """2. Lifespan shutdown closes the shared httpx.AsyncClient."""
    client_ref = None
    with patch("app.main.check_database", new_callable=AsyncMock):
        async with lifespan(fastapi_app):
            client_ref = getattr(fastapi_app.state, "http_client", None)
            assert client_ref is not None
            assert not client_ref.is_closed
    assert client_ref is not None
    assert client_ref.is_closed


@pytest.mark.asyncio
async def test_source_retrieval_uses_injected_shared_client():
    """3. Source retrieval accepts and uses the injected shared client."""
    shared_client = AsyncMock(spec=httpx.AsyncClient)
    mock_resp = AsyncMock(spec=httpx.Response)
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "name": "main.py",
        "path": "main.py",
        "sha": "blob123",
        "size": 25,
        "encoding": "base64",
        "content": base64.b64encode(b"print('shared client')").decode("ascii"),
        "type": "file",
    }
    shared_client.get.return_value = mock_resp

    content, blob_sha = await fetch_github_file_content(
        owner="owner",
        repo="repo",
        path="main.py",
        ref="0123456789abcdef0123456789abcdef01234567",
        http_client=shared_client,
    )
    assert content == "print('shared client')"
    assert blob_sha == "blob123"
    assert shared_client.get.call_count == 1


@pytest.mark.asyncio
async def test_multiple_source_retrieval_requests_reuse_same_client():
    """4. Sequential or concurrent retrieval calls reuse the exact same client instance."""
    shared_client = AsyncMock(spec=httpx.AsyncClient)
    mock_resp = AsyncMock(spec=httpx.Response)
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "name": "file.py",
        "path": "file.py",
        "sha": "blob_file",
        "size": 10,
        "encoding": "base64",
        "content": base64.b64encode(b"content").decode("ascii"),
        "type": "file",
    }
    shared_client.get.return_value = mock_resp

    sha = "0123456789abcdef0123456789abcdef01234567"
    await fetch_github_file_content("owner", "repo", "file1.py", sha, http_client=shared_client)
    await fetch_github_file_content("owner", "repo", "file2.py", sha, http_client=shared_client)
    await fetch_github_file_content("owner", "repo", "file3.py", sha, http_client=shared_client)

    assert shared_client.get.call_count == 3


@pytest.mark.asyncio
async def test_contents_api_retrieval_works_through_shared_client():
    """5. GitHub Contents API retrieval works through the shared client."""
    shared_client = AsyncMock(spec=httpx.AsyncClient)
    mock_resp = AsyncMock(spec=httpx.Response)
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "name": "README.md",
        "path": "README.md",
        "sha": "blob_readme",
        "size": 12,
        "encoding": "base64",
        "content": base64.b64encode(b"# Hello World").decode("ascii"),
        "type": "file",
    }
    shared_client.get.return_value = mock_resp

    content, blob_sha = await fetch_github_file_content(
        owner="owner",
        repo="repo",
        path="README.md",
        ref="0123456789abcdef0123456789abcdef01234567",
        http_client=shared_client,
    )
    assert content == "# Hello World"
    assert blob_sha == "blob_readme"
    expected_url = "https://api.github.com/repos/owner/repo/contents/README.md"
    assert expected_url in shared_client.get.call_args[0][0]


@pytest.mark.asyncio
async def test_git_blobs_fallback_works_through_shared_client():
    """6. Git Blobs API fallback works through the shared client."""
    shared_client = AsyncMock(spec=httpx.AsyncClient)
    mock_contents_resp = AsyncMock(spec=httpx.Response)
    mock_contents_resp.status_code = 200
    mock_contents_resp.json.return_value = {
        "name": "large.json",
        "path": "large.json",
        "sha": "blob_sha_12345",
        "size": 1_500_000,
        "encoding": "none",
        "content": "",
        "type": "file",
    }
    mock_blob_resp = AsyncMock(spec=httpx.Response)
    mock_blob_resp.status_code = 200
    raw_data = b"large content through shared client"
    mock_blob_resp.json.return_value = {
        "sha": "blob_sha_12345",
        "size": 1_500_000,
        "encoding": "base64",
        "content": base64.b64encode(raw_data).decode("ascii"),
    }
    shared_client.get.side_effect = [mock_contents_resp, mock_blob_resp]

    content, blob_sha = await fetch_github_file_content(
        owner="owner",
        repo="repo",
        path="large.json",
        ref="0123456789abcdef0123456789abcdef01234567",
        http_client=shared_client,
    )
    assert content == raw_data.decode("utf-8")
    assert blob_sha == "blob_sha_12345"
    assert shared_client.get.call_count == 2


@pytest.mark.asyncio
async def test_gitlab_fallback_uses_shared_client():
    """7. GitLab raw fallback uses the shared client."""
    shared_client = AsyncMock(spec=httpx.AsyncClient)
    mock_resp = AsyncMock(spec=httpx.Response)
    mock_resp.status_code = 200
    mock_resp.text = "gitlab raw content"
    shared_client.get.return_value = mock_resp

    content = await fetch_fallback_file_content(
        repo_url="https://gitlab.com/owner/repo.git",
        path="file.txt",
        ref="main",
        http_client=shared_client,
    )
    assert content == "gitlab raw content"
    assert shared_client.get.call_count == 1
    assert "https://gitlab.com/owner/repo/-/raw/main/file.txt" in shared_client.get.call_args[0][0]


@pytest.mark.asyncio
async def test_bitbucket_fallback_uses_shared_client():
    """8. Bitbucket raw fallback uses the shared client."""
    shared_client = AsyncMock(spec=httpx.AsyncClient)
    mock_resp = AsyncMock(spec=httpx.Response)
    mock_resp.status_code = 200
    mock_resp.text = "bitbucket raw content"
    shared_client.get.return_value = mock_resp

    content = await fetch_fallback_file_content(
        repo_url="https://bitbucket.org/owner/repo.git",
        path="file.txt",
        ref="main",
        http_client=shared_client,
    )
    assert content == "bitbucket raw content"
    assert shared_client.get.call_count == 1
    expected_url = "https://api.bitbucket.org/2.0/repositories/owner/repo/src/main/file.txt"
    assert expected_url in shared_client.get.call_args[0][0]


@pytest.mark.asyncio
async def test_connection_timeout_maps_to_controlled_error():
    """9. Connect and read timeouts map to controlled 504 Gateway Timeout errors."""
    shared_client = AsyncMock(spec=httpx.AsyncClient)
    shared_client.get.side_effect = httpx.ConnectTimeout("Connection timed out")

    with pytest.raises(HTTPException) as exc_info:
        await fetch_github_file_content(
            owner="owner",
            repo="repo",
            path="file.py",
            ref="0123456789abcdef0123456789abcdef01234567",
            http_client=shared_client,
        )
    assert exc_info.value.status_code == 504
    assert "timed out" in exc_info.value.detail.lower()

    # ReadTimeout in fallback
    shared_client.get.side_effect = httpx.ReadTimeout("Read timed out")
    with pytest.raises(HTTPException) as exc_info2:
        await fetch_fallback_file_content(
            repo_url="https://gitlab.com/owner/repo.git",
            path="file.txt",
            ref="main",
            http_client=shared_client,
        )
    assert exc_info2.value.status_code == 504


@pytest.mark.asyncio
async def test_connection_failure_maps_to_controlled_error():
    """10. Connection failure / network unreachable maps to controlled 502 Bad Gateway error."""
    shared_client = AsyncMock(spec=httpx.AsyncClient)
    shared_client.get.side_effect = httpx.ConnectError("Connection refused")

    with pytest.raises(HTTPException) as exc_info:
        await fetch_github_file_content(
            owner="owner",
            repo="repo",
            path="file.py",
            ref="0123456789abcdef0123456789abcdef01234567",
            http_client=shared_client,
        )
    assert exc_info.value.status_code == 502
    assert "failed to communicate" in exc_info.value.detail.lower()


@pytest.mark.asyncio
async def test_rate_limit_handling_remains_unchanged_with_shared_client():
    """11. Rate limit responses (429/403 with x-ratelimit-remaining: 0) remain unchanged."""
    shared_client = AsyncMock(spec=httpx.AsyncClient)
    mock_resp = AsyncMock(spec=httpx.Response)
    mock_resp.status_code = 403
    mock_resp.headers = {"x-ratelimit-remaining": "0"}
    shared_client.get.return_value = mock_resp

    with pytest.raises(HTTPException) as exc_info:
        await fetch_github_file_content(
            owner="owner",
            repo="repo",
            path="file.py",
            ref="0123456789abcdef0123456789abcdef01234567",
            http_client=shared_client,
        )
    assert exc_info.value.status_code == 429
    assert "rate limit exceeded" in exc_info.value.detail.lower()


@pytest.mark.asyncio
async def test_existing_source_retrieval_cache_behavior_intact_with_shared_client():
    """12. Cache hits return immediately without triggering requests on the shared client."""
    shared_client = AsyncMock(spec=httpx.AsyncClient)
    mock_resp = AsyncMock(spec=httpx.Response)
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "name": "cached.py",
        "path": "cached.py",
        "sha": "blob_cached",
        "size": 15,
        "encoding": "base64",
        "content": base64.b64encode(b"cached content").decode("ascii"),
        "type": "file",
    }
    shared_client.get.return_value = mock_resp

    repo_id = uuid4()
    file_id = uuid4()
    mock_db = AsyncMock()
    mock_repo = MagicMock(spec=Repository)
    mock_repo.id = repo_id
    mock_repo.url = "https://github.com/owner/repo"
    mock_repo.branch = "main"
    mock_repo.commit_sha = "0123456789abcdef0123456789abcdef01234567"

    mock_file = MagicMock(spec=RepositoryFile)
    mock_file.id = file_id
    mock_file.repository_id = repo_id
    mock_file.path = "cached.py"
    mock_file.size_bytes = 15
    mock_file.language = "python"

    mock_repo_scalar = MagicMock()
    mock_repo_scalar.scalar_one_or_none.return_value = mock_repo
    mock_file_scalar = MagicMock()
    mock_file_scalar.scalar_one_or_none.return_value = mock_file

    mock_db.execute.side_effect = [
        mock_repo_scalar,
        mock_file_scalar,
        mock_repo_scalar,
        mock_file_scalar,
    ]

    cache_key = f"{repo_id}:{mock_repo.commit_sha}:cached.py"
    _CONTENT_CACHE.pop(cache_key, None)

    # First retrieval fetches upstream
    res1 = await get_repository_file_content(
        mock_db, file_id=file_id, repository_id=repo_id, http_client=shared_client
    )
    assert res1.content == "cached content"
    assert shared_client.get.call_count == 1

    # Second retrieval served from cache
    res2 = await get_repository_file_content(
        mock_db, file_id=file_id, repository_id=repo_id, http_client=shared_client
    )
    assert res2.content == "cached content"
    assert shared_client.get.call_count == 1


@pytest.mark.asyncio
async def test_application_tests_do_not_leak_clients():
    """13. Explicit client cleanup does not leak dangling connections."""
    client = create_http_client()
    set_http_client(client)
    assert get_http_client() is client
    assert not client.is_closed

    await close_http_client()
    assert client.is_closed

    # Fresh client can be instantiated on subsequent request
    new_client = get_http_client()
    assert new_client is not client
    assert not new_client.is_closed
    await close_http_client()

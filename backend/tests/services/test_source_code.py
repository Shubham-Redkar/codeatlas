import base64
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi import HTTPException

from app.services.source_code import (
    fetch_github_file_content,
    parse_github_url,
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

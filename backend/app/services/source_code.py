import base64
import logging
import posixpath
import re
from collections import OrderedDict
from urllib.parse import quote, urlparse
from uuid import UUID

import httpx
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..api.dependencies import get_http_client
from ..core.config import get_settings
from ..database.models import Repository, RepositoryFile
from ..schemas.repositories import RepositoryFileContentResponse

logger = logging.getLogger(__name__)

# Maximum file size viewable in editor (2MB)
MAX_FILE_SIZE_BYTES = 2 * 1024 * 1024

# In-memory LRU cache: (cache_key) -> content
_CONTENT_CACHE: OrderedDict[str, str] = OrderedDict()
MAX_CACHE_ENTRIES = 500

GIT_COMMIT_SHA_PATTERN = re.compile(r"^[0-9a-fA-F]{40}$")


def validate_commit_sha(commit_sha: str | None) -> str:
    """
    Validate that an indexed commit SHA is present and is a valid 40-character hexadecimal string.
    Ensures source retrieval strictly uses the exact indexed revision.
    """
    if not commit_sha or not commit_sha.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Repository does not have an indexed commit SHA. "
                "Exact commit SHA is required for verified source retrieval."
            ),
        )

    clean_sha = commit_sha.strip()
    if not GIT_COMMIT_SHA_PATTERN.match(clean_sha):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Invalid indexed commit SHA '{commit_sha}'. Expected 40-character hexadecimal SHA."
            ),
        )

    return clean_sha


def parse_github_url(url: str) -> tuple[str, str] | None:
    """
    Extract (owner, repo) from a GitHub URL.
    Supports https, http, git+ssh, ssh, and git@github.com:owner/repo formats.
    """
    clean_url = url.strip()

    # SSH format: git@github.com:owner/repo(.git)
    if clean_url.startswith("git@github.com:"):
        path_part = clean_url.removeprefix("git@github.com:")
        path_part = path_part.rstrip("/").removesuffix(".git")
        parts = [p for p in path_part.split("/") if p]
        if len(parts) >= 2:
            return parts[0], parts[1]
        return None

    try:
        parsed = urlparse(clean_url)
        hostname = (parsed.hostname or "").lower()
        if hostname not in ("github.com", "www.github.com"):
            return None

        path = parsed.path.strip("/")
        if path.endswith(".git"):
            path = path[:-4]

        parts = [p for p in path.split("/") if p]
        if len(parts) >= 2:
            return parts[0], parts[1]
        return None
    except Exception:
        return None


def validate_file_path(path: str) -> str:
    """
    Validate and normalize a file path to prevent directory traversal and null-byte injection.
    """
    if not path or "\x00" in path:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or empty file path.",
        )

    # Normalize posix path
    normalized = posixpath.normpath(path.strip())

    # Reject traversal attempts
    if (
        normalized.startswith("../")
        or normalized == ".."
        or normalized.startswith("/")
        or normalized == "."
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Security violation: path traversal rejected for '{path}'.",
        )

    return normalized


def _cache_get(key: str) -> str | None:
    if key in _CONTENT_CACHE:
        _CONTENT_CACHE.move_to_end(key)
        return _CONTENT_CACHE[key]
    return None


def _cache_set(key: str, content: str) -> None:
    _CONTENT_CACHE[key] = content
    _CONTENT_CACHE.move_to_end(key)
    if len(_CONTENT_CACHE) > MAX_CACHE_ENTRIES:
        _CONTENT_CACHE.popitem(last=False)


async def fetch_github_blob_content(
    owner: str,
    repo: str,
    blob_sha: str,
    path: str,
    github_token: str | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> tuple[str, str]:
    """
    Retrieve file content from GitHub Git Blobs API using blob SHA.
    GET /repos/{owner}/{repo}/git/blobs/{blob_sha}
    Returns (decoded_content, blob_sha).
    """
    if not blob_sha or not isinstance(blob_sha, str) or not blob_sha.strip():
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Invalid or missing blob SHA for file '{path}'.",
        )

    clean_blob_sha = blob_sha.strip()
    url = f"https://api.github.com/repos/{owner}/{repo}/git/blobs/{clean_blob_sha}"

    headers = {
        "User-Agent": "CodeAtlas/1.0",
        "Accept": "application/vnd.github.v3+json",
    }
    if github_token:
        headers["Authorization"] = f"Bearer {github_token}"

    client = http_client or get_http_client()
    try:
        response = await client.get(url, headers=headers)
    except httpx.TimeoutException as exc:
        logger.error("Timeout while connecting to GitHub Blobs API: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail=f"Connection timed out while contacting GitHub Blobs API: {exc}",
        ) from exc
    except httpx.RequestError as exc:
        logger.error("Network error while connecting to GitHub Blobs API: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to communicate with GitHub Blobs API: {exc}",
        ) from exc

    if response.status_code == status.HTTP_200_OK:
        try:
            data = response.json()
        except Exception as json_err:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Malformed JSON response from GitHub Blobs API: {json_err}",
            ) from json_err

        if not isinstance(data, dict):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Malformed response from GitHub Blobs API: expected JSON object.",
            )

        blob_size = data.get("size", 0)
        if isinstance(blob_size, int) and blob_size > MAX_FILE_SIZE_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"File size ({blob_size} bytes) exceeds maximum viewer limit of 2MB.",
            )

        encoding = data.get("encoding")
        raw_content = data.get("content")

        if raw_content is None or raw_content == "":
            return "", clean_blob_sha

        if encoding == "base64":
            try:
                # GitHub Base64 blob content typically contains embedded newlines \n
                decoded_bytes = base64.b64decode(raw_content)
            except Exception as decode_err:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"Failed to decode base64 blob content: {decode_err}",
                ) from decode_err

            if len(decoded_bytes) > MAX_FILE_SIZE_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    detail=(
                        f"File size ({len(decoded_bytes)} bytes) exceeds "
                        "maximum viewer limit of 2MB."
                    ),
                )

            text_content = decoded_bytes.decode("utf-8", errors="replace")
            return text_content, clean_blob_sha
        elif isinstance(raw_content, str):
            return raw_content, clean_blob_sha
        else:
            return response.text, clean_blob_sha

    elif response.status_code == status.HTTP_404_NOT_FOUND:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Git blob '{clean_blob_sha}' for file '{path}' was not found on repository.",
        )
    elif response.status_code in (status.HTTP_403_FORBIDDEN, status.HTTP_429_TOO_MANY_REQUESTS):
        rate_limit_remaining = response.headers.get("x-ratelimit-remaining")
        if rate_limit_remaining == "0" or response.status_code == 429:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    "GitHub API rate limit exceeded. "
                    "Please try again later or configure GITHUB_TOKEN."
                ),
            )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access to repository blob is forbidden by GitHub.",
        )
    else:
        raise HTTPException(
            status_code=response.status_code,
            detail=(
                f"GitHub Blobs API returned error ({response.status_code}): {response.text[:200]}"
            ),
        )


async def fetch_github_file_content(
    owner: str,
    repo: str,
    path: str,
    ref: str,
    github_token: str | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> tuple[str, str | None]:
    """
    Retrieve file content from GitHub REST API v3 using contents endpoint.
    Falls back to Git Blobs API for large files (> 1MB up to 2MB).
    Returns (decoded_content, actual_sha).
    """
    encoded_path = quote(path.lstrip("/"), safe="/")
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{encoded_path}"

    headers = {
        "User-Agent": "CodeAtlas/1.0",
        "Accept": "application/vnd.github.v3+json",
    }
    if github_token:
        headers["Authorization"] = f"Bearer {github_token}"

    client = http_client or get_http_client()
    try:
        response = await client.get(url, params={"ref": ref}, headers=headers)
    except httpx.TimeoutException as exc:
        logger.error("Timeout while connecting to GitHub API: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail=f"Connection timed out while contacting GitHub API: {exc}",
        ) from exc
    except httpx.RequestError as exc:
        logger.error("Network error while connecting to GitHub API: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to communicate with GitHub API: {exc}",
        ) from exc

    if response.status_code == status.HTTP_200_OK:
        try:
            data = response.json()
        except Exception as json_err:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Malformed JSON response from GitHub Contents API: {json_err}",
            ) from json_err

        if isinstance(data, list):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Target path '{path}' is a directory, not a source file.",
            )

        if not isinstance(data, dict):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Malformed response from GitHub Contents API: expected JSON object.",
            )

        encoding = data.get("encoding")
        raw_content = data.get("content")
        file_sha = data.get("sha")
        file_size = data.get("size", 0)

        # Enforce application size limit (2MB) before downloading or decoding
        if isinstance(file_size, int) and file_size > MAX_FILE_SIZE_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"File size ({file_size} bytes) exceeds maximum viewer limit of 2MB.",
            )

        # Check if file requires Git Blobs API retrieval:
        # 1. File size is over 1MB (Contents API limit)
        # 2. Or content is omitted/null/empty when size > 0
        # 3. Or encoding is 'none' / missing when size > 0
        is_large_file = (
            (isinstance(file_size, int) and file_size > 1024 * 1024)
            or (isinstance(file_size, int) and file_size > 0 and not raw_content)
            or (encoding in (None, "none", "") and isinstance(file_size, int) and file_size > 0)
        )

        if is_large_file:
            if not file_sha or not isinstance(file_sha, str) or not file_sha.strip():
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=(
                        f"GitHub API metadata for '{path}' is missing a valid "
                        "blob SHA required for large-file retrieval."
                    ),
                )
            return await fetch_github_blob_content(
                owner=owner,
                repo=repo,
                blob_sha=file_sha,
                path=path,
                github_token=github_token,
                http_client=client,
            )

        # Handle empty file (size 0)
        if (isinstance(file_size, int) and file_size == 0) and not raw_content:
            return "", file_sha

        # Standard Contents API response decoding (< 1MB)
        if encoding == "base64" and raw_content:
            try:
                # GitHub Base64 content often contains embedded newlines
                decoded_bytes = base64.b64decode(raw_content)
                text_content = decoded_bytes.decode("utf-8", errors="replace")
                return text_content, file_sha
            except Exception as decode_err:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"Failed to decode base64 file content: {decode_err}",
                ) from decode_err
        elif isinstance(raw_content, str):
            return raw_content, file_sha
        else:
            return response.text, file_sha

    elif response.status_code == status.HTTP_404_NOT_FOUND:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"File '{path}' was not found on repository at commit/ref '{ref}'.",
        )
    elif response.status_code in (status.HTTP_403_FORBIDDEN, status.HTTP_429_TOO_MANY_REQUESTS):
        rate_limit_remaining = response.headers.get("x-ratelimit-remaining")
        if rate_limit_remaining == "0" or response.status_code == 429:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    "GitHub API rate limit exceeded. "
                    "Please try again later or configure GITHUB_TOKEN."
                ),
            )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access to repository source files is forbidden by GitHub.",
        )
    else:
        raise HTTPException(
            status_code=response.status_code,
            detail=f"GitHub API returned error ({response.status_code}): {response.text[:200]}",
        )


async def fetch_fallback_file_content(
    repo_url: str,
    path: str,
    ref: str,
    http_client: httpx.AsyncClient | None = None,
) -> str:
    """
    Fallback retrieval strategy for repositories hosted outside GitHub (GitLab, Bitbucket, etc.).
    """
    parsed = urlparse(repo_url)
    hostname = (parsed.hostname or "").lower()
    client = http_client or get_http_client()

    if "gitlab.com" in hostname:
        clean_path = parsed.path.strip("/").removesuffix(".git")
        encoded_file_path = quote(path.lstrip("/"), safe="")
        url = f"https://gitlab.com/{clean_path}/-/raw/{ref}/{encoded_file_path}"
        try:
            res = await client.get(url, headers={"User-Agent": "CodeAtlas/1.0"})
        except httpx.TimeoutException as exc:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail=f"Connection timed out while contacting GitLab: {exc}",
            ) from exc
        except httpx.RequestError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Failed to communicate with GitLab: {exc}",
            ) from exc

        if res.status_code == 200:
            return res.text
        raise HTTPException(
            status_code=res.status_code,
            detail=f"GitLab source retrieval failed with status {res.status_code}.",
        )

    if "bitbucket.org" in hostname:
        clean_path = parsed.path.strip("/").removesuffix(".git")
        encoded_file_path = quote(path.lstrip("/"), safe="/")
        url = (
            f"https://api.bitbucket.org/2.0/repositories/{clean_path}/src/{ref}/{encoded_file_path}"
        )
        try:
            res = await client.get(url, headers={"User-Agent": "CodeAtlas/1.0"})
        except httpx.TimeoutException as exc:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail=f"Connection timed out while contacting Bitbucket: {exc}",
            ) from exc
        except httpx.RequestError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Failed to communicate with Bitbucket: {exc}",
            ) from exc

        if res.status_code == 200:
            return res.text
        raise HTTPException(
            status_code=res.status_code,
            detail=f"Bitbucket source retrieval failed with status {res.status_code}.",
        )

    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail=f"Source retrieval is not currently supported for repository host '{hostname}'.",
    )


async def get_repository_file_content(
    session: AsyncSession,
    file_id: UUID,
    repository_id: UUID | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> RepositoryFileContentResponse:
    """
    Retrieve the verified source content for an indexed repository file.
    Uses recorded commit SHA to ensure exact version consistency.
    """
    # 1. Resolve repository and file records with relationship verification
    if repository_id is not None:
        repo_result = await session.execute(
            select(Repository).where(Repository.id == repository_id)
        )
        repository = repo_result.scalar_one_or_none()
        if repository is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Repository not found.",
            )

        file_result = await session.execute(
            select(RepositoryFile).where(RepositoryFile.id == file_id)
        )
        repo_file = file_result.scalar_one_or_none()
        if repo_file is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Repository file not found.",
            )

        if repo_file.repository_id != repository_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Repository file not found in the specified repository.",
            )
    else:
        file_result = await session.execute(
            select(RepositoryFile).where(RepositoryFile.id == file_id)
        )
        repo_file = file_result.scalar_one_or_none()
        if repo_file is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Repository file not found.",
            )

        repo_result = await session.execute(
            select(Repository).where(Repository.id == repo_file.repository_id)
        )
        repository = repo_result.scalar_one_or_none()
        if repository is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Owning repository not found.",
            )

    # 5. Path & size validation
    normalized_path = validate_file_path(repo_file.path)
    if repo_file.size_bytes > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File size ({repo_file.size_bytes} bytes) exceeds maximum viewer limit of 2MB.",
        )

    # 6. Resolve exact reference (enforce exact indexed commit SHA without fallback)
    ref = validate_commit_sha(repository.commit_sha)

    # 7. Serve persisted PostgreSQL source content first (zero GitHub API calls)
    if isinstance(repo_file.content, str):
        persisted_encoding = (
            repo_file.encoding
            if isinstance(repo_file.encoding, str) and repo_file.encoding
            else "utf-8"
        )
        return RepositoryFileContentResponse(
            file_id=repo_file.id,
            repository_id=repository.id,
            path=repo_file.path,
            language=repo_file.language,
            size_bytes=repo_file.size_bytes,
            content=repo_file.content,
            encoding=persisted_encoding,
            commit_sha=ref,
        )

    # 8. Check in-memory cache for legacy rows where RepositoryFile.content is NULL
    cache_key = f"{repository.id}:{ref}:{normalized_path}"
    cached_content = _cache_get(cache_key)
    if cached_content is not None:
        return RepositoryFileContentResponse(
            file_id=repo_file.id,
            repository_id=repository.id,
            path=repo_file.path,
            language=repo_file.language,
            size_bytes=repo_file.size_bytes,
            content=cached_content,
            encoding="utf-8",
            commit_sha=ref,
        )

    # 6. Fetch from GitHub or fallback
    settings = get_settings()
    github_info = parse_github_url(repository.url)

    content: str
    if github_info is not None:
        owner, repo_name = github_info
        content, _ = await fetch_github_file_content(
            owner=owner,
            repo=repo_name,
            path=normalized_path,
            ref=ref,
            github_token=settings.github_token,
            http_client=http_client,
        )
    else:
        content = await fetch_fallback_file_content(
            repo_url=repository.url,
            path=normalized_path,
            ref=ref,
            http_client=http_client,
        )

    # 7. Store in cache
    _cache_set(cache_key, content)

    return RepositoryFileContentResponse(
        file_id=repo_file.id,
        repository_id=repository.id,
        path=repo_file.path,
        language=repo_file.language,
        size_bytes=repo_file.size_bytes,
        content=content,
        encoding="utf-8",
        commit_sha=ref,
    )

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlparse
from uuid import UUID

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import get_settings
from ..core.exceptions import GitCloneError, RepositoryLimitError
from ..database.models import Repository
from ..database.repositories import create_repository, get_repositories_for_user
from ..ingestion import FileChangeType, clone_repository, get_repository_commit_sha
from .indexing import index_repository, validate_repository_resource_limits
from .quotas import import_concurrency_guard, reserve_import_quotas


def repository_name_from_url(
    url: str,
) -> str:
    """
    Extract a repository name from a Git repository URL.
    """
    path = urlparse(url).path.rstrip("/")

    if not path:
        return "repository"

    name = Path(path).name

    if name.endswith(".git"):
        name = name[:-4]

    return name or "repository"


async def ingest_repository(
    session: AsyncSession,
    url: str,
    branch: str | None = None,
    http_client: httpx.AsyncClient | None = None,
    user_id: UUID | None = None,
) -> tuple[Repository, int]:
    """
    Clone, index, and persist a Git repository.
    """
    repository_name = repository_name_from_url(url)
    settings = get_settings()

    async with import_concurrency_guard(settings):
        if user_id is not None:
            existing_repositories = await get_repositories_for_user(
                session=session, user_id=user_id
            )
            if len(existing_repositories) >= settings.max_repositories_per_user:
                raise RepositoryLimitError(
                    f"Account repository limit reached ({settings.max_repositories_per_user} "
                    "repositories per account). Delete an existing repository first.",
                    status_code=422,
                    code="REPOSITORY_ACCOUNT_LIMIT_EXCEEDED",
                )

        # Close any implicit read transaction opened by auth dependencies before cloning
        # or starting explicit `async with session.begin():` blocks.
        if session.in_transaction() is True:
            await session.commit()

        with TemporaryDirectory(prefix="codeatlas-") as temporary_directory:
            repository_path = Path(temporary_directory) / "repository"

            await clone_repository(
                url=url,
                destination=repository_path,
                branch=branch,
            )

            chunk_count = 0
            estimated_tokens = 0
            if repository_path.exists():
                chunk_count, estimated_tokens = validate_repository_resource_limits(
                    repository_path, settings
                )

            if type(session) is AsyncSession:
                await reserve_import_quotas(
                    session,
                    user_id=user_id,
                    chunk_count=chunk_count,
                    estimated_tokens=estimated_tokens,
                    settings=settings,
                )

            actual_branch = branch or await _get_current_branch(
                repository_path,
            )

            commit_sha: str | None = None
            try:
                commit_sha = await get_repository_commit_sha(
                    repository_path,
                )
            except Exception:
                # Commit SHA extraction is non-blocking if git metadata is minimal
                commit_sha = None

            async with session.begin():
                repository = await create_repository(
                    session=session,
                    name=repository_name,
                    url=url,
                    branch=actual_branch,
                    commit_sha=commit_sha,
                    user_id=user_id,
                )

            changes = await index_repository(
                session=session,
                repository=repository,
                repository_path=repository_path,
                http_client=http_client,
            )

            file_count = sum(change.change_type is not FileChangeType.DELETED for change in changes)

        return repository, file_count


async def _get_current_branch(
    repository_path: Path,
) -> str:
    """
    Get the currently checked-out Git branch.
    """
    process: asyncio.subprocess.Process | None = None

    try:
        process = await asyncio.create_subprocess_exec(
            "git",
            "-C",
            str(repository_path),
            "branch",
            "--show-current",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        stdout, stderr = await asyncio.wait_for(
            process.communicate(),
            timeout=30.0,
        )

    except TimeoutError as exc:
        if process is not None and process.returncode is None:
            process.kill()
            await process.wait()

        raise GitCloneError(
            "Timed out while determining repository branch.",
        ) from exc

    except asyncio.CancelledError:
        if process is not None and process.returncode is None:
            process.kill()
            await process.wait()
        raise

    except OSError as exc:
        raise GitCloneError(
            "Failed to execute Git while determining repository branch",
        ) from exc

    if process.returncode != 0:
        error = stderr.decode().strip()

        raise GitCloneError(
            f"Failed to determine repository branch: {error}",
        )

    detected_branch = stdout.decode(errors="replace").strip()

    if not detected_branch:
        raise GitCloneError(
            "Repository is not currently checked out to a branch",
        )

    return detected_branch

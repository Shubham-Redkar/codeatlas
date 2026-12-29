from __future__ import annotations

import asyncio
import hashlib
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import Settings, get_settings
from ..core.exceptions import GitCloneError, RepositoryLimitError
from ..database.models import Repository, RepositoryFile
from ..ingestion.git import _measure_directory_bytes, get_repository_commit_sha
from ..ingestion.languages import detect_language
from .source_code import MAX_FILE_SIZE_BYTES, validate_commit_sha, validate_file_path

logger = logging.getLogger(__name__)

CheckoutFn = Callable[[str, Path, str, str | None], Awaitable[Path]]


class BackfillRepositoryNotFoundError(Exception):
    """Raised when the target repository does not exist or ownership does not match."""


@dataclass(slots=True)
class BackfillSummary:
    """Counts produced by a repository source-content backfill run."""

    repository_id: UUID
    commit_sha: str
    dry_run: bool
    total_null_rows: int = 0
    eligible_files: int = 0
    backfilled_files: int = 0
    skipped_unsupported: int = 0
    skipped_binary: int = 0
    skipped_missing_in_checkout: int = 0
    skipped_hash_mismatch: int = 0
    skipped_unsafe_path: int = 0
    skipped_oversized: int = 0


async def _run_git_command(
    command: list[str],
    *,
    timeout_seconds: float,
    error_context: str,
) -> bytes:
    process: asyncio.subprocess.Process | None = None
    try:
        process = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        async with asyncio.timeout(timeout_seconds):
            stdout, stderr = await process.communicate()
    except TimeoutError as exc:
        if process is not None and process.returncode is None:
            process.kill()
            await process.wait()
        raise GitCloneError(f"{error_context} timed out after {timeout_seconds:.0f}s.") from exc
    except asyncio.CancelledError:
        if process is not None and process.returncode is None:
            process.kill()
            await process.wait()
        raise
    except OSError as exc:
        raise GitCloneError(f"Failed to execute Git during {error_context}.") from exc

    if process.returncode != 0:
        err = stderr.decode(errors="replace").strip()
        raise GitCloneError(f"{error_context} failed: {err}")

    return stdout


def _git_security_flags(url: str) -> list[str]:
    flags = [
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "core.symlinks=false",
    ]
    if url.startswith(("http://", "https://")):
        flags.extend(["-c", "protocol.file.allow=never", "-c", "http.followRedirects=false"])
    return flags


async def checkout_repository_at_commit(
    url: str,
    destination: Path,
    commit_sha: str,
    branch: str | None = None,
) -> Path:
    """
    Safely check out a repository at an exact commit SHA with hooks and symlinks disabled.
    """
    if await asyncio.to_thread(destination.exists):
        raise GitCloneError(f"Checkout destination already exists: {destination}")

    await asyncio.to_thread(destination.parent.mkdir, parents=True, exist_ok=True)
    settings = get_settings()
    timeout_seconds = float(settings.git_clone_timeout_seconds)
    security_flags = _git_security_flags(url)

    await _run_git_command(
        ["git", *security_flags, "init", str(destination)],
        timeout_seconds=timeout_seconds,
        error_context="git init",
    )
    await _run_git_command(
        ["git", "-C", str(destination), "remote", "add", "origin", "--", url],
        timeout_seconds=timeout_seconds,
        error_context="git remote add",
    )

    try:
        await _run_git_command(
            [
                "git",
                *security_flags,
                "-C",
                str(destination),
                "fetch",
                "--depth",
                "1",
                "--no-tags",
                "origin",
                commit_sha,
            ],
            timeout_seconds=timeout_seconds,
            error_context=f"git fetch {commit_sha}",
        )
    except GitCloneError:
        # Some remotes forbid fetching unadvertised SHAs with --depth 1; fall back to
        # fetching branch/refs without tags and checking out the exact SHA.
        fetch_cmd = [
            "git",
            *security_flags,
            "-C",
            str(destination),
            "fetch",
            "--no-tags",
            "origin",
        ]
        if branch:
            fetch_cmd.append(branch)
        await _run_git_command(
            fetch_cmd,
            timeout_seconds=timeout_seconds,
            error_context="git fetch fallback",
        )

    await _run_git_command(
        ["git", *security_flags, "-C", str(destination), "checkout", "--detach", commit_sha],
        timeout_seconds=timeout_seconds,
        error_context=f"git checkout {commit_sha}",
    )

    checked_out_sha = await get_repository_commit_sha(destination)
    if checked_out_sha.lower() != commit_sha.lower():
        raise GitCloneError(
            f"Checked out commit '{checked_out_sha}' does not match expected '{commit_sha}'."
        )

    clone_bytes = await asyncio.to_thread(_measure_directory_bytes, destination)
    if clone_bytes > settings.max_clone_disk_bytes:
        limit_mb = settings.max_clone_disk_bytes / (1024 * 1024)
        raise RepositoryLimitError(
            f"Checked-out repository size exceeds the {limit_mb:.0f} MiB clone disk limit.",
            status_code=413,
            code="REPOSITORY_CLONE_TOO_LARGE",
        )

    return destination


async def backfill_repository_source_content(
    *,
    session: AsyncSession,
    repository_id: UUID,
    user_id: UUID | None = None,
    dry_run: bool = False,
    batch_size: int = 50,
    settings: Settings | None = None,
    checkout_fn: CheckoutFn | None = None,
) -> BackfillSummary:
    """
    Backfill `RepositoryFile.content` and `RepositoryFile.encoding` for rows where
    `content IS NULL`, using an exact commit-SHA checkout and SHA-256 verification.
    """
    if batch_size < 1:
        raise ValueError("batch_size must be at least 1.")

    app_settings = settings or get_settings()

    stmt = select(Repository).where(Repository.id == repository_id)
    if user_id is not None:
        stmt = stmt.where(Repository.user_id == user_id)

    repository = (await session.execute(stmt)).scalar_one_or_none()
    if repository is None:
        raise BackfillRepositoryNotFoundError(
            f"Repository '{repository_id}' was not found or ownership does not match."
        )

    commit_sha = validate_commit_sha(repository.commit_sha)

    null_rows = (
        (
            await session.execute(
                select(RepositoryFile)
                .where(
                    RepositoryFile.repository_id == repository_id,
                    RepositoryFile.content.is_(None),
                )
                .order_by(RepositoryFile.path)
            )
        )
        .scalars()
        .all()
    )

    summary = BackfillSummary(
        repository_id=repository_id,
        commit_sha=commit_sha,
        dry_run=dry_run,
        total_null_rows=len(null_rows),
    )

    if not null_rows:
        logger.info("No NULL-content RepositoryFile rows for repository '%s'.", repository_id)
        return summary

    existing_non_null_bytes = (
        await session.execute(
            select(func.coalesce(func.sum(RepositoryFile.size_bytes), 0)).where(
                RepositoryFile.repository_id == repository_id,
                RepositoryFile.content.is_not(None),
            )
        )
    ).scalar_one()

    # Close implicit read transaction before cloning/checkout and explicit batch writes.
    if session.in_transaction() is True:
        await session.commit()

    do_checkout = checkout_fn or checkout_repository_at_commit
    pending_updates: list[tuple[UUID, str, str]] = []
    accumulated_bytes = int(existing_non_null_bytes or 0)
    per_file_limit = min(app_settings.max_repository_file_bytes, MAX_FILE_SIZE_BYTES)

    with TemporaryDirectory(prefix="codeatlas-backfill-") as temporary_directory:
        repository_path = Path(temporary_directory) / "repository"
        await do_checkout(repository.url, repository_path, commit_sha, repository.branch)

        actual_sha = await get_repository_commit_sha(repository_path)
        if actual_sha.lower() != commit_sha.lower():
            raise GitCloneError(
                f"Checked out commit '{actual_sha}' does not match stored '{commit_sha}'."
            )

        repo_root = repository_path.resolve()

        for repo_file in null_rows:
            try:
                normalized_path = validate_file_path(repo_file.path)
            except HTTPException:
                summary.skipped_unsafe_path += 1
                continue

            if detect_language(Path(normalized_path)) is None:
                summary.skipped_unsupported += 1
                continue

            candidate = repo_root
            symlink_detected = False
            for part in Path(normalized_path).parts:
                candidate = candidate / part
                if candidate.is_symlink():
                    symlink_detected = True
                    break

            if symlink_detected:
                summary.skipped_unsafe_path += 1
                continue

            resolved = candidate.resolve()
            if not resolved.is_relative_to(repo_root):
                summary.skipped_unsafe_path += 1
                continue

            if not resolved.is_file():
                summary.skipped_missing_in_checkout += 1
                continue

            file_size = resolved.stat().st_size
            if (
                file_size > per_file_limit
                or repo_file.size_bytes > per_file_limit
                or accumulated_bytes + file_size > app_settings.max_repository_total_bytes
            ):
                summary.skipped_oversized += 1
                continue

            raw_bytes = resolved.read_bytes()
            if b"\x00" in raw_bytes:
                summary.skipped_binary += 1
                continue

            actual_hash = hashlib.sha256(raw_bytes).hexdigest()
            if actual_hash != repo_file.content_hash:
                summary.skipped_hash_mismatch += 1
                continue

            accumulated_bytes += len(raw_bytes)
            summary.eligible_files += 1
            pending_updates.append(
                (repo_file.id, raw_bytes.decode("utf-8", errors="replace"), "utf-8")
            )

    if dry_run or not pending_updates:
        return summary

    for start in range(0, len(pending_updates), batch_size):
        batch = pending_updates[start : start + batch_size]
        async with session.begin():
            for file_id, text_content, encoding in batch:
                result = await session.execute(
                    update(RepositoryFile)
                    .where(
                        RepositoryFile.id == file_id,
                        RepositoryFile.repository_id == repository_id,
                        RepositoryFile.content.is_(None),
                    )
                    .values(content=text_content, encoding=encoding)
                )
                summary.backfilled_files += int(getattr(result, "rowcount", 0) or 0)

    return summary

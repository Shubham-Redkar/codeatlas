import hashlib
import shutil
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.database.models import (
    CodeChunkRecord,
    FileDependency,
    Repository,
    RepositoryFile,
    User,
)
from app.database.models import Symbol as SymbolRecord
from app.ingestion.indexing import calculate_file_hash
from app.scripts.backfill_source_content import main as cli_main
from app.services.backfill_source_content import (
    BackfillRepositoryNotFoundError,
    backfill_repository_source_content,
    checkout_repository_at_commit,
)


def _init_git_repo_with_two_commits(origin_dir: Path) -> tuple[str, str]:
    origin_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=origin_dir, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@codeatlas.dev"],
        cwd=origin_dir,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test"],
        cwd=origin_dir,
        check=True,
        capture_output=True,
    )

    (origin_dir / "src").mkdir()
    (origin_dir / "src" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=origin_dir, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "v1"], cwd=origin_dir, check=True, capture_output=True)
    sha_v1 = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=origin_dir, text=True
    ).strip()

    (origin_dir / "src" / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=origin_dir, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "v2"], cwd=origin_dir, check=True, capture_output=True)
    sha_v2 = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=origin_dir, text=True
    ).strip()
    return sha_v1, sha_v2


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.mark.asyncio
async def test_backfill_dry_run_does_not_modify_database(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    origin = tmp_path / "origin"
    sha_v1, _ = _init_git_repo_with_two_commits(origin)

    repo = Repository(
        name="dry-run-repo",
        url=str(origin),
        branch="main",
        commit_sha=sha_v1,
    )
    db_session.add(repo)
    await db_session.flush()

    v1_bytes = b"VALUE = 1\n"
    row = RepositoryFile(
        repository_id=repo.id,
        path="src/app.py",
        content_hash=_sha256_bytes(v1_bytes),
        size_bytes=len(v1_bytes),
        language="python",
        content=None,
        encoding=None,
    )
    db_session.add(row)
    await db_session.commit()

    summary = await backfill_repository_source_content(
        session=db_session,
        repository_id=repo.id,
        dry_run=True,
    )

    assert summary.dry_run is True
    assert summary.commit_sha == sha_v1
    assert summary.total_null_rows == 1
    assert summary.eligible_files == 1
    assert summary.backfilled_files == 0

    await db_session.refresh(row)
    assert row.content is None
    assert row.encoding is None


@pytest.mark.asyncio
async def test_backfill_uses_exact_commit_sha_and_preserves_existing_data(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    origin = tmp_path / "origin"
    sha_v1, sha_v2 = _init_git_repo_with_two_commits(origin)
    assert sha_v1 != sha_v2

    repo = Repository(
        name="exact-sha-repo",
        url=str(origin),
        branch="main",
        commit_sha=sha_v1,
    )
    db_session.add(repo)
    await db_session.flush()

    v1_bytes = b"VALUE = 1\n"
    null_row = RepositoryFile(
        repository_id=repo.id,
        path="src/app.py",
        content_hash=_sha256_bytes(v1_bytes),
        size_bytes=len(v1_bytes),
        language="python",
        content=None,
        encoding=None,
    )
    existing_row = RepositoryFile(
        repository_id=repo.id,
        path="src/keep.py",
        content_hash="a" * 64,
        size_bytes=14,
        language="python",
        content="KEEP = True\n",
        encoding="utf-8",
    )
    db_session.add_all([null_row, existing_row])
    await db_session.flush()

    symbol = SymbolRecord(
        repository_file_id=null_row.id,
        name="VALUE",
        kind="variable",
        start_byte=0,
        end_byte=9,
        start_line=1,
        end_line=1,
    )
    chunk = CodeChunkRecord(
        repository_file_id=null_row.id,
        file_path="src/app.py",
        language="python",
        content="VALUE = 1",
        start_byte=0,
        end_byte=9,
        start_line=1,
        end_line=1,
        symbol_name="VALUE",
        symbol_kind="variable",
        embedding=[0.25] * 1024,
    )
    dep = FileDependency(
        source_file_id=null_row.id,
        target_file_id=existing_row.id,
    )
    db_session.add_all([symbol, chunk, dep])
    await db_session.commit()

    summary = await backfill_repository_source_content(
        session=db_session,
        repository_id=repo.id,
        dry_run=False,
    )

    assert summary.backfilled_files == 1
    assert summary.eligible_files == 1

    await db_session.refresh(null_row)
    await db_session.refresh(existing_row)
    await db_session.refresh(repo)
    await db_session.refresh(chunk)

    assert null_row.content == "VALUE = 1\n"
    assert null_row.encoding == "utf-8"
    assert null_row.content_hash == _sha256_bytes(v1_bytes)
    assert existing_row.content == "KEEP = True\n"
    assert repo.commit_sha == sha_v1
    assert chunk.content == "VALUE = 1"
    assert chunk.embedding is not None


@pytest.mark.asyncio
async def test_backfill_skips_hash_mismatch_binary_unsupported_and_unsafe_paths(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    checkout_src = tmp_path / "checkout_src"
    checkout_src.mkdir()
    (checkout_src / "good.py").write_text("OK = 1\n", encoding="utf-8")
    (checkout_src / "mismatch.py").write_text("CHANGED = 1\n", encoding="utf-8")
    (checkout_src / "bin.py").write_bytes(b"def x():\n    return b'\x00\x01'\n")
    (checkout_src / "notes.txt").write_text("unsupported", encoding="utf-8")
    outside = tmp_path / "outside.py"
    outside.write_text("SECRET = 99\n", encoding="utf-8")
    (checkout_src / "link.py").symlink_to(outside)

    repo = Repository(
        name="filter-repo",
        url="https://github.com/example/filter-repo.git",
        branch="main",
        commit_sha="b" * 40,
    )
    db_session.add(repo)
    await db_session.flush()

    rows = [
        RepositoryFile(
            repository_id=repo.id,
            path="good.py",
            content_hash=calculate_file_hash(checkout_src / "good.py"),
            size_bytes=7,
            language="python",
        ),
        RepositoryFile(
            repository_id=repo.id,
            path="mismatch.py",
            content_hash="0" * 64,
            size_bytes=12,
            language="python",
        ),
        RepositoryFile(
            repository_id=repo.id,
            path="bin.py",
            content_hash=_sha256_bytes(b"def x():\n    return b'\x00\x01'\n"),
            size_bytes=28,
            language="python",
        ),
        RepositoryFile(
            repository_id=repo.id,
            path="notes.txt",
            content_hash=calculate_file_hash(checkout_src / "notes.txt"),
            size_bytes=11,
            language=None,
        ),
        RepositoryFile(
            repository_id=repo.id,
            path="../escape.py",
            content_hash="1" * 64,
            size_bytes=10,
            language="python",
        ),
        RepositoryFile(
            repository_id=repo.id,
            path="link.py",
            content_hash=calculate_file_hash(outside),
            size_bytes=12,
            language="python",
        ),
    ]
    db_session.add_all(rows)
    await db_session.commit()

    async def fake_checkout(_url: str, dest: Path, _sha: str, _branch: str | None = None) -> Path:
        shutil.copytree(checkout_src, dest, symlinks=True)
        return dest

    with patch(
        "app.services.backfill_source_content.get_repository_commit_sha",
        new_callable=AsyncMock,
        return_value="b" * 40,
    ):
        summary = await backfill_repository_source_content(
            session=db_session,
            repository_id=repo.id,
            checkout_fn=fake_checkout,
        )

    assert summary.backfilled_files == 1
    assert summary.skipped_hash_mismatch == 1
    assert summary.skipped_binary == 1
    assert summary.skipped_unsupported == 1
    assert summary.skipped_unsafe_path == 2

    by_path = {
        r.path: r
        for r in (
            (
                await db_session.execute(
                    select(RepositoryFile).where(RepositoryFile.repository_id == repo.id)
                )
            )
            .scalars()
            .all()
        )
    }
    assert by_path["good.py"].content == "OK = 1\n"
    assert by_path["mismatch.py"].content is None
    assert by_path["bin.py"].content is None
    assert by_path["notes.txt"].content is None
    assert by_path["../escape.py"].content is None
    assert by_path["link.py"].content is None


@pytest.mark.asyncio
async def test_backfill_respects_file_and_total_size_limits(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    checkout_src = tmp_path / "limit_src"
    checkout_src.mkdir()
    (checkout_src / "a_small.py").write_text("a = 1\n", encoding="utf-8")
    (checkout_src / "b_medium.py").write_text("b = '1234567890'\n", encoding="utf-8")
    (checkout_src / "c_huge.py").write_text("x = 1\n" * 20, encoding="utf-8")

    repo = Repository(
        name="limit-backfill",
        url="https://github.com/example/limit-backfill.git",
        branch="main",
        commit_sha="c" * 40,
    )
    db_session.add(repo)
    await db_session.flush()

    for fname in ("a_small.py", "b_medium.py", "c_huge.py"):
        fpath = checkout_src / fname
        db_session.add(
            RepositoryFile(
                repository_id=repo.id,
                path=fname,
                content_hash=calculate_file_hash(fpath),
                size_bytes=fpath.stat().st_size,
                language="python",
            )
        )
    await db_session.commit()

    tight_settings = get_settings().model_copy(
        update={"max_repository_file_bytes": 30, "max_repository_total_bytes": 20}
    )

    async def fake_checkout(_url: str, dest: Path, _sha: str, _branch: str | None = None) -> Path:
        shutil.copytree(checkout_src, dest)
        return dest

    with patch(
        "app.services.backfill_source_content.get_repository_commit_sha",
        new_callable=AsyncMock,
        return_value="c" * 40,
    ):
        summary = await backfill_repository_source_content(
            session=db_session,
            repository_id=repo.id,
            settings=tight_settings,
            checkout_fn=fake_checkout,
        )

    assert summary.backfilled_files == 1
    assert summary.skipped_oversized == 2


@pytest.mark.asyncio
async def test_backfill_partial_failure_is_safely_retryable_and_isolated(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    owner = User(email="bf-owner@example.com", hashed_password="h", display_name="Owner")
    other = User(email="bf-other@example.com", hashed_password="h", display_name="Other")
    db_session.add_all([owner, other])
    await db_session.flush()

    checkout_src = tmp_path / "retry_src"
    checkout_src.mkdir()
    (checkout_src / "f1.py").write_text("ONE = 1\n", encoding="utf-8")
    (checkout_src / "f2.py").write_text("TWO = 2\n", encoding="utf-8")

    owned_repo = Repository(
        name="retry-repo",
        url="https://github.com/example/retry-repo.git",
        branch="main",
        commit_sha="d" * 40,
        user_id=owner.id,
    )
    other_repo = Repository(
        name="other-repo",
        url="https://github.com/example/other-repo.git",
        branch="main",
        commit_sha="e" * 40,
        user_id=other.id,
    )
    db_session.add_all([owned_repo, other_repo])
    await db_session.flush()

    f1 = RepositoryFile(
        repository_id=owned_repo.id,
        path="f1.py",
        content_hash=calculate_file_hash(checkout_src / "f1.py"),
        size_bytes=8,
        language="python",
    )
    f2 = RepositoryFile(
        repository_id=owned_repo.id,
        path="f2.py",
        content_hash=calculate_file_hash(checkout_src / "f2.py"),
        size_bytes=8,
        language="python",
    )
    other_file = RepositoryFile(
        repository_id=other_repo.id,
        path="f1.py",
        content_hash=calculate_file_hash(checkout_src / "f1.py"),
        size_bytes=8,
        language="python",
    )
    db_session.add_all([f1, f2, other_file])
    await db_session.commit()

    with pytest.raises(BackfillRepositoryNotFoundError):
        await backfill_repository_source_content(
            session=db_session,
            repository_id=owned_repo.id,
            user_id=other.id,
        )

    async def fake_checkout(_url: str, dest: Path, _sha: str, _branch: str | None = None) -> Path:
        shutil.copytree(checkout_src, dest)
        return dest

    orig_execute = db_session.execute
    update_calls = 0

    async def fail_second_update(*args: object, **kwargs: object):
        nonlocal update_calls
        stmt_arg = args[0] if args else None
        if getattr(stmt_arg, "is_update", False):
            update_calls += 1
            if update_calls == 2:
                raise RuntimeError("simulated mid-batch failure")
        return await orig_execute(*args, **kwargs)  # type: ignore[arg-type]

    owned_repo_id = owned_repo.id
    owner_id = owner.id

    with (
        patch(
            "app.services.backfill_source_content.get_repository_commit_sha",
            new_callable=AsyncMock,
            return_value="d" * 40,
        ),
        patch.object(db_session, "execute", side_effect=fail_second_update),
        pytest.raises(RuntimeError, match="simulated mid-batch failure"),
    ):
        await backfill_repository_source_content(
            session=db_session,
            repository_id=owned_repo_id,
            user_id=owner_id,
            batch_size=1,
            checkout_fn=fake_checkout,
        )

    await db_session.rollback()
    await db_session.refresh(f1)
    await db_session.refresh(f2)
    assert f1.content == "ONE = 1\n"
    assert f2.content is None

    with patch(
        "app.services.backfill_source_content.get_repository_commit_sha",
        new_callable=AsyncMock,
        return_value="d" * 40,
    ):
        retry_summary = await backfill_repository_source_content(
            session=db_session,
            repository_id=owned_repo_id,
            user_id=owner_id,
            batch_size=1,
            checkout_fn=fake_checkout,
        )

    assert retry_summary.total_null_rows == 1
    assert retry_summary.backfilled_files == 1

    await db_session.refresh(f2)
    await db_session.refresh(other_file)
    assert f2.content == "TWO = 2\n"
    assert other_file.content is None


def test_cli_returns_nonzero_for_missing_repository() -> None:
    with patch(
        "app.scripts.backfill_source_content.backfill_repository_source_content",
        new_callable=AsyncMock,
        side_effect=BackfillRepositoryNotFoundError("not found"),
    ):
        exit_code = cli_main(["--repository-id", str(uuid4()), "--dry-run"])
    assert exit_code == 1


@pytest.mark.asyncio
async def test_checkout_repository_at_commit_checks_out_exact_sha(tmp_path: Path) -> None:
    origin = tmp_path / "origin"
    sha_v1, _ = _init_git_repo_with_two_commits(origin)
    dest = tmp_path / "checked_out"
    await checkout_repository_at_commit(str(origin), dest, sha_v1, "main")
    assert (dest / "src" / "app.py").read_text(encoding="utf-8") == "VALUE = 1\n"

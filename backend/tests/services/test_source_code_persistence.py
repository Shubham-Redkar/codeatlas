from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.core.config import get_settings
from app.core.exceptions import RepositoryLimitError
from app.database.models import Repository, RepositoryFile, User
from app.database.models import Symbol as SymbolRecord
from app.database.session import get_db
from app.ingestion.indexing import FileChangeType, calculate_file_hash
from app.main import app as fastapi_app
from app.services.dependency_graph_details import get_file_dependency_details
from app.services.indexing import index_repository
from app.services.source_code import (
    _CONTENT_CACHE,
    MAX_FILE_SIZE_BYTES,
    get_repository_file_content,
)


def _fake_embed_chunks(
    contents: list[str] | None = None, *args: object, **kwargs: object
) -> list[list[float]]:
    items = contents if contents is not None else []
    return [[0.1] * 1024 for _ in items]


@pytest.mark.asyncio
async def test_index_repository_persists_new_and_updated_source_content(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    repository = Repository(
        name="persist-repo",
        url="https://github.com/example/persist-repo.git",
        branch="main",
        commit_sha="a" * 40,
    )
    db_session.add(repository)
    await db_session.commit()

    src_dir = tmp_path / "src"
    src_dir.mkdir()
    py_file = src_dir / "greeter.py"
    initial_code = 'def greet(name: str) -> str:\n    return f"Hello, {name}!"\n'
    py_file.write_text(initial_code, encoding="utf-8")

    with patch(
        "app.services.indexing.embed_chunks",
        new_callable=AsyncMock,
        side_effect=_fake_embed_chunks,
    ):
        changes = await index_repository(
            session=db_session,
            repository=repository,
            repository_path=tmp_path,
        )

    assert {c.path: c.change_type for c in changes} == {"src/greeter.py": FileChangeType.NEW}

    row = (
        await db_session.execute(
            select(RepositoryFile).where(
                RepositoryFile.repository_id == repository.id,
                RepositoryFile.path == "src/greeter.py",
            )
        )
    ).scalar_one()
    assert row.content == initial_code
    assert row.encoding == "utf-8"
    assert row.content_hash == calculate_file_hash(py_file)

    updated_code = 'def greet(name: str) -> str:\n    return f"Hi, {name}!"\n'
    py_file.write_text(updated_code, encoding="utf-8")
    await db_session.commit()

    with patch(
        "app.services.indexing.embed_chunks",
        new_callable=AsyncMock,
        side_effect=_fake_embed_chunks,
    ):
        changes2 = await index_repository(
            session=db_session,
            repository=repository,
            repository_path=tmp_path,
        )

    assert {c.path: c.change_type for c in changes2} == {"src/greeter.py": FileChangeType.CHANGED}

    await db_session.refresh(row)
    assert row.content == updated_code
    assert row.encoding == "utf-8"
    assert row.content_hash == calculate_file_hash(py_file)


@pytest.mark.asyncio
async def test_index_repository_skips_content_for_unsupported_and_binary_files(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    repository = Repository(
        name="binary-repo",
        url="https://github.com/example/binary-repo.git",
        branch="main",
        commit_sha="b" * 40,
    )
    db_session.add(repository)
    await db_session.commit()

    (tmp_path / "notes.txt").write_text("plain text not indexed as AST", encoding="utf-8")
    (tmp_path / "image.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
    (tmp_path / "bin_mod.py").write_bytes(b"def f():\n    return b'\x00\x01'\n")

    with patch(
        "app.services.indexing.embed_chunks",
        new_callable=AsyncMock,
        side_effect=_fake_embed_chunks,
    ):
        await index_repository(
            session=db_session,
            repository=repository,
            repository_path=tmp_path,
        )

    rows = (
        (
            await db_session.execute(
                select(RepositoryFile)
                .where(RepositoryFile.repository_id == repository.id)
                .order_by(RepositoryFile.path)
            )
        )
        .scalars()
        .all()
    )
    by_path = {row.path: row for row in rows}
    assert set(by_path.keys()) == {"bin_mod.py", "image.png", "notes.txt"}

    assert by_path["notes.txt"].content is None
    assert by_path["notes.txt"].encoding is None
    assert by_path["image.png"].content is None
    assert by_path["image.png"].encoding is None
    assert by_path["bin_mod.py"].content is None
    assert by_path["bin_mod.py"].encoding is None


@pytest.mark.asyncio
async def test_file_size_limits_enforced_during_indexing_and_retrieval(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    repository = Repository(
        name="limit-repo",
        url="https://github.com/example/limit-repo.git",
        branch="main",
        commit_sha="c" * 40,
    )
    db_session.add(repository)
    await db_session.commit()

    (tmp_path / "big.py").write_text("x = 1\n" * 100, encoding="utf-8")
    tight_settings = get_settings().model_copy(update={"max_repository_file_bytes": 64})

    with pytest.raises(RepositoryLimitError, match="per-file limit"):
        await index_repository(
            session=db_session,
            repository=repository,
            repository_path=tmp_path,
            settings=tight_settings,
        )

    oversized_row = RepositoryFile(
        repository_id=repository.id,
        path="huge.py",
        content_hash="d" * 64,
        size_bytes=MAX_FILE_SIZE_BYTES + 1,
        language="python",
        content="print('too big')\n",
        encoding="utf-8",
    )
    db_session.add(oversized_row)
    await db_session.flush()

    with pytest.raises(HTTPException) as exc_info:
        await get_repository_file_content(
            session=db_session,
            file_id=oversized_row.id,
            repository_id=repository.id,
        )
    assert exc_info.value.status_code == 413


@pytest.mark.asyncio
async def test_get_repository_file_content_prefers_persisted_content_without_github_calls(
    db_session: AsyncSession,
) -> None:
    _CONTENT_CACHE.clear()
    repository = Repository(
        name="db-first-repo",
        url="https://github.com/example/db-first-repo.git",
        branch="main",
        commit_sha="e" * 40,
    )
    db_session.add(repository)
    await db_session.flush()

    persisted_text = "def hello():\n    return 'from postgres'\n"
    repo_file = RepositoryFile(
        repository_id=repository.id,
        path="app/main.py",
        content_hash="f" * 64,
        size_bytes=len(persisted_text.encode("utf-8")),
        language="python",
        content=persisted_text,
        encoding="utf-8",
    )
    db_session.add(repo_file)
    await db_session.flush()

    with (
        patch(
            "app.services.source_code.fetch_github_file_content",
            new_callable=AsyncMock,
            side_effect=AssertionError("GitHub API must not be called when content is persisted"),
        ) as mock_gh,
        patch(
            "app.services.source_code.fetch_fallback_file_content",
            new_callable=AsyncMock,
            side_effect=AssertionError("Fallback must not be called when content is persisted"),
        ) as mock_fb,
    ):
        response = await get_repository_file_content(
            session=db_session,
            file_id=repo_file.id,
            repository_id=repository.id,
        )

    mock_gh.assert_not_awaited()
    mock_fb.assert_not_awaited()
    assert response.file_id == repo_file.id
    assert response.path == "app/main.py"
    assert response.content == persisted_text
    assert response.encoding == "utf-8"
    assert response.commit_sha == "e" * 40


@pytest.mark.asyncio
async def test_get_repository_file_content_falls_back_to_github_when_content_is_null(
    db_session: AsyncSession,
) -> None:
    _CONTENT_CACHE.clear()
    repository = Repository(
        name="legacy-null-repo",
        url="https://github.com/example/legacy-null-repo.git",
        branch="main",
        commit_sha="1" * 40,
    )
    db_session.add(repository)
    await db_session.flush()

    legacy_file = RepositoryFile(
        repository_id=repository.id,
        path="legacy.py",
        content_hash="2" * 64,
        size_bytes=22,
        language="python",
        content=None,
        encoding=None,
    )
    db_session.add(legacy_file)
    await db_session.flush()

    with patch(
        "app.services.source_code.fetch_github_file_content",
        new_callable=AsyncMock,
        return_value=("print('from github')\n", "utf-8"),
    ) as mock_gh:
        response = await get_repository_file_content(
            session=db_session,
            file_id=legacy_file.id,
            repository_id=repository.id,
        )

    mock_gh.assert_awaited_once()
    assert response.content == "print('from github')\n"
    assert response.encoding == "utf-8"
    _CONTENT_CACHE.clear()


@pytest.mark.asyncio
async def test_persisted_content_preserves_ownership_and_repository_scope_checks(
    db_session: AsyncSession,
) -> None:
    owner = User(email="owner@example.com", hashed_password="hash", display_name="Owner")
    other_user = User(email="other@example.com", hashed_password="hash", display_name="Other")
    db_session.add_all([owner, other_user])
    await db_session.flush()

    owned_repo = Repository(
        name="owned-repo",
        url="https://github.com/example/owned-repo.git",
        branch="main",
        commit_sha="3" * 40,
        user_id=owner.id,
    )
    unowned_repo = Repository(
        name="unowned-repo",
        url="https://github.com/example/unowned-repo.git",
        branch="main",
        commit_sha="4" * 40,
        user_id=None,
    )
    db_session.add_all([owned_repo, unowned_repo])
    await db_session.flush()

    owned_file = RepositoryFile(
        repository_id=owned_repo.id,
        path="secret.py",
        content_hash="5" * 64,
        size_bytes=12,
        language="python",
        content="SECRET = 42\n",
        encoding="utf-8",
    )
    unowned_file = RepositoryFile(
        repository_id=unowned_repo.id,
        path="public.py",
        content_hash="6" * 64,
        size_bytes=12,
        language="python",
        content="PUBLIC = 1\n",
        encoding="utf-8",
    )
    db_session.add_all([owned_file, unowned_file])
    await db_session.flush()

    with pytest.raises(HTTPException) as mismatch_exc:
        await get_repository_file_content(
            session=db_session,
            file_id=owned_file.id,
            repository_id=unowned_repo.id,
        )
    assert mismatch_exc.value.status_code == 404

    fastapi_app.dependency_overrides[get_db] = lambda: db_session
    fastapi_app.dependency_overrides[get_current_user] = lambda: other_user
    try:
        transport = httpx.ASGITransport(app=fastapi_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            wrong_owner_resp = await client.get(
                f"/api/v1/repositories/{owned_repo.id}/files/{owned_file.id}/content"
            )
            null_owner_resp = await client.get(
                f"/api/v1/repositories/{unowned_repo.id}/files/{unowned_file.id}/content"
            )
            missing_repo_resp = await client.get(
                f"/api/v1/repositories/{uuid4()}/files/{owned_file.id}/content"
            )
        assert wrong_owner_resp.status_code == 404
        assert null_owner_resp.status_code == 404
        assert missing_repo_resp.status_code == 404
    finally:
        fastapi_app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_index_repository_with_content_preserves_symbols_and_dependencies(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    repository = Repository(
        name="graph-repo",
        url="https://github.com/example/graph-repo.git",
        branch="main",
        commit_sha="7" * 40,
    )
    db_session.add(repository)
    await db_session.commit()

    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "helper.py").write_text("def compute() -> int:\n    return 42\n", encoding="utf-8")
    (pkg / "main.py").write_text(
        "from pkg.helper import compute\n\ndef run() -> int:\n    return compute()\n",
        encoding="utf-8",
    )

    with patch(
        "app.services.indexing.embed_chunks",
        new_callable=AsyncMock,
        side_effect=_fake_embed_chunks,
    ):
        await index_repository(
            session=db_session,
            repository=repository,
            repository_path=tmp_path,
        )

    main_file = (
        await db_session.execute(
            select(RepositoryFile).where(
                RepositoryFile.repository_id == repository.id,
                RepositoryFile.path == "pkg/main.py",
            )
        )
    ).scalar_one()
    assert main_file.content is not None
    assert "from pkg.helper import compute" in main_file.content

    symbols = (
        (
            await db_session.execute(
                select(SymbolRecord).where(SymbolRecord.repository_file_id == main_file.id)
            )
        )
        .scalars()
        .all()
    )
    assert any(symbol.name == "run" for symbol in symbols)

    details = await get_file_dependency_details(
        session=db_session,
        repository_file_id=main_file.id,
    )
    assert details is not None
    assert any(dep.path == "pkg/helper.py" for dep in details["dependencies"])

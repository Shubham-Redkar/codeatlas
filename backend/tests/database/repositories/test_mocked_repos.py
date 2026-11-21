from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.database.models import (
    RepositoryFile,
    Symbol,
    SymbolRelationship,
)
from app.database.repositories.code_chunk import (
    get_file_code_chunks,
    replace_code_chunks,
    update_code_chunk_embeddings,
)
from app.database.repositories.file_dependency import (
    get_file_dependencies,
    get_file_dependents,
    get_repository_dependencies,
    get_repository_file,
    get_repository_files_by_paths,
    replace_file_dependencies,
)
from app.database.repositories.refresh_token import (
    create_refresh_token,
    get_refresh_token_by_hash,
    revoke_refresh_token,
    revoke_token_family,
)
from app.database.repositories.repository import (
    create_repository,
    get_repositories_for_user,
    get_repository,
)
from app.database.repositories.repository_file import (
    _get_repository_file,
    create_repository_file,
    delete_repository_file,
    get_indexed_files,
    get_repository_files,
    update_repository_file,
)
from app.database.repositories.symbol import (
    get_repository_symbols,
    replace_symbols,
)
from app.database.repositories.symbol_relationship import (
    get_repository_symbol_relationships,
    replace_symbol_relationships,
)
from app.database.repositories.user import (
    create_user,
    get_user_by_email,
    get_user_by_id,
)
from app.graph import Dependency
from app.parser import Symbol as ParsedSymbol
from app.parser import SymbolKind
from app.retrieval.chunking import CodeChunk as ParsedCodeChunk


def make_mock_session() -> AsyncMock:
    session = AsyncMock()
    session.add = MagicMock()
    session.add_all = MagicMock()
    session.delete = AsyncMock()
    session.flush = AsyncMock()
    return session


@pytest.mark.asyncio
async def test_repository_repo_mocked() -> None:
    session = make_mock_session()
    user_id = uuid4()
    repo_id = uuid4()

    # create_repository
    repo = await create_repository(
        session=session,
        name="test-repo",
        url="https://github.com/org/test-repo",
        branch="main",
        commit_sha="a" * 40,
        user_id=user_id,
    )
    assert repo.name == "test-repo"
    session.add.assert_called_once()
    session.flush.assert_called_once()

    # get_repository
    mock_res = MagicMock()
    mock_res.scalar_one_or_none.return_value = repo
    session.execute = AsyncMock(return_value=mock_res)
    fetched = await get_repository(session, repo_id)
    assert fetched == repo

    # get_repositories_for_user
    mock_user_res = MagicMock()
    mock_user_res.scalars.return_value.all.return_value = [repo]
    session.execute = AsyncMock(return_value=mock_user_res)
    user_repos = await get_repositories_for_user(session, user_id)
    assert user_repos == [repo]


@pytest.mark.asyncio
async def test_user_repo_mocked() -> None:
    session = make_mock_session()
    user_id = uuid4()

    # create_user
    user = await create_user(
        session=session,
        email="test@example.com",
        hashed_password="hashed_pwd",
        display_name="Test User",
    )
    assert user.email == "test@example.com"
    assert user.display_name == "Test User"
    session.add.assert_called_once()

    # get_user_by_id
    mock_res = MagicMock()
    mock_res.scalar_one_or_none.return_value = user
    session.execute = AsyncMock(return_value=mock_res)
    fetched = await get_user_by_id(session, user_id)
    assert fetched == user

    # get_user_by_email
    clean_fetched = await get_user_by_email(session, "TEST@example.com")
    assert clean_fetched == user


@pytest.mark.asyncio
async def test_refresh_token_repo_mocked() -> None:
    session = make_mock_session()
    user_id = uuid4()
    token_family = uuid4()
    token_id = uuid4()
    expires = datetime.now(UTC) + timedelta(days=7)

    # create_refresh_token
    token = await create_refresh_token(
        session=session,
        user_id=user_id,
        token_hash="hash123",
        expires_at=expires,
        token_family=token_family,
    )
    token.id = token_id
    assert token.token_hash == "hash123"
    session.add.assert_called_once()

    # get_refresh_token_by_hash
    mock_res = MagicMock()
    mock_res.scalar_one_or_none.return_value = token
    session.execute = AsyncMock(return_value=mock_res)
    fetched = await get_refresh_token_by_hash(session, "hash123")
    assert fetched == token

    # revoke_refresh_token by object
    await revoke_refresh_token(session, token)
    assert token.is_revoked is True

    # revoke_refresh_token by UUID
    await revoke_refresh_token(session, token_id)
    session.execute.assert_called()

    # revoke_token_family
    await revoke_token_family(session, token_family)
    session.execute.assert_called()


@pytest.mark.asyncio
async def test_repository_file_repo_mocked() -> None:
    session = make_mock_session()
    repo_id = uuid4()

    # create_repository_file
    rf = await create_repository_file(
        session=session,
        repository_id=repo_id,
        path="src/main.py",
        size_bytes=100,
        content_hash="hash",
    )
    assert rf.path == "src/main.py"
    session.add.assert_called_once()

    # _get_repository_file
    mock_res = MagicMock()
    mock_res.scalar_one_or_none.return_value = rf
    session.execute = AsyncMock(return_value=mock_res)
    assert await _get_repository_file(session, repo_id, "src/main.py") == rf

    # get_repository_files
    mock_list_res = MagicMock()
    mock_list_res.scalars.return_value.all.return_value = [rf]
    session.execute = AsyncMock(return_value=mock_list_res)
    assert await get_repository_files(session, repo_id) == [rf]

    # get_indexed_files
    row = MagicMock()
    row.path = "src/main.py"
    row.content_hash = "hash"
    session.execute = AsyncMock(return_value=[row])
    indexed = await get_indexed_files(session, repo_id)
    assert indexed == {"src/main.py": "hash"}

    # update_repository_file (success and not found)
    session.execute = AsyncMock(return_value=mock_res)
    updated = await update_repository_file(
        session=session,
        repository_id=repo_id,
        path="src/main.py",
        size_bytes=150,
        content_hash="newhash",
    )
    assert updated is not None
    assert updated.size_bytes == 150

    mock_none = MagicMock()
    mock_none.scalar_one_or_none.return_value = None
    session.execute = AsyncMock(return_value=mock_none)
    assert await update_repository_file(session, repo_id, "missing.py", "hash", 10) is None

    # delete_repository_file (success and not found)
    session.execute = AsyncMock(return_value=mock_res)
    assert await delete_repository_file(session, repo_id, "src/main.py") is True
    session.delete.assert_called_once_with(rf)

    session.execute = AsyncMock(return_value=mock_none)
    assert await delete_repository_file(session, repo_id, "src/main.py") is False


@pytest.mark.asyncio
async def test_symbol_and_relationship_repos_mocked() -> None:
    session = make_mock_session()
    repo_id = uuid4()
    file_id = uuid4()
    s1 = uuid4()
    s2 = uuid4()

    # replace_symbols with ParsedSymbol
    parsed_sym = ParsedSymbol(
        name="test_func",
        kind=SymbolKind.FUNCTION,
        start_byte=0,
        end_byte=20,
        start_line=1,
        end_line=2,
    )
    records = await replace_symbols(session, file_id, [parsed_sym])
    assert len(records) == 1
    session.execute.assert_called()
    session.add_all.assert_called_once()

    # get_repository_symbols
    sym_model = Symbol(
        id=s1,
        repository_file_id=file_id,
        name="test_func",
        kind="function",
        start_byte=0,
        end_byte=20,
        start_line=1,
        end_line=2,
    )
    mock_res = MagicMock()
    mock_res.scalars.return_value.all.return_value = [sym_model]
    session.execute = AsyncMock(return_value=mock_res)
    assert await get_repository_symbols(session, repo_id) == [sym_model]

    # replace_symbol_relationships
    mock_sym_ids = MagicMock()
    mock_sym_ids.scalars.return_value.all.return_value = [s1]
    session.execute = AsyncMock(return_value=mock_sym_ids)

    relationships = [(s1, s2, "calls", 5)]
    await replace_symbol_relationships(session, file_id, relationships)
    assert session.add_all.call_count == 2

    # get_repository_symbol_relationships
    rel_model = SymbolRelationship(
        id=uuid4(),
        source_symbol_id=s1,
        target_symbol_id=s2,
        kind="calls",
    )
    mock_rel_res = MagicMock()
    mock_rel_res.scalars.return_value.all.return_value = [rel_model]
    session.execute = AsyncMock(return_value=mock_rel_res)
    assert await get_repository_symbol_relationships(session, repo_id) == [rel_model]


@pytest.mark.asyncio
async def test_file_dependency_and_code_chunk_repos_mocked() -> None:
    session = make_mock_session()
    repo_id = uuid4()
    file_id = uuid4()

    # replace_file_dependencies
    dep = Dependency(source="src/a.py", target="src/b.py")
    mock_files_result = MagicMock()
    mock_files_result.all.return_value = [
        (file_id, "src/a.py"),
        (uuid4(), "src/b.py"),
    ]
    session.execute = AsyncMock(return_value=mock_files_result)
    await replace_file_dependencies(session, repo_id, [dep])
    session.add_all.assert_called_once()

    # get_repository_dependencies
    mock_dep_res = MagicMock()
    mock_dep_res.all.return_value = [("src/a.py", "src/b.py")]
    session.execute = AsyncMock(return_value=mock_dep_res)
    deps = await get_repository_dependencies(session, repo_id)
    assert len(deps) == 1
    assert deps[0].source == "src/a.py"

    # get_file_dependencies
    target_rf = RepositoryFile(id=uuid4(), repository_id=repo_id, path="src/b.py", size_bytes=10)
    mock_files = MagicMock()
    mock_files.scalars.return_value.all.return_value = [target_rf]
    session.execute = AsyncMock(return_value=mock_files)
    assert await get_file_dependencies(session, file_id) == [target_rf]

    # get_file_dependents
    source_rf = RepositoryFile(id=file_id, repository_id=repo_id, path="src/a.py", size_bytes=10)
    mock_dependents = MagicMock()
    mock_dependents.scalars.return_value.all.return_value = [source_rf]
    session.execute = AsyncMock(return_value=mock_dependents)
    assert await get_file_dependents(session, target_rf.id) == [source_rf]

    # get_repository_file
    mock_rf = MagicMock()
    mock_rf.scalar_one_or_none.return_value = source_rf
    session.execute = AsyncMock(return_value=mock_rf)
    assert await get_repository_file(session, file_id) == source_rf

    # get_repository_files_by_paths
    mock_rf_list = MagicMock()
    mock_rf_list.scalars.return_value.all.return_value = [source_rf]
    session.execute = AsyncMock(return_value=mock_rf_list)
    assert await get_repository_files_by_paths(session, repo_id, ["src/a.py"]) == [source_rf]
    assert await get_repository_files_by_paths(session, repo_id, []) == []

    # code_chunk replace_code_chunks
    chunk = ParsedCodeChunk(
        file_path="src/a.py",
        language="python",
        content="def hello(): pass",
        start_byte=0,
        end_byte=20,
        start_line=1,
        end_line=2,
        symbol_name="hello",
        symbol_kind="function",
    )
    records = await replace_code_chunks(session, file_id, [chunk])
    assert len(records) == 1
    session.execute.assert_called()
    assert session.add_all.call_count == 2

    # get_file_code_chunks
    rec = records[0]
    mock_chunk_res = MagicMock()
    mock_chunk_res.scalars.return_value.all.return_value = [rec]
    session.execute = AsyncMock(return_value=mock_chunk_res)
    assert await get_file_code_chunks(session, file_id) == [rec]

    # update_code_chunk_embeddings
    await update_code_chunk_embeddings(session, [rec], [[0.1] * 1024])
    assert rec.embedding == [0.1] * 1024
    session.flush.assert_called()

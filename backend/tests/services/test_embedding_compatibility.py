from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import EmbeddingResponseError
from app.database.models import Repository
from app.services.hybrid_search import hybrid_search


@pytest.mark.asyncio
async def test_hybrid_search_rejects_incompatible_embedding_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = Repository(
        id=uuid4(),
        name="schema",
        url="https://github.com/keleshev/schema",
        branch="master",
        embedding_model="qwen3-embedding:0.6b",
    )
    gemini_settings = Settings(
        app_name="CodeAtlas Test",
        environment="testing",
        log_level="INFO",
        database_url="postgresql+asyncpg://user:pass@localhost:5432/test",
        ai_embedding_provider="gemini",
        gemini_api_key="test-gemini-key",
    )

    import sys

    mock_embed = AsyncMock()
    mock_vec = AsyncMock()
    monkeypatch.setattr(
        sys.modules["app.services.hybrid_search"],
        "get_repository",
        AsyncMock(return_value=repo),
    )
    monkeypatch.setattr(sys.modules["app.services.hybrid_search"], "embed_chunks", mock_embed)
    monkeypatch.setattr(
        sys.modules["app.services.hybrid_search"], "search_similar_code_chunks", mock_vec
    )

    session = AsyncMock(spec=AsyncSession)
    with pytest.raises(EmbeddingResponseError, match="incompatible with active embedding"):
        await hybrid_search(
            session=session,
            repository_id=repo.id,
            query="validate schema",
            settings=gemini_settings,
        )

    mock_embed.assert_not_awaited()
    mock_vec.assert_not_awaited()


@pytest.mark.asyncio
async def test_index_repository_partial_failure_leaves_embedding_model_none(
    db_session: AsyncSession,
    tmp_path,
) -> None:
    from unittest.mock import patch

    from app.services.indexing import index_repository

    repo = Repository(
        id=uuid4(),
        name="partial-repo",
        url="https://github.com/example/partial-repo",
        branch="main",
        embedding_model="qwen3-embedding:0.6b",
    )
    db_session.add(repo)
    await db_session.commit()

    src_dir = tmp_path / "src"
    src_dir.mkdir()
    (src_dir / "mod.py").write_text("def hello():\n    return 'world'\n", encoding="utf-8")

    gemini_settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_name="CodeAtlas Test",
        environment="testing",
        log_level="INFO",
        database_url="postgresql+asyncpg://user:pass@localhost:5432/test",
        ai_embedding_provider="gemini",
        gemini_api_key="test-gemini-key",
    )

    with patch(
        "app.services.indexing.embed_chunks",
        AsyncMock(side_effect=EmbeddingResponseError("simulated batch failure")),
    ):
        await index_repository(
            session=db_session,
            repository=repo,
            repository_path=tmp_path,
            settings=gemini_settings,
        )

    await db_session.refresh(repo)
    assert repo.embedding_model is None

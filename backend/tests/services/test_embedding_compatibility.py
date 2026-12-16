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

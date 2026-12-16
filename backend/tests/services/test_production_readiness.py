from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import RepositoryLimitError
from app.main import app
from app.services.citation_validation import (
    CitationStatus,
    extract_and_validate_citations,
)
from app.services.hybrid_search import hybrid_search
from app.services.indexing import validate_repository_resource_limits
from app.services.reasoning import answer_code_question
from app.services.repositories import ingest_repository


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "ai_embedding_provider": "ollama",
        "ai_llm_provider": "ollama",
        "ollama_embedding_model": "qwen3-embedding:0.6b",
        "ollama_llm_model": "qwen2.5-coder:7b",
        "embedding_dimensions": 1024,
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


def test_validate_repository_resource_limits_rejects_file_count(tmp_path: Path) -> None:
    for idx in range(4):
        (tmp_path / f"mod_{idx}.py").write_text(f"def f{idx}():\n    return {idx}\n")

    settings = _make_settings(max_repository_files=3)
    with pytest.raises(RepositoryLimitError) as exc_info:
        validate_repository_resource_limits(tmp_path, settings)

    assert exc_info.value.status_code == 413
    assert exc_info.value.code == "REPOSITORY_FILE_LIMIT_EXCEEDED"


def test_validate_repository_resource_limits_rejects_file_bytes(tmp_path: Path) -> None:
    (tmp_path / "big.py").write_text("x = 1\n" * 500)
    settings = _make_settings(max_repository_file_bytes=1024)

    with pytest.raises(RepositoryLimitError) as exc_info:
        validate_repository_resource_limits(tmp_path, settings)

    assert exc_info.value.status_code == 413
    assert exc_info.value.code == "REPOSITORY_FILE_TOO_LARGE"


def test_validate_repository_resource_limits_rejects_chunk_and_token_budget(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("\n".join(f"def fn_{i}():\n    return {i}" for i in range(10)))

    chunk_settings = _make_settings(max_repository_chunks=2)
    with pytest.raises(RepositoryLimitError) as chunk_exc:
        validate_repository_resource_limits(tmp_path, chunk_settings)
    assert chunk_exc.value.code == "REPOSITORY_CHUNK_LIMIT_EXCEEDED"

    # Estimate tokens is len(chunk.content) // 4; keep chunks allowed but token budget small
    (tmp_path / "a.py").write_text("def big():\n    return '" + ("a" * 3000) + "'\n")
    token_settings = _make_settings(
        max_repository_chunks=50,
        max_repository_embedding_tokens=500,
    )
    with pytest.raises(RepositoryLimitError) as token_exc:
        validate_repository_resource_limits(tmp_path, token_settings)
    assert token_exc.value.code == "REPOSITORY_TOKEN_BUDGET_EXCEEDED"


@pytest.mark.asyncio
async def test_ingest_repository_rejects_account_limit_before_clone() -> None:
    session = AsyncMock()
    user_id = uuid4()
    existing = [SimpleNamespace(id=uuid4()) for _ in range(3)]

    with (
        patch("app.services.repositories.get_repositories_for_user", return_value=existing),
        patch("app.services.repositories.clone_repository") as mock_clone,
        patch(
            "app.services.repositories.get_settings",
            return_value=_make_settings(max_repositories_per_user=3),
        ),
        pytest.raises(RepositoryLimitError) as exc_info,
    ):
        await ingest_repository(
            session=session,
            url="https://github.com/octocat/Hello-World",
            user_id=user_id,
        )

    assert exc_info.value.status_code == 422
    assert exc_info.value.code == "REPOSITORY_ACCOUNT_LIMIT_EXCEEDED"
    mock_clone.assert_not_called()


@pytest.mark.asyncio
async def test_hybrid_search_skips_vector_when_embedding_model_is_none() -> None:
    session = AsyncMock()
    repo_id = uuid4()
    repo = SimpleNamespace(id=repo_id, embedding_model=None)

    with (
        patch("app.services.hybrid_search.get_repository", return_value=repo),
        patch("app.services.hybrid_search.embed_chunks") as mock_embed,
        patch("app.services.hybrid_search.search_similar_code_chunks") as mock_vec,
    ):
        results = await hybrid_search(
            session=session,
            repository_id=repo_id,
            query="Where is auth?",
            settings=_make_settings(),
        )

    assert results == []
    mock_embed.assert_not_called()
    mock_vec.assert_not_called()


@pytest.mark.asyncio
async def test_answer_code_question_returns_unavailable_when_embeddings_absent() -> None:
    session = AsyncSession()
    repo_id = uuid4()
    repo = SimpleNamespace(id=repo_id, embedding_model=None)

    with (
        patch("app.services.reasoning.get_repository", return_value=repo),
        patch("app.services.reasoning.hybrid_search") as mock_hybrid,
        patch("app.services.reasoning.generate_chat_completion") as mock_llm,
    ):
        response = await answer_code_question(
            session=session,
            repository_id=repo_id,
            query="Explain the architecture",
            settings=_make_settings(),
        )

    assert response.retrieval_mode == "unavailable"
    assert response.sources == []
    assert response.citations == []
    assert "incomplete or not yet generated" in response.answer
    mock_hybrid.assert_not_called()
    mock_llm.assert_not_called()


@dataclass
class _FakeSourceChunk:
    file_path: str
    start_line: int
    end_line: int


def test_extract_citations_supports_groq_parenthesized_line_format() -> None:
    sources = [
        _FakeSourceChunk(
            file_path="src/schema/__init__.py",
            start_line=430,
            end_line=610,
        )
    ]
    answer = (
        "The schema exports are defined in `src/schema/__init__.py` (lines 437-600) "
        "and helper at src/schema/__init__.py (line 450), while "
        "`src/schema/__init__.py` (lines 700-710) is out of bounds."
    )

    citations = extract_and_validate_citations(answer=answer, sources=sources)
    assert len(citations) == 3
    assert citations[0].status == CitationStatus.VERIFIED
    assert citations[0].start_line == 437
    assert citations[0].end_line == 600
    assert citations[1].status == CitationStatus.VERIFIED
    assert citations[1].start_line == 450
    assert citations[1].end_line == 450
    assert citations[2].status == CitationStatus.OUT_OF_BOUNDS


@pytest.mark.asyncio
async def test_request_body_size_guard_rejects_oversized_content_length() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/v1/auth/login",
            content=b"{}",
            headers={"Content-Length": str(2 * 1024 * 1024), "Content-Type": "application/json"},
        )

    assert response.status_code == 413
    assert response.json()["code"] == "PAYLOAD_TOO_LARGE"


@pytest.mark.asyncio
async def test_readiness_endpoint_checks_database_and_settings() -> None:
    with patch("app.main.check_database", new_callable=AsyncMock) as mock_db:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/health/ready")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ready"
    mock_db.assert_awaited_once()

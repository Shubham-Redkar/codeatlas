import time
from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import Settings, get_settings
from ..database.repositories import get_repository
from ..llm import (
    DEFAULT_MAX_CONTEXT_CHARS,
    build_chat_messages,
    generate_chat_completion,
    get_prompt_included_results,
)
from .citation_validation import ValidatedCitation, extract_and_validate_citations
from .hybrid_search import HybridSearchResult, hybrid_search
from .quotas import reasoning_concurrency_guard, reserve_reasoning_quotas


@dataclass(frozen=True, slots=True)
class RetrievedSource:
    """Provenance and metadata for a retrieved code chunk supplied to the LLM."""

    file_path: str
    start_line: int
    end_line: int
    language: str
    symbol_name: str
    symbol_kind: str
    parent_name: str | None
    score: float
    rrf_score: float
    rerank_score: float | None
    vector_rank: int | None
    graph_rank: int | None
    vector_distance: float | None
    graph_depth: int | None
    graph_direction: str | None


@dataclass(frozen=True, slots=True)
class ReasoningResponse:
    """The result of answering a question about a repository using LLM reasoning."""

    answer: str
    sources: list[RetrievedSource]
    citations: list[ValidatedCitation] = field(default_factory=list)
    retrieval_mode: Literal["hybrid", "unavailable"] = "hybrid"


def _to_retrieved_source(result: HybridSearchResult) -> RetrievedSource:
    """Convert a HybridSearchResult to a decoupled, typed RetrievedSource."""
    chunk = result.chunk
    return RetrievedSource(
        file_path=chunk.file_path,
        start_line=chunk.start_line,
        end_line=chunk.end_line,
        language=chunk.language,
        symbol_name=chunk.symbol_name,
        symbol_kind=chunk.symbol_kind,
        parent_name=chunk.parent_name,
        score=result.score,
        rrf_score=result.rrf_score,
        rerank_score=result.rerank_score,
        vector_rank=result.vector_rank,
        graph_rank=result.graph_rank,
        vector_distance=result.vector_distance,
        graph_depth=result.graph_depth,
        graph_direction=result.graph_direction,
    )


async def answer_code_question(
    session: AsyncSession,
    repository_id: UUID,
    query: str,
    limit: int = 10,
    max_context_chars: int = DEFAULT_MAX_CONTEXT_CHARS,
    temperature: float = 0.0,
    settings: Settings | None = None,
    http_client: httpx.AsyncClient | None = None,
    user_id: UUID | None = None,
) -> ReasoningResponse:
    """Answer a user question about a repository using hybrid retrieval and LLM reasoning.

    Orchestrates:
    1. Hybrid code retrieval (vector + graph + code-aware reranking).
    2. Prompt construction with bounded character context budget.
    3. Ollama chat completion text generation.

    Args:
        session: Active async database session.
        repository_id: Repository UUID to query.
        query: Non-empty user question string.
        limit: Number of hybrid search results to retrieve (1-100). Defaults to 10.
        max_context_chars: Maximum character budget for context chunks. Defaults to 16,000.
        temperature: LLM sampling temperature. Defaults to 0.0 (deterministic).
        settings: Optional application settings; loaded from environment if omitted.

    Returns:
        ReasoningResponse containing the generated answer and retrieved source provenance.

    Raises:
        ValueError: If query or parameters are invalid.
        EmbeddingError: If embedding generation fails.
        LLMError: If LLM communication or response validation fails.
    """
    if not query or not query.strip():
        raise ValueError("query cannot be empty or whitespace-only.")

    clean_query = query.strip()
    app_settings = settings or get_settings()

    if type(session) is AsyncSession:
        repository = await get_repository(session, repository_id)
        if repository is not None and repository.embedding_model is None:
            return ReasoningResponse(
                answer=(
                    "Semantic search is currently unavailable for this repository because its code "
                    "embeddings are incomplete or not yet generated. You can still browse files in "
                    "the Code Explorer and inspect the Dependency Graph."
                ),
                sources=[],
                citations=[],
                retrieval_mode="unavailable",
            )
        await reserve_reasoning_quotas(
            session,
            user_id=user_id,
            query_text=clean_query,
            settings=app_settings,
        )

    async with reasoning_concurrency_guard(app_settings):
        effective_max_context_chars = (
            min(max_context_chars, app_settings.groq_max_context_chars)
            if app_settings.ai_llm_provider == "groq"
            else max_context_chars
        )
        reasoning_deadline = (
            time.monotonic() + app_settings.hosted_reasoning_deadline_seconds
            if (
                app_settings.ai_llm_provider == "groq"
                or app_settings.ai_embedding_provider == "gemini"
            )
            else None
        )

        # 1. Hybrid Retrieval
        if reasoning_deadline is not None:
            retrieval_results = await hybrid_search(
                session=session,
                repository_id=repository_id,
                query=clean_query,
                limit=limit,
                settings=app_settings,
                http_client=http_client,
                deadline_monotonic=reasoning_deadline,
            )
        else:
            retrieval_results = await hybrid_search(
                session=session,
                repository_id=repository_id,
                query=clean_query,
                limit=limit,
                settings=app_settings,
                http_client=http_client,
            )

        # 2. Prompt Construction & Prompt-Included Result Identification
        prompt_results = get_prompt_included_results(
            results=retrieval_results,
            max_context_chars=effective_max_context_chars,
        )
        messages = build_chat_messages(
            query=clean_query,
            results=retrieval_results,
            max_context_chars=effective_max_context_chars,
        )

        # 3. LLM Generation
        if reasoning_deadline is not None:
            answer = await generate_chat_completion(
                messages=messages,
                settings=app_settings,
                temperature=temperature,
                http_client=http_client,
                deadline_monotonic=reasoning_deadline,
            )
        elif http_client is not None:
            answer = await generate_chat_completion(
                messages=messages,
                settings=app_settings,
                temperature=temperature,
                http_client=http_client,
            )
        else:
            answer = await generate_chat_completion(
                messages=messages,
                settings=app_settings,
                temperature=temperature,
            )

        # 4. Construct Response Contract & Validate Citations
        sources = [_to_retrieved_source(res) for res in retrieval_results]
        prompt_sources = [_to_retrieved_source(res) for res in prompt_results]
        citations = extract_and_validate_citations(answer=answer, sources=prompt_sources)

        return ReasoningResponse(
            answer=answer,
            sources=sources,
            citations=citations,
        )

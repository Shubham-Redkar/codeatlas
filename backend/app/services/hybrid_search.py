from dataclasses import dataclass
from uuid import UUID

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import Settings, get_settings
from ..core.exceptions import EmbeddingResponseError
from ..database.models import CodeChunkRecord
from ..database.repositories import get_repository, search_similar_code_chunks
from ..retrieval import embed_chunks, get_embedding_identity
from .graph_search import GraphSearchResult, search_related_code_chunks


@dataclass(frozen=True, slots=True)
class HybridSearchResult:
    """A hybrid code retrieval result combining vector similarity and graph relationships."""

    chunk: CodeChunkRecord
    score: float
    rrf_score: float
    rerank_score: float | None
    vector_rank: int | None
    graph_rank: int | None
    vector_distance: float | None
    graph_depth: int | None
    graph_direction: str | None


def compute_rrf_scores(
    vector_results: list[tuple[CodeChunkRecord, float]],
    graph_results: list[GraphSearchResult],
    rrf_k: int = 60,
) -> list[HybridSearchResult]:
    """Fuse vector and graph retrieval rankings using Reciprocal Rank Fusion."""
    vector_map: dict[UUID, tuple[CodeChunkRecord, int, float]] = {}
    for idx, (chunk, distance) in enumerate(vector_results):
        vector_map[chunk.id] = (chunk, idx + 1, distance)

    graph_map: dict[UUID, tuple[CodeChunkRecord, int, int, str]] = {}
    for idx, item in enumerate(graph_results):
        graph_map[item.chunk.id] = (item.chunk, idx + 1, item.depth, item.direction)

    all_chunk_ids = list(dict.fromkeys(list(vector_map.keys()) + list(graph_map.keys())))

    fused: list[HybridSearchResult] = []
    for chunk_id in all_chunk_ids:
        score = 0.0
        v_entry = vector_map.get(chunk_id)
        g_entry = graph_map.get(chunk_id)

        if v_entry is None and g_entry is None:
            continue

        chunk = v_entry[0] if v_entry is not None else g_entry[0]  # type: ignore[index]

        if v_entry is not None:
            _, v_rank, v_dist = v_entry
            score += 1.0 / (rrf_k + v_rank)
            vector_rank: int | None = v_rank
            vector_dist: float | None = v_dist
        else:
            vector_rank = None
            vector_dist = None

        if g_entry is not None:
            _, g_rank, g_depth, g_dir = g_entry
            score += 1.0 / (rrf_k + g_rank)
            graph_rank: int | None = g_rank
            graph_depth: int | None = g_depth
            graph_dir: str | None = g_dir
        else:
            graph_rank = None
            graph_depth = None
            graph_dir = None

        fused.append(
            HybridSearchResult(
                chunk=chunk,
                score=score,
                rrf_score=score,
                rerank_score=None,
                vector_rank=vector_rank,
                graph_rank=graph_rank,
                vector_distance=vector_dist,
                graph_depth=graph_depth,
                graph_direction=graph_dir,
            )
        )

    # Sort deterministically:
    # 1. Higher score
    # 2. Both modalities before single modality
    # 3. Lower vector distance
    # 4. Lower graph depth
    # 5. File path
    # 6. Start line
    # 7. Chunk ID
    fused.sort(
        key=lambda item: (
            -item.score,
            0 if (item.vector_rank is not None and item.graph_rank is not None) else 1,
            item.vector_distance if item.vector_distance is not None else float("inf"),
            item.graph_depth if item.graph_depth is not None else float("inf"),
            item.chunk.file_path,
            item.chunk.start_line,
            str(item.chunk.id),
        )
    )

    return fused


async def hybrid_search(
    session: AsyncSession,
    repository_id: UUID,
    query: str,
    limit: int = 10,
    vector_limit: int = 20,
    graph_limit: int = 20,
    graph_depth: int = 1,
    rrf_k: int = 60,
    rerank: bool = True,
    settings: Settings | None = None,
    http_client: httpx.AsyncClient | None = None,
    deadline_monotonic: float | None = None,
) -> list[HybridSearchResult]:
    """Execute hybrid code retrieval combining vector similarity and graph relationships."""
    if not query or not query.strip():
        raise ValueError("query cannot be empty or whitespace-only.")

    if not isinstance(limit, int) or not (1 <= limit <= 100):
        raise ValueError(f"limit must be an integer between 1 and 100, got {limit}.")

    if not isinstance(vector_limit, int) or not (1 <= vector_limit <= 100):
        raise ValueError(f"vector_limit must be an integer between 1 and 100, got {vector_limit}.")

    if not isinstance(graph_limit, int) or not (1 <= graph_limit <= 100):
        raise ValueError(f"graph_limit must be an integer between 1 and 100, got {graph_limit}.")

    if not isinstance(graph_depth, int) or not (1 <= graph_depth <= 3):
        raise ValueError(f"graph_depth must be an integer between 1 and 3, got {graph_depth}.")

    if not isinstance(rrf_k, int) or not (1 <= rrf_k <= 1000):
        raise ValueError(f"rrf_k must be an integer between 1 and 1000, got {rrf_k}.")

    clean_query = query.strip()
    app_settings = settings or get_settings()

    repository = await get_repository(session, repository_id)
    if repository is not None:
        if repository.embedding_model is None:
            # Never run vector similarity search against partial or absent embeddings.
            return []
        expected_identity = get_embedding_identity(app_settings)
        if repository.embedding_model != expected_identity:
            raise EmbeddingResponseError(
                f"Repository embeddings ({repository.embedding_model}) are incompatible with "
                f"active embedding configuration ({expected_identity}). "
                "Reindex the repository before running semantic retrieval."
            )

    # 1. Generate query embedding
    if deadline_monotonic is not None:
        embeddings = await embed_chunks(
            [clean_query],
            app_settings,
            http_client=http_client,
            task_type="RETRIEVAL_QUERY",
            deadline_monotonic=deadline_monotonic,
        )
    else:
        embeddings = await embed_chunks(
            [clean_query],
            app_settings,
            http_client=http_client,
            task_type="RETRIEVAL_QUERY",
        )
    query_embedding = embeddings[0]

    # 2. Vector similarity search
    vector_results = await search_similar_code_chunks(
        session=session,
        repository_id=repository_id,
        query_embedding=query_embedding,
        limit=vector_limit,
    )

    if not vector_results:
        return []

    # 3. Graph search using vector results as seeds
    seed_chunk_ids = [chunk.id for chunk, _ in vector_results]
    graph_results = await search_related_code_chunks(
        session=session,
        repository_id=repository_id,
        seed_chunk_ids=seed_chunk_ids,
        max_depth=graph_depth,
        direction="both",
        limit=graph_limit,
    )

    # 4. Fuse rankings with Reciprocal Rank Fusion
    fused_results = compute_rrf_scores(vector_results, graph_results, rrf_k=rrf_k)

    # 5. Optional reranking stage
    if rerank and fused_results:
        from .reranking import rerank_hybrid_results

        return rerank_hybrid_results(query=clean_query, candidates=fused_results, limit=limit)

    return fused_results[:limit]

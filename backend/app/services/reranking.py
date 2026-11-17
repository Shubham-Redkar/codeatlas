from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .hybrid_search import HybridSearchResult

_CAMEL_RE = re.compile(r"([a-z0-9])([A-Z])")
_PUNCT_RE = re.compile(r"[^a-zA-Z0-9_]")

COMMON_PATH_SEGMENTS = frozenset(
    {
        "src",
        "app",
        "lib",
        "test",
        "tests",
        "backend",
        "frontend",
        "py",
        "js",
        "ts",
        "jsx",
        "tsx",
    }
)


def tokenize_code_query(query: str) -> set[str]:
    """Tokenize a search query into normalized lowercase code terms.

    Supports snake_case, camelCase, identifiers, and cleans punctuation.
    """
    if not query or not query.strip():
        return set()

    # Replace punctuation characters (except underscore) with spaces
    cleaned = _PUNCT_RE.sub(" ", query)

    tokens: set[str] = set()

    # Add raw words lowercased
    for raw in cleaned.split():
        lower = raw.lower()
        tokens.add(lower)
        if "_" in lower:
            tokens.add(lower.replace("_", ""))
            for part in lower.split("_"):
                if part:
                    tokens.add(part)

    # Split CamelCase transitions
    split_camel = _CAMEL_RE.sub(r"\1 \2", cleaned)
    for word in split_camel.split():
        lower = word.lower()
        tokens.add(lower)
        if "_" in lower:
            tokens.add(lower.replace("_", ""))
            for part in lower.split("_"):
                if part:
                    tokens.add(part)

    return {t for t in tokens if len(t) >= 2 or t.isalnum()}


def rerank_hybrid_results(
    query: str,
    candidates: list[HybridSearchResult],
    limit: int = 10,
) -> list[HybridSearchResult]:
    """Rerank hybrid retrieval candidates using code-aware structural and lexical signals.

    Calculates a bounded boost: 0 <= rerank_score <= 0.3 * rrf_score.
    The final score is: score = rrf_score + rerank_score.
    Returns no more than `limit` candidates, deterministically ordered.
    """
    from .hybrid_search import HybridSearchResult

    if not query or not query.strip():
        raise ValueError("query cannot be empty or whitespace-only.")

    if not isinstance(limit, int) or not (1 <= limit <= 100):
        raise ValueError(f"limit must be an integer between 1 and 100, got {limit}.")

    if not candidates:
        return []

    clean_query = query.strip()
    clean_lower = clean_query.lower()
    clean_snake = clean_lower.replace(" ", "_")
    query_tokens = tokenize_code_query(clean_query)

    reranked: list[HybridSearchResult] = []

    for item in candidates:
        boost_fraction = 0.0

        # A. Exact & Partial Symbol-Name Match (Weight up to 0.40)
        if item.chunk.symbol_name:
            sym_raw = item.chunk.symbol_name
            sym_lower = sym_raw.lower()
            sym_tokens = tokenize_code_query(sym_raw)
            sym_words = {w for w in sym_tokens if "_" not in w and len(w) > 1}
            if clean_lower == sym_lower or clean_snake == sym_lower:
                boost_fraction += 0.40
            elif sym_words and sym_words.issubset(query_tokens):
                boost_fraction += 0.30
            elif sym_tokens and query_tokens:
                overlap = len(query_tokens & sym_tokens) / len(sym_tokens)
                boost_fraction += 0.20 * overlap

        # B. Parent Symbol Match (Weight up to 0.15)
        if item.chunk.parent_name:
            parent_raw = item.chunk.parent_name
            parent_lower = parent_raw.lower()
            parent_tokens = tokenize_code_query(parent_raw)
            parent_words = {w for w in parent_tokens if "_" not in w and len(w) > 1}
            if (
                clean_lower == parent_lower
                or clean_snake == parent_lower
                or (parent_words and parent_words.issubset(query_tokens))
            ):
                boost_fraction += 0.15
            elif parent_tokens and query_tokens:
                overlap = len(query_tokens & parent_tokens) / len(parent_tokens)
                boost_fraction += 0.10 * overlap

        # C. File Path Relevance (Weight up to 0.15)
        path_tokens = tokenize_code_query(item.chunk.file_path) - COMMON_PATH_SEGMENTS
        if path_tokens and query_tokens:
            matching_path_tokens = query_tokens & path_tokens
            if matching_path_tokens:
                boost_fraction += min(0.15, 0.05 * len(matching_path_tokens))

        # D. Graph Proximity (Weight up to 0.15)
        if item.graph_depth is not None:
            if item.graph_depth == 1:
                boost_fraction += 0.15
            elif item.graph_depth == 2:
                boost_fraction += 0.08
            elif item.graph_depth == 3:
                boost_fraction += 0.04

        # E. Dual-Modality Agreement (Weight up to 0.15)
        if item.vector_rank is not None and item.graph_rank is not None:
            boost_fraction += 0.15

        # Bounded between 0.0 and 1.0
        normalized_boost = min(1.0, max(0.0, boost_fraction))
        rerank_score = 0.3 * item.rrf_score * normalized_boost
        final_score = item.rrf_score + rerank_score

        reranked.append(
            HybridSearchResult(
                chunk=item.chunk,
                score=final_score,
                rrf_score=item.rrf_score,
                rerank_score=rerank_score,
                vector_rank=item.vector_rank,
                graph_rank=item.graph_rank,
                vector_distance=item.vector_distance,
                graph_depth=item.graph_depth,
                graph_direction=item.graph_direction,
            )
        )

    def sort_key(item: HybridSearchResult) -> tuple[object, ...]:
        is_exact = (
            clean_lower == item.chunk.symbol_name.lower()
            or clean_snake == item.chunk.symbol_name.lower()
        )
        is_dual = item.vector_rank is not None and item.graph_rank is not None

        return (
            -item.score,
            -item.rrf_score,
            0 if is_exact else 1,
            0 if is_dual else 1,
            item.graph_depth if item.graph_depth is not None else float("inf"),
            item.chunk.file_path,
            item.chunk.start_line,
            str(item.chunk.id),
        )

    reranked.sort(key=sort_key)
    return reranked[:limit]

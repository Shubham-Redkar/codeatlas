from uuid import UUID, uuid4

import pytest

from app.database.models import CodeChunkRecord
from app.services.hybrid_search import HybridSearchResult
from app.services.reranking import (
    rerank_hybrid_results,
    tokenize_code_query,
)


def make_chunk_record(
    chunk_id: UUID,
    file_path: str = "src/services/user.py",
    symbol_name: str = "get_user",
    symbol_kind: str = "function",
    parent_name: str | None = None,
    start_line: int = 1,
) -> CodeChunkRecord:
    return CodeChunkRecord(
        id=chunk_id,
        repository_file_id=uuid4(),
        file_path=file_path,
        language="python",
        content=f"def {symbol_name}(): pass",
        start_byte=0,
        end_byte=100,
        start_line=start_line,
        end_line=start_line + 5,
        symbol_name=symbol_name,
        symbol_kind=symbol_kind,
        parent_name=parent_name,
    )


def make_hybrid_result(
    chunk: CodeChunkRecord,
    rrf_score: float = 0.03,
    vector_rank: int | None = 1,
    graph_rank: int | None = None,
    vector_distance: float | None = 0.1,
    graph_depth: int | None = None,
    graph_direction: str | None = None,
) -> HybridSearchResult:
    return HybridSearchResult(
        chunk=chunk,
        score=rrf_score,
        rrf_score=rrf_score,
        rerank_score=None,
        vector_rank=vector_rank,
        graph_rank=graph_rank,
        vector_distance=vector_distance,
        graph_depth=graph_depth,
        graph_direction=graph_direction,
    )


# ============================================================================
# 1. Tokenization Tests
# ============================================================================


def test_tokenize_code_query_lowercase_normalization() -> None:
    tokens = tokenize_code_query("Search Similar CODE Chunks")
    assert "search" in tokens
    assert "similar" in tokens
    assert "code" in tokens
    assert "chunks" in tokens


def test_tokenize_code_query_snake_case() -> None:
    tokens = tokenize_code_query("search_similar_code_chunks")
    assert "search" in tokens
    assert "similar" in tokens
    assert "code" in tokens
    assert "chunks" in tokens
    assert "search_similar_code_chunks" in tokens


def test_tokenize_code_query_camel_case() -> None:
    tokens = tokenize_code_query("searchSimilarCodeChunks")
    assert "search" in tokens
    assert "similar" in tokens
    assert "code" in tokens
    assert "chunks" in tokens
    assert "searchsimilarcodechunks" in tokens


def test_tokenize_code_query_punctuation() -> None:
    tokens = tokenize_code_query("calc.total(items) -> int: return # test")
    assert "calc" in tokens
    assert "total" in tokens
    assert "items" in tokens
    assert "int" in tokens
    assert "return" in tokens
    assert "test" in tokens
    # Punctuation characters must not be tokens
    assert "(" not in tokens
    assert "->" not in tokens


def test_tokenize_code_query_empty_or_whitespace() -> None:
    assert tokenize_code_query("") == set()
    assert tokenize_code_query("   \t\n  ") == set()


# ============================================================================
# 2. Validation Tests
# ============================================================================


def test_rerank_hybrid_results_invalid_query_raises() -> None:
    with pytest.raises(ValueError, match="query cannot be empty or whitespace-only"):
        rerank_hybrid_results("", [])

    with pytest.raises(ValueError, match="query cannot be empty or whitespace-only"):
        rerank_hybrid_results("   \n\t  ", [])


def test_rerank_hybrid_results_invalid_limit_raises() -> None:
    with pytest.raises(ValueError, match="limit must be an integer between 1 and 100"):
        rerank_hybrid_results("query", [], limit=0)

    with pytest.raises(ValueError, match="limit must be an integer between 1 and 100"):
        rerank_hybrid_results("query", [], limit=101)


# ============================================================================
# 3. Scoring and Feature Tests
# ============================================================================


def test_exact_symbol_name_matches_receive_stronger_boost() -> None:
    chunk_exact = make_chunk_record(uuid4(), symbol_name="calculate_total")
    chunk_partial = make_chunk_record(uuid4(), symbol_name="calculate_tax")
    chunk_unrelated = make_chunk_record(uuid4(), symbol_name="render_template")

    res_exact = make_hybrid_result(chunk_exact, rrf_score=0.03)
    res_partial = make_hybrid_result(chunk_partial, rrf_score=0.03)
    res_unrelated = make_hybrid_result(chunk_unrelated, rrf_score=0.03)

    results = rerank_hybrid_results(
        query="calculate_total",
        candidates=[res_unrelated, res_partial, res_exact],
    )

    assert results[0].chunk.id == chunk_exact.id
    assert results[1].chunk.id == chunk_partial.id
    assert results[2].chunk.id == chunk_unrelated.id
    assert results[0].rerank_score is not None
    assert results[1].rerank_score is not None
    assert results[0].rerank_score > results[1].rerank_score


def test_parent_symbol_matches_receive_boost() -> None:
    chunk_with_parent = make_chunk_record(
        uuid4(), symbol_name="execute", parent_name="PaymentService"
    )
    chunk_without_parent = make_chunk_record(
        uuid4(), symbol_name="execute", parent_name="OtherService"
    )

    res_match = make_hybrid_result(chunk_with_parent, rrf_score=0.03)
    res_other = make_hybrid_result(chunk_without_parent, rrf_score=0.03)

    results = rerank_hybrid_results(
        query="payment service execute",
        candidates=[res_other, res_match],
    )

    assert results[0].chunk.id == chunk_with_parent.id
    assert results[0].rerank_score is not None
    assert results[1].rerank_score is not None
    assert results[0].rerank_score > results[1].rerank_score


def test_file_path_relevance_and_common_token_handling() -> None:
    chunk_path_match = make_chunk_record(
        uuid4(), file_path="backend/app/auth/tokens.py", symbol_name="verify"
    )
    chunk_generic_path = make_chunk_record(
        uuid4(), file_path="backend/app/common/utils.py", symbol_name="verify"
    )

    res_auth = make_hybrid_result(chunk_path_match, rrf_score=0.03)
    res_generic = make_hybrid_result(chunk_generic_path, rrf_score=0.03)

    # "auth" is in path for chunk_path_match; common tokens "app", "py" shouldn't overwhelm
    results = rerank_hybrid_results(
        query="auth verify",
        candidates=[res_generic, res_auth],
    )

    assert results[0].chunk.id == chunk_path_match.id
    assert results[0].rerank_score is not None
    assert results[1].rerank_score is not None
    assert results[0].rerank_score > results[1].rerank_score


def test_graph_depth_proximity_weighting() -> None:
    chunk_d1 = make_chunk_record(uuid4(), symbol_name="helper_one")
    chunk_d2 = make_chunk_record(uuid4(), symbol_name="helper_two")
    chunk_d3 = make_chunk_record(uuid4(), symbol_name="helper_three")

    res_d1 = make_hybrid_result(chunk_d1, rrf_score=0.03, graph_rank=1, graph_depth=1)
    res_d2 = make_hybrid_result(chunk_d2, rrf_score=0.03, graph_rank=2, graph_depth=2)
    res_d3 = make_hybrid_result(chunk_d3, rrf_score=0.03, graph_rank=3, graph_depth=3)

    results = rerank_hybrid_results(
        query="helper",
        candidates=[res_d3, res_d2, res_d1],
    )

    assert results[0].chunk.id == chunk_d1.id
    assert results[1].chunk.id == chunk_d2.id
    assert results[2].chunk.id == chunk_d3.id
    assert results[0].rerank_score is not None
    assert results[1].rerank_score is not None
    assert results[2].rerank_score is not None
    assert results[0].rerank_score > results[1].rerank_score > results[2].rerank_score


def test_dual_modality_agreement_boost() -> None:
    chunk_dual = make_chunk_record(uuid4(), symbol_name="process")
    chunk_single = make_chunk_record(uuid4(), symbol_name="process")

    res_dual = make_hybrid_result(
        chunk_dual, rrf_score=0.03, vector_rank=1, graph_rank=1, graph_depth=1
    )
    res_single = make_hybrid_result(
        chunk_single, rrf_score=0.03, vector_rank=1, graph_rank=None, graph_depth=None
    )

    results = rerank_hybrid_results(
        query="process",
        candidates=[res_single, res_dual],
    )

    assert results[0].chunk.id == chunk_dual.id
    assert results[0].rerank_score is not None
    assert results[1].rerank_score is not None
    assert results[0].rerank_score > results[1].rerank_score


def test_rerank_score_never_exceeds_thirty_percent_of_rrf_score() -> None:
    # Give all maximum possible matches: exact symbol, parent, path, depth 1, dual modality
    chunk = make_chunk_record(
        uuid4(),
        file_path="src/payments/processor.py",
        symbol_name="process_payment",
        parent_name="PaymentProcessor",
    )
    rrf_score = 0.05
    candidate = make_hybrid_result(
        chunk,
        rrf_score=rrf_score,
        vector_rank=1,
        graph_rank=1,
        graph_depth=1,
    )

    results = rerank_hybrid_results(
        query="payments processor PaymentProcessor process_payment",
        candidates=[candidate],
    )

    assert len(results) == 1
    res = results[0]
    assert res.rerank_score is not None
    assert 0.0 <= res.rerank_score <= 0.3 * rrf_score + 1e-9
    assert pytest.approx(res.score) == res.rrf_score + res.rerank_score


# ============================================================================
# 4. Result Handling & Determinism Tests
# ============================================================================


def test_rerank_hybrid_results_empty_and_single_candidate() -> None:
    assert rerank_hybrid_results("query", []) == []

    chunk = make_chunk_record(uuid4())
    candidate = make_hybrid_result(chunk, rrf_score=0.02)
    results = rerank_hybrid_results("query", [candidate])
    assert len(results) == 1
    assert results[0].chunk.id == chunk.id
    assert results[0].rrf_score == 0.02


def test_rerank_hybrid_results_enforces_limit() -> None:
    candidates = [
        make_hybrid_result(make_chunk_record(uuid4(), start_line=i), rrf_score=0.01 * (i + 1))
        for i in range(10)
    ]
    results = rerank_hybrid_results("query", candidates, limit=4)
    assert len(results) == 4


def test_input_candidates_are_not_mutated() -> None:
    chunk = make_chunk_record(uuid4())
    candidate = make_hybrid_result(chunk, rrf_score=0.03)

    results = rerank_hybrid_results("query", [candidate])

    assert candidate.rerank_score is None
    assert candidate.score == 0.03
    assert results[0] is not candidate
    assert results[0].rerank_score is not None


def test_provenance_is_preserved() -> None:
    chunk = make_chunk_record(uuid4())
    candidate = make_hybrid_result(
        chunk,
        rrf_score=0.03,
        vector_rank=2,
        graph_rank=3,
        vector_distance=0.25,
        graph_depth=2,
        graph_direction="incoming",
    )

    results = rerank_hybrid_results("query", [candidate])

    res = results[0]
    assert res.chunk == chunk
    assert res.rrf_score == 0.03
    assert res.vector_rank == 2
    assert res.graph_rank == 3
    assert res.vector_distance == 0.25
    assert res.graph_depth == 2
    assert res.graph_direction == "incoming"


def test_deterministic_tie_breaking() -> None:
    chunk_a = make_chunk_record(
        UUID("00000000-0000-0000-0000-000000000001"),
        file_path="src/a.py",
        symbol_name="same_fn",
        start_line=1,
    )
    chunk_b = make_chunk_record(
        UUID("00000000-0000-0000-0000-000000000002"),
        file_path="src/b.py",
        symbol_name="same_fn",
        start_line=1,
    )

    res_a = make_hybrid_result(chunk_a, rrf_score=0.03)
    res_b = make_hybrid_result(chunk_b, rrf_score=0.03)

    results1 = rerank_hybrid_results("query", [res_a, res_b])
    results2 = rerank_hybrid_results("query", [res_b, res_a])

    assert [r.chunk.id for r in results1] == [chunk_a.id, chunk_b.id]
    assert [r.chunk.id for r in results2] == [chunk_a.id, chunk_b.id]

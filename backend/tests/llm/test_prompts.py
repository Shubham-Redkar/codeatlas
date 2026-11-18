from uuid import uuid4

import pytest

from app.database.models import CodeChunkRecord
from app.llm.prompts import (
    DEFAULT_MAX_CONTEXT_CHARS,
    SYSTEM_PROMPT,
    build_chat_messages,
    get_prompt_included_results,
    select_context_chunks,
)
from app.services.hybrid_search import HybridSearchResult


def make_chunk_record(
    file_path: str = "src/services/user.py",
    symbol_name: str = "get_user",
    symbol_kind: str = "function",
    parent_name: str | None = None,
    language: str = "python",
    start_line: int = 1,
    end_line: int = 15,
    content: str = "def get_user(user_id: int):\n    return db.query(user_id)",
) -> CodeChunkRecord:
    return CodeChunkRecord(
        id=uuid4(),
        repository_file_id=uuid4(),
        file_path=file_path,
        language=language,
        content=content,
        start_byte=0,
        end_byte=len(content.encode("utf-8")),
        start_line=start_line,
        end_line=end_line,
        symbol_name=symbol_name,
        symbol_kind=symbol_kind,
        parent_name=parent_name,
    )


def make_hybrid_result(
    chunk: CodeChunkRecord,
    score: float = 0.035,
    rrf_score: float = 0.030,
    rerank_score: float | None = 0.005,
    vector_rank: int | None = 1,
    graph_rank: int | None = 2,
    vector_distance: float | None = 0.15,
    graph_depth: int | None = 1,
    graph_direction: str | None = "both",
) -> HybridSearchResult:
    return HybridSearchResult(
        chunk=chunk,
        score=score,
        rrf_score=rrf_score,
        rerank_score=rerank_score,
        vector_rank=vector_rank,
        graph_rank=graph_rank,
        vector_distance=vector_distance,
        graph_depth=graph_depth,
        graph_direction=graph_direction,
    )


# ============================================================================
# 1. Structure and System Instructions
# ============================================================================


def test_default_max_context_chars_constant() -> None:
    assert DEFAULT_MAX_CONTEXT_CHARS == 16000


def test_build_chat_messages_structure() -> None:
    query = "Where is user authentication defined?"
    chunk = make_chunk_record()
    result = make_hybrid_result(chunk)

    messages = build_chat_messages(query=query, results=[result])

    assert len(messages) == 2
    assert messages[0]["role"] == "system"
    assert messages[1]["role"] == "user"
    assert messages[0]["content"] == SYSTEM_PROMPT


def test_system_prompt_contains_safety_and_grounding_instructions() -> None:
    # Must instruct the model not to invent details, cite files/lines,
    # admit insufficiency, and treat code as untrusted data
    assert "CodeAtlas" in SYSTEM_PROMPT
    assert "untrusted data" in SYSTEM_PROMPT.lower()
    assert "insufficient" in SYSTEM_PROMPT.lower()
    assert "cite" in SYSTEM_PROMPT.lower() or "file paths" in SYSTEM_PROMPT.lower()


# ============================================================================
# 2. Query Preservation & Metadata Formatting
# ============================================================================


def test_build_chat_messages_preserves_query() -> None:
    query = "How does OrderService handle payment failure?"
    chunk = make_chunk_record()
    result = make_hybrid_result(chunk)

    messages = build_chat_messages(query=query, results=[result])
    user_content = messages[1]["content"]

    assert query in user_content


def test_build_chat_messages_formats_file_path_lines_and_language() -> None:
    chunk = make_chunk_record(
        file_path="backend/app/auth.py",
        language="python",
        start_line=12,
        end_line=45,
        content="def authenticate(): pass",
    )
    result = make_hybrid_result(chunk)

    messages = build_chat_messages(query="auth check", results=[result])
    user_content = messages[1]["content"]

    assert "backend/app/auth.py" in user_content
    assert "12" in user_content
    assert "45" in user_content
    assert "python" in user_content
    assert "def authenticate(): pass" in user_content


def test_build_chat_messages_formats_symbol_and_parent_metadata() -> None:
    chunk_with_parent = make_chunk_record(
        symbol_name="login",
        symbol_kind="method",
        parent_name="AuthController",
    )
    result_with_parent = make_hybrid_result(chunk_with_parent)

    messages = build_chat_messages(query="login method", results=[result_with_parent])
    user_content = messages[1]["content"]

    assert "login" in user_content
    assert "method" in user_content
    assert "AuthController" in user_content

    # Without parent
    chunk_no_parent = make_chunk_record(
        symbol_name="top_level_func",
        symbol_kind="function",
        parent_name=None,
    )
    result_no_parent = make_hybrid_result(chunk_no_parent)
    messages_no_parent = build_chat_messages(query="top func", results=[result_no_parent])
    user_content_no_parent = messages_no_parent[1]["content"]

    assert "top_level_func" in user_content_no_parent
    assert "function" in user_content_no_parent


# ============================================================================
# 3. Provenance and Ordering
# ============================================================================


def test_build_chat_messages_preserves_provenance_information() -> None:
    chunk = make_chunk_record()
    result = make_hybrid_result(
        chunk,
        score=0.0452,
        rrf_score=0.0350,
        rerank_score=0.0102,
        vector_rank=1,
        graph_rank=3,
        vector_distance=0.12,
        graph_depth=2,
    )

    messages = build_chat_messages(query="test", results=[result])
    user_content = messages[1]["content"]

    assert "0.0452" in user_content
    assert "Vector Rank" in user_content or "vector_rank" in user_content
    assert "Graph Rank" in user_content or "graph_rank" in user_content
    assert "Depth" in user_content or "depth" in user_content


def test_build_chat_messages_preserves_ranking_order() -> None:
    chunk1 = make_chunk_record(file_path="src/first.py", symbol_name="first_func")
    chunk2 = make_chunk_record(file_path="src/second.py", symbol_name="second_func")
    chunk3 = make_chunk_record(file_path="src/third.py", symbol_name="third_func")

    r1 = make_hybrid_result(chunk1, score=0.05)
    r2 = make_hybrid_result(chunk2, score=0.03)
    r3 = make_hybrid_result(chunk3, score=0.01)

    messages = build_chat_messages(query="order test", results=[r1, r2, r3])
    user_content = messages[1]["content"]

    pos1 = user_content.find("src/first.py")
    pos2 = user_content.find("src/second.py")
    pos3 = user_content.find("src/third.py")

    assert pos1 != -1 and pos2 != -1 and pos3 != -1
    assert pos1 < pos2 < pos3


# ============================================================================
# 4. Empty Results and Edge Cases
# ============================================================================


def test_build_chat_messages_handles_empty_results() -> None:
    query = "Find something non-existent"
    messages = build_chat_messages(query=query, results=[])

    assert len(messages) == 2
    user_content = messages[1]["content"]
    assert query in user_content
    assert "No relevant code" in user_content or "No retrieved code" in user_content


def test_build_chat_messages_empty_or_whitespace_query_raises() -> None:
    with pytest.raises(ValueError, match="query cannot be empty or whitespace-only"):
        build_chat_messages(query="", results=[])

    with pytest.raises(ValueError, match="query cannot be empty or whitespace-only"):
        build_chat_messages(query="   \n\t  ", results=[])


def test_build_chat_messages_invalid_budget_raises() -> None:
    chunk = make_chunk_record()
    result = make_hybrid_result(chunk)

    with pytest.raises(ValueError, match="max_context_chars must be greater than zero"):
        build_chat_messages(query="test", results=[result], max_context_chars=0)

    with pytest.raises(ValueError, match="max_context_chars must be greater than zero"):
        build_chat_messages(query="test", results=[result], max_context_chars=-100)


# ============================================================================
# 5. Context Budgeting and Omission
# ============================================================================


def test_build_chat_messages_enforces_context_budget() -> None:
    chunk1 = make_chunk_record(file_path="src/a.py", content="A" * 200)
    chunk2 = make_chunk_record(file_path="src/b.py", content="B" * 200)
    chunk3 = make_chunk_record(file_path="src/c.py", content="C" * 200)

    r1 = make_hybrid_result(chunk1, score=0.09)
    r2 = make_hybrid_result(chunk2, score=0.08)
    r3 = make_hybrid_result(chunk3, score=0.07)

    # Allow enough budget for roughly 1 chunk plus formatting (~450 chars)
    messages = build_chat_messages(
        query="budget test",
        results=[r1, r2, r3],
        max_context_chars=450,
    )
    user_content = messages[1]["content"]

    assert "src/a.py" in user_content
    # r2 and r3 should be omitted due to budget
    assert "omitted due to context budget" in user_content.lower()


def test_build_chat_messages_skips_large_chunk_and_includes_subsequent_small_chunk() -> None:
    # Chunk 1: small (fits)
    chunk1 = make_chunk_record(file_path="src/small1.py", content="small 1")
    # Chunk 2: large (exceeds remaining budget)
    chunk2 = make_chunk_record(file_path="src/huge.py", content="H" * 500)
    # Chunk 3: small (fits in remaining budget after chunk 2 is skipped)
    chunk3 = make_chunk_record(file_path="src/small2.py", content="small 2")

    r1 = make_hybrid_result(chunk1, score=0.09)
    r2 = make_hybrid_result(chunk2, score=0.08)
    r3 = make_hybrid_result(chunk3, score=0.07)

    # Budget big enough for chunk1 and chunk3, but not chunk1 + chunk2
    # chunk1 takes ~280 chars, chunk3 takes ~280 chars => ~600 chars total needed
    messages = build_chat_messages(
        query="skip test",
        results=[r1, r2, r3],
        max_context_chars=650,
    )
    user_content = messages[1]["content"]

    assert "src/small1.py" in user_content
    assert "src/huge.py" not in user_content
    assert "src/small2.py" in user_content
    assert "omitted due to context budget" in user_content.lower()


def test_build_chat_messages_deterministic_output() -> None:
    chunk1 = make_chunk_record(file_path="src/first.py")
    chunk2 = make_chunk_record(file_path="src/second.py")
    r1 = make_hybrid_result(chunk1, score=0.05)
    r2 = make_hybrid_result(chunk2, score=0.03)

    msg1 = build_chat_messages(query="deterministic test", results=[r1, r2])
    msg2 = build_chat_messages(query="deterministic test", results=[r1, r2])

    assert msg1 == msg2


def test_select_context_chunks_and_get_prompt_included_results() -> None:
    chunk1 = make_chunk_record(file_path="src/small1.py", content="small 1")
    chunk2 = make_chunk_record(file_path="src/huge.py", content="H" * 500)
    chunk3 = make_chunk_record(file_path="src/small2.py", content="small 2")

    r1 = make_hybrid_result(chunk1, score=0.09)
    r2 = make_hybrid_result(chunk2, score=0.08)
    r3 = make_hybrid_result(chunk3, score=0.07)

    included, omitted_count = select_context_chunks([r1, r2, r3], max_context_chars=650)
    assert len(included) == 2
    assert omitted_count == 1
    assert [item[0].chunk.file_path for item in included] == ["src/small1.py", "src/small2.py"]

    included_results = get_prompt_included_results([r1, r2, r3], max_context_chars=650)
    assert len(included_results) == 2
    assert [r.chunk.file_path for r in included_results] == ["src/small1.py", "src/small2.py"]

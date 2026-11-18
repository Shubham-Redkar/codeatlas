import copy

from app.services.citation_validation import (
    CitationStatus,
    ValidatedCitation,
    extract_and_validate_citations,
    validate_citations,
)
from app.services.reasoning import RetrievedSource


def make_source(
    file_path: str = "src/auth/service.py",
    start_line: int = 10,
    end_line: int = 50,
    symbol_name: str = "AuthService",
    symbol_kind: str = "class",
) -> RetrievedSource:
    return RetrievedSource(
        file_path=file_path,
        start_line=start_line,
        end_line=end_line,
        language="python",
        symbol_name=symbol_name,
        symbol_kind=symbol_kind,
        parent_name=None,
        score=0.05,
        rrf_score=0.04,
        rerank_score=0.01,
        vector_rank=1,
        graph_rank=1,
        vector_distance=0.1,
        graph_depth=1,
        graph_direction="both",
    )


def test_extract_backtick_wrapped_citation():
    answer = "Authentication is handled in `src/auth/service.py:10-25`."
    source = make_source("src/auth/service.py", 10, 50)

    citations = extract_and_validate_citations(answer, [source])

    assert len(citations) == 1
    cit = citations[0]
    assert isinstance(cit, ValidatedCitation)
    assert cit.raw_text == "`src/auth/service.py:10-25`"
    assert cit.file_path == "src/auth/service.py"
    assert cit.start_line == 10
    assert cit.end_line == 25
    assert cit.status == CitationStatus.VERIFIED
    assert cit.matched_source_path == "src/auth/service.py"


def test_extract_bare_citation():
    answer = "Authentication is handled in src/auth/service.py:10-25 for logins."
    source = make_source("src/auth/service.py", 10, 50)

    citations = extract_and_validate_citations(answer, [source])

    assert len(citations) == 1
    cit = citations[0]
    assert cit.raw_text == "src/auth/service.py:10-25"
    assert cit.file_path == "src/auth/service.py"
    assert cit.start_line == 10
    assert cit.end_line == 25
    assert cit.status == CitationStatus.VERIFIED
    assert cit.matched_source_path == "src/auth/service.py"


def test_extract_single_line_citation():
    answer = "The entry point is located at `src/auth/service.py:15`."
    source = make_source("src/auth/service.py", 10, 50)

    citations = extract_and_validate_citations(answer, [source])

    assert len(citations) == 1
    cit = citations[0]
    assert cit.raw_text == "`src/auth/service.py:15`"
    assert cit.file_path == "src/auth/service.py"
    assert cit.start_line == 15
    assert cit.end_line == 15
    assert cit.status == CitationStatus.VERIFIED
    assert cit.matched_source_path == "src/auth/service.py"


def test_extract_multiple_citations():
    answer = (
        "Check `src/auth/service.py:10-25` for logic and "
        "src/auth/models.py:30-40 for user definitions."
    )
    s1 = make_source("src/auth/service.py", 10, 50)
    s2 = make_source("src/auth/models.py", 1, 100)

    citations = extract_and_validate_citations(answer, [s1, s2])

    assert len(citations) == 2
    assert citations[0].file_path == "src/auth/service.py"
    assert citations[0].status == CitationStatus.VERIFIED
    assert citations[0].matched_source_path == "src/auth/service.py"

    assert citations[1].file_path == "src/auth/models.py"
    assert citations[1].status == CitationStatus.VERIFIED
    assert citations[1].matched_source_path == "src/auth/models.py"


def test_exact_path_match():
    answer = "See `backend/app/main.py:5-20`."
    source = make_source("backend/app/main.py", 1, 50)

    citations = extract_and_validate_citations(answer, [source])

    assert len(citations) == 1
    assert citations[0].status == CitationStatus.VERIFIED
    assert citations[0].matched_source_path == "backend/app/main.py"


def test_valid_sub_range():
    answer = "Function body is at `src/auth/service.py:20-30`."
    source = make_source("src/auth/service.py", 10, 50)

    citations = extract_and_validate_citations(answer, [source])

    assert len(citations) == 1
    assert citations[0].status == CitationStatus.VERIFIED
    assert citations[0].start_line == 20
    assert citations[0].end_line == 30


def test_citation_outside_retrieved_line_range():
    answer = "See `src/auth/service.py:60-80`."
    source = make_source("src/auth/service.py", 10, 50)

    citations = extract_and_validate_citations(answer, [source])

    assert len(citations) == 1
    cit = citations[0]
    assert cit.status == CitationStatus.OUT_OF_BOUNDS
    assert cit.matched_source_path == "src/auth/service.py"


def test_citation_partially_outside_retrieved_line_range():
    s = make_source("src/auth/service.py", 10, 50)

    # Starts before chunk start
    c1 = extract_and_validate_citations("`src/auth/service.py:5-25`", [s])
    assert c1[0].status == CitationStatus.OUT_OF_BOUNDS
    assert c1[0].matched_source_path == "src/auth/service.py"

    # Ends after chunk end
    c2 = extract_and_validate_citations("`src/auth/service.py:40-60`", [s])
    assert c2[0].status == CitationStatus.OUT_OF_BOUNDS
    assert c2[0].matched_source_path == "src/auth/service.py"

    # Enclosing chunk
    c3 = extract_and_validate_citations("`src/auth/service.py:5-60`", [s])
    assert c3[0].status == CitationStatus.OUT_OF_BOUNDS
    assert c3[0].matched_source_path == "src/auth/service.py"


def test_unretrieved_file():
    answer = "Config is loaded in `src/config/loader.py:10-20`."
    source = make_source("src/auth/service.py", 10, 50)

    citations = extract_and_validate_citations(answer, [source])

    assert len(citations) == 1
    cit = citations[0]
    assert cit.status == CitationStatus.UNRETRIEVED_FILE
    assert cit.matched_source_path is None


def test_unambiguous_basename_fallback():
    answer = "Handled in `service.py:15-25`."
    source = make_source("src/auth/service.py", 10, 50)

    citations = extract_and_validate_citations(answer, [source])

    assert len(citations) == 1
    cit = citations[0]
    assert cit.status == CitationStatus.VERIFIED
    assert cit.matched_source_path == "src/auth/service.py"


def test_ambiguous_basename():
    answer = "See `service.py:15-25`."
    s1 = make_source("src/auth/service.py", 10, 50)
    s2 = make_source("src/billing/service.py", 10, 50)

    citations = extract_and_validate_citations(answer, [s1, s2])

    assert len(citations) == 1
    cit = citations[0]
    assert cit.status == CitationStatus.UNRETRIEVED_FILE
    assert cit.matched_source_path is None


def test_inverted_line_range():
    answer = "Invalid line order in `src/auth/service.py:50-20`."
    source = make_source("src/auth/service.py", 10, 50)

    citations = extract_and_validate_citations(answer, [source])

    assert len(citations) == 1
    cit = citations[0]
    assert cit.status == CitationStatus.MALFORMED
    assert cit.start_line == 50
    assert cit.end_line == 20
    assert cit.matched_source_path is None


def test_zero_line_number_is_malformed():
    answer = "Invalid zero line in `src/auth/service.py:0`."
    source = make_source("src/auth/service.py", 10, 50)

    citations = extract_and_validate_citations(answer, [source])

    assert len(citations) == 1
    cit = citations[0]
    assert cit.status == CitationStatus.MALFORMED
    assert cit.matched_source_path is None


def test_empty_answer():
    source = make_source("src/auth/service.py", 10, 50)
    assert extract_and_validate_citations("", [source]) == []


def test_answer_without_citations():
    answer = "No relevant code was found in the repository for authentication."
    source = make_source("src/auth/service.py", 10, 50)

    assert extract_and_validate_citations(answer, [source]) == []


def test_urls_and_python_slices_not_mistaken_for_citations():
    answer = (
        "Check documentation at https://github.com/org/repo/blob/main/service.py:10-25 "
        "and http://localhost:8000/api/main.py:8080. "
        "Also slice syntax like arr[1:2] or items[10:] or record.field: int."
    )
    source = make_source("service.py", 10, 50)

    citations = extract_and_validate_citations(answer, [source])
    assert citations == []


def test_original_answer_remains_unchanged():
    original_answer = "Original answer referring to `src/auth/service.py:10-25`."
    answer_copy = copy.deepcopy(original_answer)
    source = make_source("src/auth/service.py", 10, 50)

    citations = extract_and_validate_citations(original_answer, [source])

    assert original_answer == answer_copy
    assert len(citations) == 1


def test_path_normalization_handles_leading_slashes_and_dots():
    s = make_source("src/auth/service.py", 10, 50)

    c1 = extract_and_validate_citations("`./src/auth/service.py:15-25`", [s])
    assert c1[0].status == CitationStatus.VERIFIED
    assert c1[0].matched_source_path == "src/auth/service.py"

    c2 = extract_and_validate_citations("`/src/auth/service.py:15-25`", [s])
    assert c2[0].status == CitationStatus.VERIFIED
    assert c2[0].matched_source_path == "src/auth/service.py"


def test_validate_citations_alias():
    answer = "Check `src/auth/service.py:10-20`."
    source = make_source("src/auth/service.py", 10, 50)

    res1 = extract_and_validate_citations(answer, [source])
    res2 = validate_citations(answer, [source])

    assert res1 == res2

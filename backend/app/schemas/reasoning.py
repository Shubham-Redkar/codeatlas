from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..services.citation_validation import CitationStatus


class CodeQueryRequest(BaseModel):
    """Request schema for querying repository code using reasoning."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={
            "examples": [
                {
                    "query": "Where is user authentication handled?",
                    "limit": 10,
                }
            ]
        },
    )

    query: str = Field(
        min_length=1,
        max_length=2000,
        description="The natural language question to ask about the codebase.",
        examples=["Where is user authentication handled?"],
    )

    limit: int = Field(
        default=10,
        ge=1,
        le=100,
        description="Maximum number of code chunks to retrieve for reasoning.",
        examples=[10],
    )

    @field_validator("query")
    @classmethod
    def validate_query_not_empty(cls, value: str) -> str:
        clean = value.strip()
        if not clean:
            raise ValueError("query cannot be empty or whitespace-only.")
        return clean


class RetrievedSourceResponse(BaseModel):
    """Response schema representing a retrieved code source supplied as reasoning context."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    file_path: str = Field(
        description="Repository-relative path of the source file.",
        examples=["src/auth/service.py"],
    )
    start_line: int = Field(
        description="Start line number of the code chunk (1-indexed).",
        examples=[1],
    )
    end_line: int = Field(
        description="End line number of the code chunk (1-indexed).",
        examples=[25],
    )
    language: str = Field(
        description="Programming language of the code chunk.",
        examples=["python"],
    )
    symbol_name: str = Field(
        description="Name of the primary symbol in the chunk.",
        examples=["authenticate"],
    )
    symbol_kind: str = Field(
        description="Kind of the primary symbol (e.g. function, class, method).",
        examples=["function"],
    )
    parent_name: str | None = Field(
        default=None,
        description="Name of the enclosing parent symbol, if any.",
        examples=["AuthService"],
    )
    score: float = Field(
        description="Final combined relevance score (RRF + rerank boost).",
        examples=[0.045],
    )
    rrf_score: float = Field(
        description="Reciprocal Rank Fusion score from vector and graph searches.",
        examples=[0.035],
    )
    rerank_score: float | None = Field(
        default=None,
        description="Deterministic heuristic rerank boost score.",
        examples=[0.010],
    )
    vector_rank: int | None = Field(
        default=None,
        description="Rank in vector similarity search results (1-indexed).",
        examples=[1],
    )
    graph_rank: int | None = Field(
        default=None,
        description="Rank in graph traversal search results (1-indexed).",
        examples=[2],
    )
    vector_distance: float | None = Field(
        default=None,
        description="Cosine distance from query vector.",
        examples=[0.12],
    )
    graph_depth: int | None = Field(
        default=None,
        description="Traversal depth in the symbol dependency graph.",
        examples=[1],
    )
    graph_direction: str | None = Field(
        default=None,
        description="Traversal direction in the symbol graph.",
        examples=["both"],
    )


class ValidatedCitationResponse(BaseModel):
    """Response schema representing an extracted and validated code citation."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    raw_text: str = Field(
        description="The exact citation text as extracted from the generated answer.",
        examples=["`src/auth/service.py:10-25`"],
    )
    file_path: str = Field(
        description="Repository-relative file path referenced in the citation.",
        examples=["src/auth/service.py"],
    )
    start_line: int | None = Field(
        default=None,
        description="Start line number referenced in the citation (1-indexed).",
        examples=[10],
    )
    end_line: int | None = Field(
        default=None,
        description="End line number referenced in the citation (1-indexed).",
        examples=[25],
    )
    status: CitationStatus = Field(
        description="Deterministic verification status against retrieved code context.",
        examples=[CitationStatus.VERIFIED],
    )
    matched_source_path: str | None = Field(
        default=None,
        description=(
            "Repository-relative path of the matching retrieved source chunk, "
            "if verified or out of bounds."
        ),
        examples=["src/auth/service.py"],
    )


class CodeQueryResponse(BaseModel):
    """Response schema for a code reasoning query."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    answer: str = Field(
        description="The evidence-backed answer generated by the LLM.",
        examples=["Authentication is handled in `src/auth/service.py`..."],
    )
    sources: list[RetrievedSourceResponse] = Field(
        default_factory=list,
        description="Retrieved code sources supplied as context to the model.",
    )
    citations: list[ValidatedCitationResponse] = Field(
        default_factory=list,
        description="Validated file and line citations extracted from the generated answer.",
    )
    retrieval_mode: Literal["hybrid", "unavailable"] = Field(
        default="hybrid",
        description="Retrieval mode used for this response ('hybrid' or 'unavailable').",
    )

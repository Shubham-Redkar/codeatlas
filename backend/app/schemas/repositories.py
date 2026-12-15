import re
from typing import Literal
from urllib.parse import urlparse
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

_GITHUB_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")


class RepositoryCreateRequest(BaseModel):
    """Request schema for creating a repository."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={
            "examples": [
                {
                    "url": "https://github.com/owner/my-project",
                    "branch": "main",
                }
            ]
        },
    )

    url: HttpUrl = Field(
        description="URL of the Git repository.",
        examples=["https://github.com/owner/repository"],
    )

    branch: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "Git branch to use for the repository. "
            "If omitted, the repository's default branch is used."
        ),
        examples=["main"],
    )

    @field_validator("url")
    @classmethod
    def validate_safe_remote_url(cls, value: HttpUrl) -> HttpUrl:
        parsed = urlparse(str(value))
        if parsed.scheme != "https":
            raise ValueError("Repository URL must use https://github.com/<owner>/<repo>.")
        if parsed.username or parsed.password:
            raise ValueError("Repository URL must not contain embedded credentials.")
        hostname = (parsed.hostname or "").strip().lower()
        if hostname != "github.com":
            raise ValueError(
                "Only public GitHub repository URLs "
                "(https://github.com/<owner>/<repo>) are supported."
            )
        if parsed.port is not None:
            raise ValueError("Repository URL must not specify a custom port.")
        if parsed.query or parsed.fragment:
            raise ValueError("Repository URL must not include query parameters or fragments.")
        segments = [seg for seg in parsed.path.split("/") if seg]
        if len(segments) != 2:
            raise ValueError(
                "Repository URL must be in the form https://github.com/<owner>/<repo>."
            )
        owner, repo = segments
        if (
            owner in {".", ".."}
            or repo in {".", "..", ".git"}
            or not _GITHUB_SEGMENT_RE.match(owner)
            or not _GITHUB_SEGMENT_RE.match(repo)
        ):
            raise ValueError("Repository URL contains an invalid GitHub owner or repository name.")
        return value

    @field_validator("branch")
    @classmethod
    def validate_safe_branch(cls, value: str | None) -> str | None:
        if value is not None and value.startswith("-"):
            raise ValueError("Branch name must not start with '-'.")
        return value


class RepositoryResponse(BaseModel):
    """Response schema representing a repository."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={
            "examples": [
                {
                    "id": "550e8400-e29b-41d4-a716-446655440000",
                    "name": "my-project",
                    "url": "https://github.com/owner/my-project",
                    "branch": "main",
                    "file_count": 128,
                }
            ]
        },
    )

    id: UUID = Field(
        description="Unique identifier of the repository.",
        examples=["550e8400-e29b-41d4-a716-446655440000"],
    )

    name: str = Field(
        min_length=1,
        description="Repository name.",
        examples=["my-project"],
    )

    url: HttpUrl = Field(
        description="URL of the Git repository.",
        examples=["https://github.com/owner/my-project"],
    )

    branch: str = Field(
        min_length=1,
        description="Git branch associated with the repository.",
        examples=["main"],
    )

    file_count: int = Field(
        ge=0,
        description="Number of files indexed in the repository.",
        examples=[128],
    )

    commit_sha: str | None = Field(
        default=None,
        description="Exact commit SHA indexed for the repository.",
        examples=["c9d286c72c5bbde1cf8f14f33956e5f676dc8bc2"],
    )

    embedding_model: str | None = Field(
        default=None,
        description="Embedding model recorded when vector indexing completed.",
        examples=["qwen3-embedding:0.6b"],
    )

    embedding_status: Literal["completed", "partial", "unavailable"] = Field(
        default="unavailable",
        description="Semantic embedding availability for this repository.",
    )

    total_chunks: int = Field(
        default=0,
        ge=0,
        description="Total code chunks extracted during structural indexing.",
    )

    embedded_chunks: int = Field(
        default=0,
        ge=0,
        description="Number of code chunks with persisted vector embeddings.",
    )


class RepositoryFileItemResponse(BaseModel):
    """Response schema representing an indexed file in a repository."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    id: UUID = Field(
        description="Unique identifier of the repository file.",
    )

    path: str = Field(
        min_length=1,
        description="Repository-relative path of the file.",
    )

    language: str | None = Field(
        default=None,
        description="Detected programming language.",
    )

    size_bytes: int = Field(
        default=0,
        ge=0,
        description="File size in bytes.",
    )


class RepositoryFileContentResponse(BaseModel):
    """Response schema representing the source code content of a repository file."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=False,
    )

    file_id: UUID = Field(
        description="Unique identifier of the repository file.",
    )

    repository_id: UUID = Field(
        description="Unique identifier of the owning repository.",
    )

    path: str = Field(
        min_length=1,
        description="Repository-relative path of the file.",
    )

    language: str | None = Field(
        default=None,
        description="Detected programming language.",
    )

    size_bytes: int = Field(
        ge=0,
        description="File size in bytes.",
    )

    content: str = Field(
        description="Raw text content of the file.",
    )

    encoding: str = Field(
        default="utf-8",
        description="Character encoding of source content.",
    )

    commit_sha: str | None = Field(
        default=None,
        description="Resolved commit SHA or branch reference used for content retrieval.",
    )

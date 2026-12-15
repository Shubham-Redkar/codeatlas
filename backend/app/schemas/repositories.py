import ipaddress
from urllib.parse import urlparse
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator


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
        if parsed.username or parsed.password:
            raise ValueError("Repository URL must not contain embedded credentials.")
        hostname = (parsed.hostname or "").strip().lower()
        if not hostname or hostname == "localhost" or hostname.endswith(".local"):
            raise ValueError("Repository URL host is not allowed.")
        try:
            ip_obj = ipaddress.ip_address(hostname)
            if (
                ip_obj.is_private
                or ip_obj.is_loopback
                or ip_obj.is_link_local
                or ip_obj.is_multicast
                or ip_obj.is_reserved
                or ip_obj.is_unspecified
            ):
                raise ValueError("Private or loopback repository URLs are not allowed.")
        except ValueError as exc:
            if "not allowed" in str(exc):
                raise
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

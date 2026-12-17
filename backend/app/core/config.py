from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_name: str = "CodeAtlas"

    environment: Literal[
        "development",
        "testing",
        "staging",
        "production",
    ] = "development"

    log_level: Literal[
        "DEBUG",
        "INFO",
        "WARNING",
        "ERROR",
        "CRITICAL",
    ] = "INFO"

    database_url: str

    ai_embedding_provider: Literal["ollama", "gemini"] = Field(
        default="ollama",
        validation_alias=AliasChoices(
            "ai_embedding_provider",
            "AI_EMBEDDING_PROVIDER",
        ),
    )

    ai_llm_provider: Literal["ollama", "groq"] = Field(
        default="ollama",
        validation_alias=AliasChoices(
            "ai_llm_provider",
            "AI_LLM_PROVIDER",
        ),
    )

    ollama_base_url: str = "http://localhost:11434"

    ollama_embedding_model: str = Field(
        default="qwen3-embedding:0.6b",
        validation_alias=AliasChoices(
            "ollama_embedding_model",
            "ollama_embedding_api_key",
        ),
    )

    ollama_llm_model: str = Field(
        default="qwen2.5-coder:7b",
        validation_alias=AliasChoices(
            "ollama_llm_model",
            "ollama_llm_api_key",
        ),
    )

    gemini_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "gemini_api_key",
            "GEMINI_API_KEY",
        ),
    )

    gemini_embedding_model: str = Field(
        default="gemini-embedding-001",
        validation_alias=AliasChoices(
            "gemini_embedding_model",
            "GEMINI_EMBEDDING_MODEL",
        ),
    )

    groq_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "groq_api_key",
            "GROQ_API_KEY",
        ),
    )

    groq_llm_model: str = Field(
        default="openai/gpt-oss-20b",
        validation_alias=AliasChoices(
            "groq_llm_model",
            "GROQ_LLM_MODEL",
        ),
    )

    embedding_dimensions: int = Field(
        default=1024,
        validation_alias=AliasChoices(
            "embedding_dimensions",
            "EMBEDDING_DIMENSIONS",
        ),
    )

    groq_max_output_tokens: int = Field(
        default=1024,
        ge=128,
        le=8192,
        validation_alias=AliasChoices(
            "groq_max_output_tokens",
            "GROQ_MAX_OUTPUT_TOKENS",
        ),
    )

    groq_max_context_chars: int = Field(
        default=12000,
        ge=2000,
        le=32000,
        validation_alias=AliasChoices(
            "groq_max_context_chars",
            "GROQ_MAX_CONTEXT_CHARS",
        ),
    )

    ai_request_timeout_seconds: float = Field(
        default=60.0,
        gt=0.0,
        le=300.0,
        validation_alias=AliasChoices(
            "ai_request_timeout_seconds",
            "AI_REQUEST_TIMEOUT_SECONDS",
        ),
    )

    hosted_ingestion_deadline_seconds: float = Field(
        default=90.0,
        gt=0.0,
        le=300.0,
        validation_alias=AliasChoices(
            "hosted_ingestion_deadline_seconds",
            "HOSTED_INGESTION_DEADLINE_SECONDS",
        ),
    )

    hosted_reasoning_deadline_seconds: float = Field(
        default=60.0,
        gt=0.0,
        le=300.0,
        validation_alias=AliasChoices(
            "hosted_reasoning_deadline_seconds",
            "HOSTED_REASONING_DEADLINE_SECONDS",
        ),
    )

    github_token: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "github_token",
            "GITHUB_TOKEN",
        ),
    )

    jwt_secret_key: str = Field(
        default="codeatlas-default-insecure-jwt-secret-key-min-32-chars-for-dev",
        validation_alias=AliasChoices(
            "jwt_secret_key",
            "JWT_SECRET_KEY",
        ),
    )

    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 15
    jwt_refresh_token_expire_days: int = 7

    frontend_origin: str = Field(
        default="http://localhost:3000",
        validation_alias=AliasChoices(
            "frontend_origin",
            "FRONTEND_ORIGIN",
        ),
    )

    google_client_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "google_client_id",
            "GOOGLE_CLIENT_ID",
        ),
    )

    google_client_secret: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "google_client_secret",
            "GOOGLE_CLIENT_SECRET",
        ),
    )

    google_redirect_uri: str = Field(
        default="http://localhost:8000/api/v1/auth/google/callback",
        validation_alias=AliasChoices(
            "google_redirect_uri",
            "GOOGLE_REDIRECT_URI",
        ),
    )

    github_client_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "github_client_id",
            "GITHUB_CLIENT_ID",
        ),
    )

    github_client_secret: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "github_client_secret",
            "GITHUB_CLIENT_SECRET",
        ),
    )

    github_redirect_uri: str = Field(
        default="http://localhost:8000/api/v1/auth/github/callback",
        validation_alias=AliasChoices(
            "github_redirect_uri",
            "GITHUB_REDIRECT_URI",
        ),
    )

    # Database connection pool limits (sized for Neon Free + single-worker Render Free)
    db_pool_size: int = Field(default=3, ge=1, le=20)
    db_max_overflow: int = Field(default=2, ge=0, le=20)
    db_pool_timeout_seconds: float = Field(default=10.0, gt=0.0, le=60.0)
    db_pool_recycle_seconds: int = Field(default=300, ge=30, le=3600)
    db_connect_timeout_seconds: float = Field(default=10.0, gt=0.0, le=60.0)

    # Repository ingestion and AI resource limits (for 512 MiB Render Free & Gemini/Groq free tiers)
    max_repositories_per_user: int = Field(default=3, ge=1, le=100)
    max_repository_files: int = Field(default=100, ge=1, le=5000)
    max_repository_chunks: int = Field(default=100, ge=1, le=5000)
    max_repository_embedding_tokens: int = Field(default=20_000, ge=500, le=500_000)
    max_repository_file_bytes: int = Field(default=256 * 1024, ge=1024, le=10 * 1024 * 1024)
    max_repository_total_bytes: int = Field(default=2 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024)
    max_clone_disk_bytes: int = Field(
        default=50 * 1024 * 1024,
        ge=1024 * 1024,
        le=500 * 1024 * 1024,
    )
    git_clone_timeout_seconds: int = Field(default=45, ge=5, le=300)

    # Request and concurrency safeguards
    max_request_body_bytes: int = Field(default=1024 * 1024, ge=1024, le=10 * 1024 * 1024)
    argon2_max_concurrency: int = Field(default=2, ge=1, le=16)

    # Durable PostgreSQL usage quotas & single-worker concurrency limits
    daily_imports_per_user: int = Field(default=2, ge=1, le=1000)
    daily_imports_global: int = Field(default=10, ge=1, le=10_000)
    daily_reasoning_per_user: int = Field(default=10, ge=1, le=1000)
    daily_reasoning_global: int = Field(default=50, ge=1, le=10_000)
    max_concurrent_imports: int = Field(default=1, ge=1, le=16)
    max_concurrent_reasoning: int = Field(default=2, ge=1, le=16)

    # Provider-specific rate & token limits (conservative free-tier guards)
    gemini_rpm_limit: int = Field(default=60, ge=1, le=10_000)
    gemini_rpd_limit: int = Field(default=1000, ge=1, le=100_000)
    gemini_tpm_limit: int = Field(default=24_000, ge=500, le=1_000_000)
    groq_rpm_limit: int = Field(default=20, ge=1, le=10_000)
    groq_rpd_limit: int = Field(default=800, ge=1, le=100_000)
    groq_tpm_limit: int = Field(default=6_000, ge=500, le=1_000_000)
    quota_retention_days: int = Field(default=7, ge=1, le=90)

    # Registration abuse protection
    daily_registrations_per_ip: int = Field(default=5, ge=1, le=1000)
    daily_registrations_global: int = Field(default=50, ge=1, le=10_000)

    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def validate_ai_provider_configuration(self) -> "Settings":
        if self.embedding_dimensions != 1024:
            raise ValueError(
                "embedding_dimensions must be 1024 to match pgvector schema, "
                f"got {self.embedding_dimensions}."
            )

        if self.ai_embedding_provider == "gemini":
            if not self.gemini_api_key or not self.gemini_api_key.strip():
                raise ValueError("GEMINI_API_KEY is required when AI_EMBEDDING_PROVIDER=gemini.")
            if not self.gemini_embedding_model.strip():
                raise ValueError("GEMINI_EMBEDDING_MODEL must not be empty.")

        if self.ai_llm_provider == "groq":
            if not self.groq_api_key or not self.groq_api_key.strip():
                raise ValueError("GROQ_API_KEY is required when AI_LLM_PROVIDER=groq.")
            if not self.groq_llm_model.strip():
                raise ValueError("GROQ_LLM_MODEL must not be empty.")

        if self.environment == "production" and (
            self.ai_embedding_provider == "ollama" or self.ai_llm_provider == "ollama"
        ):
            parsed = urlparse(self.ollama_base_url)
            host = (parsed.hostname or "").strip().lower()
            if host in {"", "localhost", "127.0.0.1", "::1"}:
                raise ValueError(
                    "Production environment cannot use a localhost Ollama URL. "
                    "Configure hosted AI providers (gemini/groq) or a private-network Ollama host."
                )

        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()  # pyright: ignore[reportCallIssue]

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_name: str

    environment: Literal[
        "development",
        "testing",
        "staging",
        "production",
    ]

    log_level: Literal[
        "DEBUG",
        "INFO",
        "WARNING",
        "ERROR",
        "CRITICAL",
    ]

    database_url: str

    ollama_base_url: str

    ollama_embedding_model: str = Field(
        validation_alias=AliasChoices(
            "ollama_embedding_model",
            "ollama_embedding_api_key",
        )
    )

    ollama_llm_model: str = Field(
        validation_alias=AliasChoices(
            "ollama_llm_model",
            "ollama_llm_api_key",
        )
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

    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()  # pyright: ignore[reportCallIssue]

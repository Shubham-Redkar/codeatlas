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

    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()  # pyright: ignore[reportCallIssue]

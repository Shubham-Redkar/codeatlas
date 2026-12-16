import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.retrieval.embedding import get_embedding_identity


def _base_kwargs() -> dict[str, object]:
    return {
        "_env_file": None,
        "app_name": "CodeAtlas Test",
        "environment": "testing",
        "log_level": "INFO",
        "database_url": "postgresql+asyncpg://user:pass@localhost:5432/test",
    }


def test_default_ollama_configuration() -> None:
    settings = Settings(**_base_kwargs())  # type: ignore[arg-type]
    assert settings.ai_embedding_provider == "ollama"
    assert settings.ai_llm_provider == "ollama"
    assert settings.embedding_dimensions == 1024
    assert get_embedding_identity(settings) == "qwen3-embedding:0.6b"


def test_independent_gemini_and_groq_configuration() -> None:
    settings = Settings(
        **_base_kwargs(),  # type: ignore[arg-type]
        ai_embedding_provider="gemini",
        gemini_api_key="test-gemini-key",
        ai_llm_provider="groq",
        groq_api_key="test-groq-key",
    )
    assert settings.ai_embedding_provider == "gemini"
    assert settings.ai_llm_provider == "groq"
    assert get_embedding_identity(settings) == "gemini:gemini-embedding-001:dim=1024"


def test_mixed_provider_configuration() -> None:
    s1 = Settings(
        **_base_kwargs(),  # type: ignore[arg-type]
        ai_embedding_provider="gemini",
        gemini_api_key="test-gemini-key",
        ai_llm_provider="ollama",
    )
    assert s1.ai_embedding_provider == "gemini"
    assert s1.ai_llm_provider == "ollama"


def test_missing_gemini_key_rejected() -> None:
    with pytest.raises(ValidationError, match="GEMINI_API_KEY"):
        Settings(
            **_base_kwargs(),  # type: ignore[arg-type]
            ai_embedding_provider="gemini",
            gemini_api_key="   ",
        )


def test_missing_groq_key_rejected() -> None:
    with pytest.raises(ValidationError, match="GROQ_API_KEY"):
        Settings(
            **_base_kwargs(),  # type: ignore[arg-type]
            ai_llm_provider="groq",
            groq_api_key=None,
        )


def test_unsupported_provider_and_invalid_dimensions_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(
            **_base_kwargs(),  # type: ignore[arg-type]
            ai_embedding_provider="openai",  # type: ignore[arg-type]
        )
    with pytest.raises(ValidationError, match="1024"):
        Settings(
            **_base_kwargs(),  # type: ignore[arg-type]
            embedding_dimensions=768,
        )


def test_production_rejects_localhost_ollama() -> None:
    kwargs = _base_kwargs()
    kwargs["environment"] = "production"
    with pytest.raises(ValidationError, match="localhost Ollama"):
        Settings(**kwargs)  # type: ignore[arg-type]

    prod_hosted = Settings(
        **kwargs,  # type: ignore[arg-type]
        ai_embedding_provider="gemini",
        gemini_api_key="test-gemini-key",
        ai_llm_provider="groq",
        groq_api_key="test-groq-key",
    )
    assert prod_hosted.environment == "production"

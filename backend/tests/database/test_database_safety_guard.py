import pytest

from tests.conftest import (
    get_test_database_url,
    validate_test_database_url,
)


def test_safety_guard_accepts_valid_codeatlas_test_url():
    valid_url = "postgresql+asyncpg://codeatlas:secret@localhost:5432/codeatlas_test"
    result = validate_test_database_url(valid_url)
    assert result == valid_url

    valid_ip_url = "postgresql+asyncpg://codeatlas:secret@127.0.0.1:5432/codeatlas_test"
    assert validate_test_database_url(valid_ip_url) == valid_ip_url


def test_safety_guard_rejects_development_codeatlas_db():
    dev_url = "postgresql+asyncpg://codeatlas:secret@localhost:5432/codeatlas"
    with pytest.raises(RuntimeError) as exc_info:
        validate_test_database_url(dev_url)
    assert "SAFETY GUARD TRIGGERED" in str(exc_info.value)
    assert "development database 'codeatlas'" in str(exc_info.value)


@pytest.mark.parametrize(
    "unsafe_db",
    [
        "production_test",
        "staging_test",
        "test",
        "codeatlas_prod",
        "codeatlas_staging",
        "other_test_db",
    ],
)
def test_safety_guard_rejects_unapproved_databases_even_with_test_in_name(unsafe_db: str):
    unsafe_url = f"postgresql+asyncpg://user:pass@localhost:5432/{unsafe_db}"
    with pytest.raises(RuntimeError) as exc_info:
        validate_test_database_url(unsafe_url)
    assert "SAFETY GUARD TRIGGERED" in str(exc_info.value)
    assert f"Database '{unsafe_db}' is not in the approved test database allowlist" in str(
        exc_info.value
    )


def test_safety_guard_rejects_unapproved_remote_hosts():
    remote_url = (
        "postgresql+asyncpg://codeatlas:secret@remote-postgres.internal:5432/codeatlas_test"
    )
    with pytest.raises(RuntimeError) as exc_info:
        validate_test_database_url(remote_url)
    assert "SAFETY GUARD TRIGGERED" in str(exc_info.value)
    assert "remote-postgres.internal" in str(exc_info.value)
    assert "not an approved test database host" in str(exc_info.value)


def test_safety_guard_rejects_empty_database_name():
    empty_db_url = "postgresql+asyncpg://codeatlas:secret@localhost:5432/"
    with pytest.raises(RuntimeError) as exc_info:
        validate_test_database_url(empty_db_url)
    assert "SAFETY GUARD TRIGGERED" in str(exc_info.value)
    assert "No database name provided" in str(exc_info.value)


def test_get_test_database_url_defaults_to_codeatlas_test(monkeypatch):
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    resolved = get_test_database_url()
    assert resolved.endswith("/codeatlas_test")


def test_get_test_database_url_rejects_unsafe_env_var(monkeypatch):
    monkeypatch.setenv(
        "TEST_DATABASE_URL",
        "postgresql+asyncpg://codeatlas:secret@localhost:5432/codeatlas",
    )
    with pytest.raises(RuntimeError) as exc_info:
        get_test_database_url()
    assert "SAFETY GUARD TRIGGERED" in str(exc_info.value)

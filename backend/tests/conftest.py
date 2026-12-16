import os
from collections.abc import AsyncGenerator
from urllib.parse import urlparse, urlunparse

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.dependencies import get_db
from app.core.config import get_settings
from app.main import app

if os.environ.get("CODEATLAS_ALLOW_LIVE_AI_TESTS") != "1":
    os.environ["AI_EMBEDDING_PROVIDER"] = "ollama"
    os.environ["AI_LLM_PROVIDER"] = "ollama"
    os.environ.pop("GEMINI_API_KEY", None)
    os.environ.pop("GROQ_API_KEY", None)
get_settings.cache_clear()

_DB_AVAILABLE_CACHE: tuple[bool, str] | None = None

ALLOWED_TEST_DATABASES: frozenset[str] = frozenset({"codeatlas_test"})
ALLOWED_TEST_HOSTS: frozenset[str] = frozenset({"localhost", "127.0.0.1", "::1", "test-postgres"})


def validate_test_database_url(url_string: str) -> str:
    """
    Validate that the database URL strictly satisfies test isolation requirements.

    1. Rejects development database 'codeatlas'.
    2. Enforces exact database name allowlist: {'codeatlas_test'}.
    3. Rejects arbitrary names even if containing 'test' (e.g. 'prod_test', 'staging_test').
    4. Validates host to prevent accidental connection to remote/staging/prod hosts.
    5. Strips and sanitizes credentials in error messages.
    """
    parsed = urlparse(url_string)
    db_name = parsed.path.strip("/")
    hostname = (parsed.hostname or "").lower()

    if not db_name:
        raise RuntimeError(
            "SAFETY GUARD TRIGGERED: No database name provided in test database URL."
        )

    # 1. Exact rejection of development database
    if db_name == "codeatlas":
        raise RuntimeError(
            "SAFETY GUARD TRIGGERED: Integration tests are forbidden from running "
            "against development database 'codeatlas'. "
            "Tests must exclusively target 'codeatlas_test'."
        )

    # 2. Strict allowlist for test database name
    if db_name not in ALLOWED_TEST_DATABASES:
        raise RuntimeError(
            f"SAFETY GUARD TRIGGERED: Database '{db_name}' is not in the approved "
            f"test database allowlist: {sorted(ALLOWED_TEST_DATABASES)}. "
            f"Tests must exclusively target 'codeatlas_test'."
        )

    # 3. Host validation
    if hostname and hostname not in ALLOWED_TEST_HOSTS:
        raise RuntimeError(
            f"SAFETY GUARD TRIGGERED: Host '{hostname}' is not an approved test database host. "
            f"Approved test hosts: {sorted(ALLOWED_TEST_HOSTS)}."
        )

    return url_string


def get_test_database_url() -> str:
    """
    Resolve the dedicated test database URL, strictly enforcing isolation.

    Ensures that integration tests exclusively target 'codeatlas_test' and never
    the development database 'codeatlas'.
    """
    test_url = os.getenv("TEST_DATABASE_URL")
    if not test_url:
        settings = get_settings()
        parsed = urlparse(settings.database_url)
        test_url = urlunparse(parsed._replace(path="/codeatlas_test"))

    return validate_test_database_url(test_url)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--require-db",
        action="store_true",
        default=False,
        help="Fail tests if the PostgreSQL test database is unavailable instead of skipping.",
    )


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers", "requires_db: mark test as requiring a live PostgreSQL database"
    )
    config.addinivalue_line("markers", "integration: mark test as an integration test")


async def _check_database_availability(database_url: str) -> tuple[bool, str]:
    global _DB_AVAILABLE_CACHE
    if _DB_AVAILABLE_CACHE is not None:
        return _DB_AVAILABLE_CACHE

    probe_engine = create_async_engine(
        database_url,
        poolclass=NullPool,
        connect_args={"timeout": 2},
    )
    try:
        async with probe_engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        _DB_AVAILABLE_CACHE = (True, "PostgreSQL reachable")
    except Exception as exc:
        _DB_AVAILABLE_CACHE = (False, f"PostgreSQL database unavailable: {exc}")
    finally:
        await probe_engine.dispose()

    return _DB_AVAILABLE_CACHE


@pytest_asyncio.fixture
async def client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient]:
    async def override_get_db() -> AsyncGenerator[AsyncSession]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            yield ac
    finally:
        app.dependency_overrides.clear()


@pytest_asyncio.fixture(autouse=True)
async def _close_shared_http_client() -> AsyncGenerator[None]:
    """Close the shared httpx.AsyncClient before each test's event loop tears down."""
    from app.api import dependencies

    yield
    client = dependencies._HTTP_CLIENT
    if client is not None and not client.is_closed:
        await client.aclose()
    dependencies.set_http_client(None)


@pytest_asyncio.fixture
async def db_session(request: pytest.FixtureRequest) -> AsyncGenerator[AsyncSession]:
    """
    Provide a database session isolated by an outer transaction in codeatlas_test.
    Skips cleanly if PostgreSQL is unavailable, unless --require-db is set.
    """
    test_db_url = get_test_database_url()

    is_available, reason = await _check_database_availability(test_db_url)
    if not is_available:
        if request.config.getoption("--require-db"):
            pytest.fail(f"PostgreSQL required but unavailable: {reason}")
        pytest.skip(reason)

    test_engine = create_async_engine(
        test_db_url,
        poolclass=NullPool,
        query_cache_size=0,
    )

    async with test_engine.connect() as connection:
        transaction = await connection.begin()

        session = AsyncSession(
            bind=connection,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )

        try:
            yield session
        finally:
            await session.close()
            await transaction.rollback()

    await test_engine.dispose()

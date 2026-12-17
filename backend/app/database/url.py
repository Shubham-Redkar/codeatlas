from __future__ import annotations

import ssl
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

_LIBPQ_ONLY_PARAMS: frozenset[str] = frozenset({"sslmode", "channel_binding"})
_LOCAL_HOSTS: frozenset[str] = frozenset(
    {"", "localhost", "127.0.0.1", "::1", "host.docker.internal", "test-postgres"}
)
_TLS_SSLMODES: frozenset[str] = frozenset({"require", "verify-ca", "verify-full"})


def build_verified_ssl_context() -> ssl.SSLContext:
    """Create a strict TLS context enforcing certificate and hostname verification."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def prepare_asyncpg_connection(
    database_url: str,
    *,
    environment: str = "development",
    connect_timeout_seconds: float = 10.0,
) -> tuple[str, dict[str, object]]:
    """Normalize a PostgreSQL URL for asyncpg and configure verified TLS when required.

    - Converts ``postgresql://`` or ``postgres://`` to ``postgresql+asyncpg://``.
    - Preserves URL-encoded credentials in netloc without modifying them.
    - Strips libpq-only parameters (``sslmode``, ``channel_binding``) unsupported by asyncpg.
    - Attaches an ``ssl.SSLContext`` (``CERT_REQUIRED`` + hostname check) for production,
      TLS-requiring ``sslmode`` values, or non-local hosts such as Neon.
    """
    if database_url.startswith("sqlite"):
        return database_url, {}

    parsed = urlparse(database_url)
    scheme = parsed.scheme
    if scheme in {"postgres", "postgresql"}:
        scheme = "postgresql+asyncpg"

    query_pairs = parse_qsl(parsed.query, keep_blank_values=True)
    sslmode = ""
    filtered_pairs: list[tuple[str, str]] = []
    for key, value in query_pairs:
        lower_key = key.lower()
        if lower_key == "sslmode":
            sslmode = value.strip().lower()
        if lower_key in _LIBPQ_ONLY_PARAMS:
            continue
        filtered_pairs.append((key, value))

    normalized_url = urlunparse(parsed._replace(scheme=scheme, query=urlencode(filtered_pairs)))

    hostname = (parsed.hostname or "").strip().lower()
    requires_tls = (
        environment == "production" or sslmode in _TLS_SSLMODES or hostname not in _LOCAL_HOSTS
    )

    connect_args: dict[str, object] = {"timeout": connect_timeout_seconds}
    if requires_tls:
        connect_args["ssl"] = build_verified_ssl_context()

    return normalized_url, connect_args

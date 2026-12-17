from __future__ import annotations

import ssl

from app.database.url import prepare_asyncpg_connection


def test_prepare_asyncpg_connection_adapts_neon_url_with_verified_tls() -> None:
    raw = (
        "postgresql://codeatlas_owner:p%40ss%2Fword@ep-cold-dust-biurglxt.c-5."
        "ap-southeast-1.aws.neon.tech/codeatlas?sslmode=require&channel_binding=require"
    )
    url, connect_args = prepare_asyncpg_connection(
        raw,
        environment="production",
        connect_timeout_seconds=10.0,
    )

    assert url.startswith("postgresql+asyncpg://codeatlas_owner:p%40ss%2Fword@")
    assert "sslmode" not in url
    assert "channel_binding" not in url
    assert connect_args["timeout"] == 10.0
    ssl_ctx = connect_args["ssl"]
    assert isinstance(ssl_ctx, ssl.SSLContext)
    assert ssl_ctx.check_hostname is True
    assert ssl_ctx.verify_mode == ssl.CERT_REQUIRED


def test_prepare_asyncpg_connection_keeps_local_dev_without_forced_tls() -> None:
    raw = "postgresql+asyncpg://codeatlas:codeatlas@localhost:5432/codeatlas"
    url, connect_args = prepare_asyncpg_connection(
        raw,
        environment="development",
        connect_timeout_seconds=10.0,
    )

    assert url == raw
    assert "ssl" not in connect_args
    assert connect_args["timeout"] == 10.0


def test_prepare_asyncpg_connection_allows_local_docker_host_in_production_smoke() -> None:
    raw = "postgresql+asyncpg://codeatlas:codeatlas@host.docker.internal:5432/codeatlas_test"
    url, connect_args = prepare_asyncpg_connection(
        raw,
        environment="production",
        connect_timeout_seconds=10.0,
    )

    assert url == raw
    assert "ssl" not in connect_args


def test_prepare_asyncpg_connection_preserves_other_query_params() -> None:
    raw = "postgres://user:pass@remote.db.example.com:5432/codeatlas?sslmode=verify-full&application_name=codeatlas"
    url, connect_args = prepare_asyncpg_connection(raw, environment="development")

    assert url.startswith("postgresql+asyncpg://")
    assert "application_name=codeatlas" in url
    assert "sslmode" not in url
    assert isinstance(connect_args["ssl"], ssl.SSLContext)

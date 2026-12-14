import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.dependencies import get_db
from app.api.routes.account import _password_failure_attempts
from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    create_reauth_handoff_token,
    generate_secure_random_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.database.models import ConsumedSecurityToken, RefreshTokenSession, User, UserIdentity
from app.database.repositories import create_refresh_token, create_user_identity
from app.main import app as fastapi_app
from tests.conftest import get_test_database_url


async def _seed_user_session(
    session_factory: async_sessionmaker,
    *,
    password: str | None = "InitialPass123!",
    provider: str | None = None,
    provider_sub: str | None = None,
) -> tuple[UUID, str, UUID, str]:
    user_id = uuid4()
    family = uuid4()
    raw_refresh = generate_secure_random_token()
    email = f"conc-{user_id}@codeatlas.dev"

    async with session_factory() as s:
        user = User(
            id=user_id,
            email=email,
            hashed_password=hash_password(password) if password else None,
            display_name="Concurrency User",
            is_active=True,
            is_verified=True,
        )
        s.add(user)
        await s.flush()
        if provider and provider_sub:
            await create_user_identity(
                s,
                user_id=user.id,
                provider=provider,
                provider_user_id=provider_sub,
                provider_email=email,
                is_email_verified=True,
            )
        await create_refresh_token(
            s,
            user.id,
            hash_token(raw_refresh),
            datetime.now(UTC) + timedelta(days=7),
            token_family=family,
            auth_method=provider or "password",
        )
        await s.commit()
    return user_id, email, family, raw_refresh


async def _cleanup_user(session_factory: async_sessionmaker, user_id: UUID) -> None:
    async with session_factory() as s:
        await s.execute(delete(ConsumedSecurityToken))
        await s.execute(delete(UserIdentity).where(UserIdentity.user_id == user_id))
        await s.execute(delete(RefreshTokenSession).where(RefreshTokenSession.user_id == user_id))
        await s.execute(delete(User).where(User.id == user_id))
        await s.commit()


@pytest.mark.asyncio
async def test_concurrent_password_change_allows_only_one_winner_and_rejects_stale_jwt() -> None:
    engine = create_async_engine(get_test_database_url(), poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    settings = get_settings()
    user_id, email, family, raw_refresh = await _seed_user_session(session_factory)
    old_access = create_access_token(
        user_id, email, settings=settings, session_family=family, security_version=1
    )

    async def override_db():
        async with session_factory() as req_session:
            yield req_session

    fastapi_app.dependency_overrides[get_db] = override_db
    try:
        transport = ASGITransport(app=fastapi_app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r1, r2 = await asyncio.gather(
                client.post(
                    "/api/v1/account/password/change",
                    json={"current_password": "InitialPass123!", "new_password": "ChangedPass1!"},
                    headers={
                        "Authorization": f"Bearer {old_access}",
                        "Cookie": f"codeatlas_refresh_token={raw_refresh}",
                    },
                ),
                client.post(
                    "/api/v1/account/password/change",
                    json={"current_password": "InitialPass123!", "new_password": "ChangedPass2!"},
                    headers={
                        "Authorization": f"Bearer {old_access}",
                        "Cookie": f"codeatlas_refresh_token={raw_refresh}",
                    },
                ),
            )
            statuses = sorted([r1.status_code, r2.status_code])
            assert statuses == [200, 401]

            winner = r1 if r1.status_code == 200 else r2
            new_cookie = winner.cookies.get("codeatlas_refresh_token")
            assert new_cookie

            # Old access token (sv=1) paired with NEWLY rotated refresh cookie must fail (401)
            stale_pair = await client.post(
                "/api/v1/account/reauthenticate",
                json={"password": "ChangedPass1!", "purpose": "link_identity", "target": "google"},
                headers={
                    "Authorization": f"Bearer {old_access}",
                    "Cookie": f"codeatlas_refresh_token={new_cookie}",
                },
            )
            assert stale_pair.status_code == 401

        async with session_factory() as verify_s:
            u = (await verify_s.execute(select(User).where(User.id == user_id))).scalar_one()
            assert u.security_version == 2
            active_tokens = (
                (
                    await verify_s.execute(
                        select(RefreshTokenSession).where(
                            RefreshTokenSession.user_id == user_id,
                            RefreshTokenSession.is_revoked.is_(False),
                        )
                    )
                )
                .scalars()
                .all()
            )
            assert len(active_tokens) == 1
    finally:
        fastapi_app.dependency_overrides.clear()
        await _cleanup_user(session_factory, user_id)
        await engine.dispose()


@pytest.mark.asyncio
async def test_password_change_racing_with_refresh_logout_and_login() -> None:
    engine = create_async_engine(get_test_database_url(), poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    settings = get_settings()

    # Scenario A: Password change racing with refresh-token rotation
    u1, e1, f1, r1 = await _seed_user_session(session_factory)
    a1 = create_access_token(u1, e1, settings=settings, session_family=f1, security_version=1)

    # Scenario B: Password change racing with logout
    u2, e2, f2, r2 = await _seed_user_session(session_factory)
    a2 = create_access_token(u2, e2, settings=settings, session_family=f2, security_version=1)

    # Scenario C: Password login racing with password change
    u3, e3, f3, r3 = await _seed_user_session(session_factory)
    a3 = create_access_token(u3, e3, settings=settings, session_family=f3, security_version=1)

    async def override_db():
        async with session_factory() as req_session:
            yield req_session

    fastapi_app.dependency_overrides[get_db] = override_db
    try:
        transport = ASGITransport(app=fastapi_app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # A: change vs refresh
            chg_a, ref_a = await asyncio.gather(
                client.post(
                    "/api/v1/account/password/change",
                    json={"current_password": "InitialPass123!", "new_password": "NewRacePass1!"},
                    headers={
                        "Authorization": f"Bearer {a1}",
                        "Cookie": f"codeatlas_refresh_token={r1}",
                    },
                ),
                client.post(
                    "/api/v1/auth/refresh",
                    headers={"Cookie": f"codeatlas_refresh_token={r1}"},
                ),
            )
            assert sorted([chg_a.status_code, ref_a.status_code]) == [200, 401]

            # B: change vs logout
            chg_b, out_b = await asyncio.gather(
                client.post(
                    "/api/v1/account/password/change",
                    json={"current_password": "InitialPass123!", "new_password": "NewRacePass2!"},
                    headers={
                        "Authorization": f"Bearer {a2}",
                        "Cookie": f"codeatlas_refresh_token={r2}",
                    },
                ),
                client.post(
                    "/api/v1/auth/logout",
                    headers={"Cookie": f"codeatlas_refresh_token={r2}"},
                ),
            )
            assert chg_b.status_code in (200, 401)
            assert out_b.status_code == 200

            # C: login (old password) vs change
            chg_c, log_c = await asyncio.gather(
                client.post(
                    "/api/v1/account/password/change",
                    json={"current_password": "InitialPass123!", "new_password": "NewRacePass3!"},
                    headers={
                        "Authorization": f"Bearer {a3}",
                        "Cookie": f"codeatlas_refresh_token={r3}",
                    },
                ),
                client.post(
                    "/api/v1/auth/login",
                    json={"email": e3, "password": "InitialPass123!"},
                ),
            )
            assert chg_c.status_code == 200
            assert log_c.status_code in (200, 401)
    finally:
        fastapi_app.dependency_overrides.clear()
        await _cleanup_user(session_factory, u1)
        await _cleanup_user(session_factory, u2)
        await _cleanup_user(session_factory, u3)
        await engine.dispose()


@pytest.mark.asyncio
async def test_concurrent_handoff_exchange_and_reauth_racing_with_sv_change() -> None:
    engine = create_async_engine(get_test_database_url(), poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    settings = get_settings()
    user_id, email, family, raw_refresh = await _seed_user_session(
        session_factory,
        password="InitialPass123!",
        provider="google",
        provider_sub=f"g-conc-{uuid4()}",
    )
    access_token = create_access_token(
        user_id, email, settings=settings, session_family=family, security_version=1
    )
    handoff = create_reauth_handoff_token(
        user_id=user_id,
        session_family=family,
        purpose="link_identity",
        target="github",
        assurance_level="google_fresh_reauth",
        security_version=1,
        settings=settings,
    )

    async def override_db():
        async with session_factory() as req_session:
            yield req_session

    fastapi_app.dependency_overrides[get_db] = override_db
    try:
        transport = ASGITransport(app=fastapi_app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Concurrent handoff exchange -> exactly 1 winner
            ex1, ex2 = await asyncio.gather(
                client.post(
                    "/api/v1/account/reauthenticate/exchange",
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Cookie": (
                            f"codeatlas_refresh_token={raw_refresh}; "
                            f"codeatlas_reauth_handoff={handoff}"
                        ),
                    },
                ),
                client.post(
                    "/api/v1/account/reauthenticate/exchange",
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Cookie": (
                            f"codeatlas_refresh_token={raw_refresh}; "
                            f"codeatlas_reauth_handoff={handoff}"
                        ),
                    },
                ),
            )
            assert sorted([ex1.status_code, ex2.status_code]) == [200, 401]

            # 2. OAuth callback racing with security_version change
            with (
                patch("app.services.account.get_settings") as mock_acct_settings,
                patch("app.api.routes.account.get_settings") as mock_route_settings,
            ):
                mock_settings = settings.model_copy(
                    update={
                        "google_client_id": "test-google-client-id",
                        "google_client_secret": "test-google-secret",
                    }
                )
                mock_acct_settings.return_value = mock_settings
                mock_route_settings.return_value = mock_settings

                start_resp = await client.post(
                    "/api/v1/account/reauthenticate/oauth/google/start",
                    json={"purpose": "link_identity", "target": "github"},
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Cookie": f"codeatlas_refresh_token={raw_refresh}",
                    },
                )
                assert start_resp.status_code == 200
                qs = parse_qs(urlparse(start_resp.json()["authorization_url"]).query)
                state = qs["state"][0]
                state_cookie = start_resp.cookies.get("codeatlas_reauth_oauth_state")
                assert state_cookie

                # Mutate security_version via password change before callback completes
                chg_resp = await client.post(
                    "/api/v1/account/password/change",
                    json={
                        "current_password": "InitialPass123!",
                        "new_password": "UpdatedRacePass1!",
                    },
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Cookie": f"codeatlas_refresh_token={raw_refresh}",
                    },
                )
                assert chg_resp.status_code == 200

                cb_resp = await client.get(
                    f"/api/v1/account/reauthenticate/oauth/google/callback?code=c&state={state}",
                    headers={"Cookie": f"codeatlas_reauth_oauth_state={state_cookie}"},
                    follow_redirects=False,
                )
                assert cb_resp.status_code == 302
                assert "reason=session_or_identity_invalid" in cb_resp.headers["location"]
                assert "codeatlas_reauth_handoff" not in cb_resp.cookies
    finally:
        fastapi_app.dependency_overrides.clear()
        await _cleanup_user(session_factory, user_id)
        await engine.dispose()


@pytest.mark.asyncio
async def test_transaction_rollback_after_partial_credential_mutation_and_throttling() -> None:
    engine = create_async_engine(get_test_database_url(), poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    settings = get_settings()
    user_id, email, family, raw_refresh = await _seed_user_session(session_factory)
    access_token = create_access_token(
        user_id, email, settings=settings, session_family=family, security_version=1
    )

    async def override_db():
        async with session_factory() as req_session:
            yield req_session

    fastapi_app.dependency_overrides[get_db] = override_db
    _password_failure_attempts.clear()
    try:
        transport = ASGITransport(app=fastapi_app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Simulated failure mid-mutation rolls back hashed_password & security_version
            with patch(
                "app.services.account._rotate_current_session_and_issue_tokens",
                side_effect=RuntimeError("simulated DB failure"),
            ):
                fail_resp = await client.post(
                    "/api/v1/account/password/change",
                    json={
                        "current_password": "InitialPass123!",
                        "new_password": "ShouldRollback1!",
                    },
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Cookie": f"codeatlas_refresh_token={raw_refresh}",
                    },
                )
            assert fail_resp.status_code == 500

            async with session_factory() as check_s:
                u = (await check_s.execute(select(User).where(User.id == user_id))).scalar_one()
                assert u.security_version == 1
                assert verify_password("InitialPass123!", u.hashed_password)

            # 2. Password attempt throttling -> 429 after 5 failed attempts
            for _ in range(5):
                bad = await client.post(
                    "/api/v1/account/reauthenticate",
                    json={
                        "password": "WrongPassword1!",
                        "purpose": "link_identity",
                        "target": "google",
                    },
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Cookie": f"codeatlas_refresh_token={raw_refresh}",
                    },
                )
                assert bad.status_code == 401

            throttled = await client.post(
                "/api/v1/account/reauthenticate",
                json={
                    "password": "InitialPass123!",
                    "purpose": "link_identity",
                    "target": "google",
                },
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Cookie": f"codeatlas_refresh_token={raw_refresh}",
                },
            )
            assert throttled.status_code == 429
            assert "retry-after" in throttled.headers
    finally:
        _password_failure_attempts.clear()
        fastapi_app.dependency_overrides.clear()
        await _cleanup_user(session_factory, user_id)
        await engine.dispose()

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import parse_qs, urlparse
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.dependencies import get_db
from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    create_reauth_proof,
    generate_secure_random_token,
    hash_password,
    hash_token,
)
from app.database.models import ConsumedSecurityToken, RefreshTokenSession, User, UserIdentity
from app.database.repositories import create_refresh_token, create_user_identity
from app.main import app as fastapi_app
from tests.conftest import get_test_database_url


async def _seed_user_pg(
    session_factory: async_sessionmaker,
    *,
    email: str,
    password: str | None = "ConcUnlink123!",
    providers: list[tuple[str, str]] | None = None,
    auth_method: str | None = "password",
) -> tuple[UUID, UUID, str, str]:
    user_id = uuid4()
    family = uuid4()
    raw_refresh = generate_secure_random_token()
    async with session_factory() as s:
        u = User(
            id=user_id,
            email=email,
            hashed_password=hash_password(password) if password else None,
            display_name="Conc Unlink",
            is_active=True,
            is_verified=True,
        )
        s.add(u)
        await s.flush()
        for prov, sub in providers or []:
            await create_user_identity(
                s,
                user_id=u.id,
                provider=prov,
                provider_user_id=sub,
                provider_email=email,
                is_email_verified=True,
            )
        await create_refresh_token(
            s,
            u.id,
            hash_token(raw_refresh),
            datetime.now(UTC) + timedelta(days=7),
            token_family=family,
            auth_method=auth_method,
        )
        await s.commit()
    access = create_access_token(
        user_id, email, settings=get_settings(), session_family=family, security_version=1
    )
    return user_id, family, access, raw_refresh


async def _cleanup(
    session_factory: async_sessionmaker,
    user_ids: list[UUID],
    extra_emails: list[str] | None = None,
) -> None:
    async with session_factory() as s:
        await s.execute(delete(ConsumedSecurityToken))
        if extra_emails:
            extra = (
                (await s.execute(select(User.id).where(User.email.in_(extra_emails))))
                .scalars()
                .all()
            )
            user_ids = [*user_ids, *extra]
        for uid in user_ids:
            await s.execute(delete(UserIdentity).where(UserIdentity.user_id == uid))
            await s.execute(delete(RefreshTokenSession).where(RefreshTokenSession.user_id == uid))
            await s.execute(delete(User).where(User.id == uid))
        await s.commit()


@pytest.mark.asyncio
async def test_concurrent_same_provider_and_different_provider_unlink_races() -> None:
    engine = create_async_engine(get_test_database_url(), poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    settings = get_settings()

    u1, f1, a1, r1 = await _seed_user_pg(
        session_factory,
        email=f"cu-same-{uuid4()}@codeatlas.dev",
        providers=[("github", f"gh-same-{uuid4()}")],
    )
    u2, f2, a2, r2 = await _seed_user_pg(
        session_factory,
        email=f"cu-diff-{uuid4()}@codeatlas.dev",
        providers=[("google", f"g-diff-{uuid4()}"), ("github", f"gh-diff-{uuid4()}")],
    )

    p1_a, _ = create_reauth_proof(
        user_id=u1,
        session_family=f1,
        purpose="unlink_identity",
        target="github",
        assurance_level="password_verified",
        security_version=1,
        settings=settings,
    )
    p1_b, _ = create_reauth_proof(
        user_id=u1,
        session_family=f1,
        purpose="unlink_identity",
        target="github",
        assurance_level="password_verified",
        security_version=1,
        settings=settings,
    )
    p2_g, _ = create_reauth_proof(
        user_id=u2,
        session_family=f2,
        purpose="unlink_identity",
        target="google",
        assurance_level="password_verified",
        security_version=1,
        settings=settings,
    )
    p2_gh, _ = create_reauth_proof(
        user_id=u2,
        session_family=f2,
        purpose="unlink_identity",
        target="github",
        assurance_level="password_verified",
        security_version=1,
        settings=settings,
    )

    async def override_db():
        async with session_factory() as req_s:
            yield req_s

    fastapi_app.dependency_overrides[get_db] = override_db
    try:
        transport = ASGITransport(app=fastapi_app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Two concurrent unlinks of the same provider -> 1 wins (200), 1 rejected (401/404)
            res_same = await asyncio.gather(
                client.delete(
                    "/api/v1/account/identities/github",
                    headers={
                        "Authorization": f"Bearer {a1}",
                        "Cookie": f"codeatlas_refresh_token={r1}",
                        "X-Reauth-Token": p1_a,
                    },
                ),
                client.delete(
                    "/api/v1/account/identities/github",
                    headers={
                        "Authorization": f"Bearer {a1}",
                        "Cookie": f"codeatlas_refresh_token={r1}",
                        "X-Reauth-Token": p1_b,
                    },
                ),
            )
            statuses_same = sorted([r.status_code for r in res_same])
            assert statuses_same[0] == 200 and statuses_same[1] in (401, 404)

            # 2. Two different identity removals racing on same user -> 1 wins, 1 rejected (401)
            res_diff = await asyncio.gather(
                client.delete(
                    "/api/v1/account/identities/google",
                    headers={
                        "Authorization": f"Bearer {a2}",
                        "Cookie": f"codeatlas_refresh_token={r2}",
                        "X-Reauth-Token": p2_g,
                    },
                ),
                client.delete(
                    "/api/v1/account/identities/github",
                    headers={
                        "Authorization": f"Bearer {a2}",
                        "Cookie": f"codeatlas_refresh_token={r2}",
                        "X-Reauth-Token": p2_gh,
                    },
                ),
            )
            statuses_diff = sorted([r.status_code for r in res_diff])
            assert statuses_diff == [200, 401]
    finally:
        fastapi_app.dependency_overrides.clear()
        await _cleanup(session_factory, [u1, u2])
        await engine.dispose()


@pytest.mark.asyncio
async def test_unlink_racing_with_refresh_logout_password_change_and_oauth_login() -> None:
    engine = create_async_engine(get_test_database_url(), poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    settings = get_settings()

    u_ref, f_ref, a_ref, r_ref = await _seed_user_pg(
        session_factory,
        email=f"u-ref-{uuid4()}@codeatlas.dev",
        providers=[("github", f"gh-ref-{uuid4()}")],
    )
    u_out, f_out, a_out, r_out = await _seed_user_pg(
        session_factory,
        email=f"u-out-{uuid4()}@codeatlas.dev",
        providers=[("github", f"gh-out-{uuid4()}")],
    )
    u_chg, f_chg, a_chg, r_chg = await _seed_user_pg(
        session_factory,
        email=f"u-chg-{uuid4()}@codeatlas.dev",
        providers=[("github", f"gh-chg-{uuid4()}")],
    )
    race_gh_id = 777555333
    race_email = f"u-log-{uuid4()}@codeatlas.dev"
    u_log, f_log, a_log, r_log = await _seed_user_pg(
        session_factory,
        email=race_email,
        providers=[("github", str(race_gh_id))],
    )

    p_ref, _ = create_reauth_proof(
        user_id=u_ref,
        session_family=f_ref,
        purpose="unlink_identity",
        target="github",
        assurance_level="password_verified",
        security_version=1,
        settings=settings,
    )
    p_out, _ = create_reauth_proof(
        user_id=u_out,
        session_family=f_out,
        purpose="unlink_identity",
        target="github",
        assurance_level="password_verified",
        security_version=1,
        settings=settings,
    )
    p_chg, _ = create_reauth_proof(
        user_id=u_chg,
        session_family=f_chg,
        purpose="unlink_identity",
        target="github",
        assurance_level="password_verified",
        security_version=1,
        settings=settings,
    )
    p_log, _ = create_reauth_proof(
        user_id=u_log,
        session_family=f_log,
        purpose="unlink_identity",
        target="github",
        assurance_level="password_verified",
        security_version=1,
        settings=settings,
    )

    async def override_db():
        async with session_factory() as req_s:
            yield req_s

    fastapi_app.dependency_overrides[get_db] = override_db
    try:
        transport = ASGITransport(app=fastapi_app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Unlink vs refresh -> [200, 401], zero deadlocks
            un_r, rf_r = await asyncio.gather(
                client.delete(
                    "/api/v1/account/identities/github",
                    headers={
                        "Authorization": f"Bearer {a_ref}",
                        "Cookie": f"codeatlas_refresh_token={r_ref}",
                        "X-Reauth-Token": p_ref,
                    },
                ),
                client.post(
                    "/api/v1/auth/refresh",
                    headers={"Cookie": f"codeatlas_refresh_token={r_ref}"},
                ),
            )
            assert sorted([un_r.status_code, rf_r.status_code]) == [200, 401]

            # 2. Unlink vs logout -> clean serialization
            client.cookies.clear()
            un_o, lo_o = await asyncio.gather(
                client.delete(
                    "/api/v1/account/identities/github",
                    headers={
                        "Authorization": f"Bearer {a_out}",
                        "Cookie": f"codeatlas_refresh_token={r_out}",
                        "X-Reauth-Token": p_out,
                    },
                ),
                client.post(
                    "/api/v1/auth/logout",
                    headers={"Cookie": f"codeatlas_refresh_token={r_out}"},
                ),
            )
            assert un_o.status_code in (200, 401)
            assert lo_o.status_code == 200

            # 3. Unlink vs password/change -> [200, 401]
            client.cookies.clear()
            un_c, ch_c = await asyncio.gather(
                client.delete(
                    "/api/v1/account/identities/github",
                    headers={
                        "Authorization": f"Bearer {a_chg}",
                        "Cookie": f"codeatlas_refresh_token={r_chg}",
                        "X-Reauth-Token": p_chg,
                    },
                ),
                client.post(
                    "/api/v1/account/password/change",
                    json={"current_password": "ConcUnlink123!", "new_password": "NewConcPass9!"},
                    headers={
                        "Authorization": f"Bearer {a_chg}",
                        "Cookie": f"codeatlas_refresh_token={r_chg}",
                    },
                ),
            )
            assert sorted([un_c.status_code, ch_c.status_code]) == [200, 401]

            # 4. Ordinary OAuth login racing with unlinking that same GitHub identity
            client.cookies.clear()
            mock_s = settings.model_copy(
                update={"github_client_id": "gh-id", "github_client_secret": "gh-sec"}
            )
            with (
                patch("app.api.routes.auth.get_settings", return_value=mock_s),
                patch("app.services.auth.get_settings", return_value=mock_s),
            ):
                s_log = await client.get("/api/v1/auth/github/start", follow_redirects=False)
                st_log = parse_qs(urlparse(s_log.headers["location"]).query)["state"][0]
                c_log = s_log.cookies.get("codeatlas_oauth_state")
                assert c_log

                tok = MagicMock()
                tok.status_code = 200
                tok.json.return_value = {"access_token": "gh-tok"}
                usr = MagicMock()
                usr.status_code = 200
                usr.json.return_value = {"id": race_gh_id, "login": "racelog"}
                em = MagicMock()
                em.status_code = 200
                em.json.return_value = [{"email": race_email, "primary": True, "verified": True}]
                gh_http = AsyncMock()
                gh_http.__aenter__.return_value = gh_http
                gh_http.post.return_value = tok
                gh_http.get.side_effect = [usr, em]

                with patch("app.services.auth.httpx.AsyncClient", return_value=gh_http):
                    un_l, cb_l = await asyncio.gather(
                        client.delete(
                            "/api/v1/account/identities/github",
                            headers={
                                "Authorization": f"Bearer {a_log}",
                                "Cookie": f"codeatlas_refresh_token={r_log}",
                                "X-Reauth-Token": p_log,
                            },
                        ),
                        client.get(
                            f"/api/v1/auth/github/callback?code=clog&state={st_log}",
                            headers={"Cookie": f"codeatlas_oauth_state={c_log}"},
                            follow_redirects=False,
                        ),
                    )
                assert un_l.status_code == 200
                assert cb_l.status_code in (302, 307)
    finally:
        fastapi_app.dependency_overrides.clear()
        await _cleanup(session_factory, [u_ref, u_out, u_chg, u_log], extra_emails=[race_email])
        await engine.dispose()


@pytest.mark.asyncio
async def test_unlink_rollback_and_task_4p4_followup_linking_races() -> None:
    engine = create_async_engine(get_test_database_url(), poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    settings = get_settings()

    u1, f1, a1, r1 = await _seed_user_pg(
        session_factory,
        email=f"u-rb-{uuid4()}@codeatlas.dev",
        providers=[("github", f"gh-rb-{uuid4()}")],
    )
    # Task 4P.4 follow-up: user B has email matching user A's linked GitHub email (no merging!)
    u_b_email = f"match-email-{uuid4()}@codeatlas.dev"
    u_b, _, _, _ = await _seed_user_pg(session_factory, email=u_b_email)
    u_a, f_a, a_a, r_a = await _seed_user_pg(session_factory, email=f"u-a-{uuid4()}@codeatlas.dev")

    p1, _ = create_reauth_proof(
        user_id=u1,
        session_family=f1,
        purpose="unlink_identity",
        target="github",
        assurance_level="password_verified",
        security_version=1,
        settings=settings,
    )
    p_a, _ = create_reauth_proof(
        user_id=u_a,
        session_family=f_a,
        purpose="link_identity",
        target="github",
        assurance_level="password_verified",
        security_version=1,
        settings=settings,
    )

    async def override_db():
        async with session_factory() as req_s:
            yield req_s

    fastapi_app.dependency_overrides[get_db] = override_db
    try:
        transport = ASGITransport(app=fastapi_app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Rollback after mid-unlink failure preserves identity and security_version
            with patch(
                "app.services.account.revoke_other_user_sessions",
                side_effect=RuntimeError("simulated unlink failure"),
            ):
                fail_u = await client.delete(
                    "/api/v1/account/identities/github",
                    headers={
                        "Authorization": f"Bearer {a1}",
                        "Cookie": f"codeatlas_refresh_token={r1}",
                        "X-Reauth-Token": p1,
                    },
                )
            assert fail_u.status_code == 500

            async with session_factory() as chk:
                u1_row = (await chk.execute(select(User).where(User.id == u1))).scalar_one()
                assert u1_row.security_version == 1
                id_rows = (
                    (await chk.execute(select(UserIdentity).where(UserIdentity.user_id == u1)))
                    .scalars()
                    .all()
                )
                assert len(id_rows) == 1

            # 2. Task 4P.4 follow-up: link vs refresh + matching email without merge
            mock_s = settings.model_copy(
                update={"github_client_id": "gh-id", "github_client_secret": "gh-sec"}
            )
            with (
                patch("app.services.account.get_settings", return_value=mock_s),
                patch("app.api.routes.account.get_settings", return_value=mock_s),
                patch("app.api.routes.auth.get_settings", return_value=mock_s),
            ):
                s_a = await client.post(
                    "/api/v1/account/identities/github/link",
                    headers={
                        "Authorization": f"Bearer {a_a}",
                        "Cookie": f"codeatlas_refresh_token={r_a}",
                        "X-Reauth-Token": p_a,
                    },
                )
                st_a = parse_qs(urlparse(s_a.json()["authorization_url"]).query)["state"][0]
                c_a = s_a.cookies.get("codeatlas_oauth_state")
                assert c_a

                tok = MagicMock()
                tok.status_code = 200
                tok.json.return_value = {"access_token": "gh-tok"}
                usr = MagicMock()
                usr.status_code = 200
                usr.json.return_value = {"id": 444333222, "login": "matchuser"}
                em = MagicMock()
                em.status_code = 200
                em.json.return_value = [{"email": u_b_email, "primary": True, "verified": True}]
                gh_http = AsyncMock()
                gh_http.__aenter__.return_value = gh_http
                gh_http.post.return_value = tok
                gh_http.get.side_effect = [usr, em]

                with patch("app.api.routes.auth.httpx.AsyncClient", return_value=gh_http):
                    cb_a, rf_a = await asyncio.gather(
                        client.get(
                            f"/api/v1/auth/github/callback?code=ca&state={st_a}",
                            headers={
                                "Cookie": (
                                    f"codeatlas_oauth_state={c_a}; codeatlas_refresh_token={r_a}"
                                )
                            },
                            follow_redirects=False,
                        ),
                        client.post(
                            "/api/v1/auth/refresh",
                            headers={"Cookie": f"codeatlas_refresh_token={r_a}"},
                        ),
                    )
                assert cb_a.status_code == 302
                assert rf_a.status_code in (200, 401)
                # If linking won, identity belongs to u_a and u_b was never merged
                if "link_status=success" in cb_a.headers["location"]:
                    async with session_factory() as chk2:
                        ident = (
                            await chk2.execute(
                                select(UserIdentity).where(
                                    UserIdentity.provider == "github",
                                    UserIdentity.provider_user_id == "444333222",
                                )
                            )
                        ).scalar_one()
                        assert ident.user_id == u_a
    finally:
        fastapi_app.dependency_overrides.clear()
        await _cleanup(session_factory, [u1, u_a, u_b])
        await engine.dispose()


@pytest.mark.asyncio
async def test_unlink_racing_with_initial_password_setup() -> None:
    """Verify concurrent GitHub unlink and initial password setup remain atomic."""
    engine = create_async_engine(get_test_database_url(), poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def _override_get_db():
        async with session_factory() as s:
            yield s

    u1, fam1, acc1, ref1 = await _seed_user_pg(
        session_factory,
        email=f"unlink-setpw-{uuid4().hex[:8]}@example.com",
        password=None,
        providers=[("google", "goog-setpw-1"), ("github", "gh-setpw-1")],
        auth_method="google",
    )
    settings = get_settings()

    try:
        fastapi_app.dependency_overrides[get_db] = _override_get_db
        p_unlink, _ = create_reauth_proof(
            user_id=u1,
            session_family=fam1,
            security_version=1,
            purpose="unlink_identity",
            target="github",
            assurance_level="google_fresh_reauth",
            settings=settings,
        )
        p_setpw, _ = create_reauth_proof(
            user_id=u1,
            session_family=fam1,
            security_version=1,
            purpose="set_password",
            target=None,
            assurance_level="google_fresh_reauth",
            settings=settings,
        )

        async with AsyncClient(
            transport=ASGITransport(app=fastapi_app), base_url="http://testserver"
        ) as client:
            unlink_res, setpw_res = await asyncio.gather(
                client.delete(
                    "/api/v1/account/identities/github",
                    headers={
                        "Authorization": f"Bearer {acc1}",
                        "Cookie": f"codeatlas_refresh_token={ref1}",
                        "X-Reauth-Token": p_unlink,
                    },
                ),
                client.post(
                    "/api/v1/account/password/set",
                    json={"new_password": "InitialSetPw123!"},
                    headers={
                        "Authorization": f"Bearer {acc1}",
                        "Cookie": f"codeatlas_refresh_token={ref1}",
                        "X-Reauth-Token": p_setpw,
                    },
                ),
            )

        statuses = {unlink_res.status_code, setpw_res.status_code}
        assert 200 in statuses
        assert unlink_res.status_code in (200, 401, 403, 409)
        assert setpw_res.status_code in (200, 401, 403, 409)

        async with session_factory() as chk:
            user_row = (await chk.execute(select(User).where(User.id == u1))).scalar_one()
            idents = (
                (await chk.execute(select(UserIdentity).where(UserIdentity.user_id == u1)))
                .scalars()
                .all()
            )
            usable_methods = (1 if user_row.hashed_password else 0) + len(idents)
            assert usable_methods >= 1
            # security_version incremented cleanly for each committed mutation (2 or 3)
            expected_sv = (
                1
                + (1 if unlink_res.status_code == 200 else 0)
                + (1 if setpw_res.status_code == 200 else 0)
            )
            assert user_row.security_version == expected_sv
    finally:
        fastapi_app.dependency_overrides.clear()
        await _cleanup(session_factory, [u1])
        await engine.dispose()

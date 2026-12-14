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
from app.database.repositories import create_refresh_token
from app.main import app as fastapi_app
from tests.conftest import get_test_database_url


async def _seed_pwd_user(
    session_factory: async_sessionmaker,
    *,
    email: str,
) -> tuple[UUID, UUID, str, str]:
    user_id = uuid4()
    family = uuid4()
    raw_refresh = generate_secure_random_token()
    async with session_factory() as s:
        u = User(
            id=user_id,
            email=email,
            hashed_password=hash_password("ConcurrentLink123!"),
            display_name="Conc Link User",
            is_active=True,
            is_verified=True,
        )
        s.add(u)
        await s.flush()
        await create_refresh_token(
            s,
            u.id,
            hash_token(raw_refresh),
            datetime.now(UTC) + timedelta(days=7),
            token_family=family,
            auth_method="password",
        )
        await s.commit()
    access = create_access_token(
        user_id, email, settings=get_settings(), session_family=family, security_version=1
    )
    return user_id, family, access, raw_refresh


async def _cleanup_users(
    session_factory: async_sessionmaker, user_ids: list[UUID], extra_emails: list[str] | None = None
) -> None:
    async with session_factory() as s:
        await s.execute(delete(ConsumedSecurityToken))
        if extra_emails:
            extra_ids = (
                (await s.execute(select(User.id).where(User.email.in_(extra_emails))))
                .scalars()
                .all()
            )
            user_ids = [*user_ids, *extra_ids]
        for uid in user_ids:
            await s.execute(delete(UserIdentity).where(UserIdentity.user_id == uid))
            await s.execute(delete(RefreshTokenSession).where(RefreshTokenSession.user_id == uid))
            await s.execute(delete(User).where(User.id == uid))
        await s.commit()


def _mock_gh_http(github_id: int, email: str) -> AsyncMock:
    tok = MagicMock()
    tok.status_code = 200
    tok.json.return_value = {"access_token": f"gh-tok-{github_id}"}
    usr = MagicMock()
    usr.status_code = 200
    usr.json.return_value = {"id": github_id, "login": f"user{github_id}"}
    emails = MagicMock()
    emails.status_code = 200
    emails.json.return_value = [{"email": email, "primary": True, "verified": True}]

    client = AsyncMock()
    client.__aenter__.return_value = client
    client.post.return_value = tok
    client.get.side_effect = [usr, emails]
    return client


@pytest.mark.asyncio
async def test_cross_user_concurrent_linking_same_provider_identity() -> None:
    engine = create_async_engine(get_test_database_url(), poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    settings = get_settings()

    u1, f1, a1, r1 = await _seed_pwd_user(session_factory, email=f"cu1-{uuid4()}@codeatlas.dev")
    u2, f2, a2, r2 = await _seed_pwd_user(session_factory, email=f"cu2-{uuid4()}@codeatlas.dev")
    shared_gh_id = 888999001

    p1, _ = create_reauth_proof(
        user_id=u1,
        session_family=f1,
        purpose="link_identity",
        target="github",
        assurance_level="password_verified",
        security_version=1,
        settings=settings,
    )
    p2, _ = create_reauth_proof(
        user_id=u2,
        session_family=f2,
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
        mock_settings = settings.model_copy(
            update={"github_client_id": "gh-id", "github_client_secret": "gh-sec"}
        )
        with (
            patch("app.services.account.get_settings", return_value=mock_settings),
            patch("app.api.routes.account.get_settings", return_value=mock_settings),
            patch("app.api.routes.auth.get_settings", return_value=mock_settings),
        ):
            transport = ASGITransport(app=fastapi_app, raise_app_exceptions=False)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                s1 = await client.post(
                    "/api/v1/account/identities/github/link",
                    headers={
                        "Authorization": f"Bearer {a1}",
                        "Cookie": f"codeatlas_refresh_token={r1}",
                        "X-Reauth-Token": p1,
                    },
                )
                s2 = await client.post(
                    "/api/v1/account/identities/github/link",
                    headers={
                        "Authorization": f"Bearer {a2}",
                        "Cookie": f"codeatlas_refresh_token={r2}",
                        "X-Reauth-Token": p2,
                    },
                )
                st1 = parse_qs(urlparse(s1.json()["authorization_url"]).query)["state"][0]
                st2 = parse_qs(urlparse(s2.json()["authorization_url"]).query)["state"][0]
                c1 = s1.cookies.get("codeatlas_oauth_state")
                c2 = s2.cookies.get("codeatlas_oauth_state")
                assert c1 and c2

                with patch(
                    "app.api.routes.auth.httpx.AsyncClient",
                    side_effect=[
                        _mock_gh_http(shared_gh_id, "shared1@example.com"),
                        _mock_gh_http(shared_gh_id, "shared2@example.com"),
                    ],
                ):
                    cb1, cb2 = await asyncio.gather(
                        client.get(
                            f"/api/v1/auth/github/callback?code=c1&state={st1}",
                            headers={
                                "Cookie": (
                                    f"codeatlas_oauth_state={c1}; codeatlas_refresh_token={r1}"
                                )
                            },
                            follow_redirects=False,
                        ),
                        client.get(
                            f"/api/v1/auth/github/callback?code=c2&state={st2}",
                            headers={
                                "Cookie": (
                                    f"codeatlas_oauth_state={c2}; codeatlas_refresh_token={r2}"
                                )
                            },
                            follow_redirects=False,
                        ),
                    )
                locs = [cb1.headers["location"], cb2.headers["location"]]
                assert sum("link_status=success" in loc for loc in locs) == 1
                assert sum("link_status=error" in loc for loc in locs) == 1

        async with session_factory() as verify_s:
            rows = (
                (
                    await verify_s.execute(
                        select(UserIdentity).where(
                            UserIdentity.provider == "github",
                            UserIdentity.provider_user_id == str(shared_gh_id),
                        )
                    )
                )
                .scalars()
                .all()
            )
            assert len(rows) == 1
            assert rows[0].user_id in (u1, u2)
    finally:
        fastapi_app.dependency_overrides.clear()
        await _cleanup_users(session_factory, [u1, u2])
        await engine.dispose()


@pytest.mark.asyncio
async def test_same_user_callback_replay_and_password_change_race() -> None:
    engine = create_async_engine(get_test_database_url(), poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    settings = get_settings()

    u1, f1, a1, r1 = await _seed_pwd_user(session_factory, email=f"race1-{uuid4()}@codeatlas.dev")
    u2, f2, a2, r2 = await _seed_pwd_user(session_factory, email=f"race2-{uuid4()}@codeatlas.dev")

    p1, _ = create_reauth_proof(
        user_id=u1,
        session_family=f1,
        purpose="link_identity",
        target="github",
        assurance_level="password_verified",
        security_version=1,
        settings=settings,
    )
    p2, _ = create_reauth_proof(
        user_id=u2,
        session_family=f2,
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
        mock_settings = settings.model_copy(
            update={"github_client_id": "gh-id", "github_client_secret": "gh-sec"}
        )
        with (
            patch("app.services.account.get_settings", return_value=mock_settings),
            patch("app.api.routes.account.get_settings", return_value=mock_settings),
            patch("app.api.routes.auth.get_settings", return_value=mock_settings),
        ):
            transport = ASGITransport(app=fastapi_app, raise_app_exceptions=False)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                # 1. Two callbacks racing for the SAME linking transaction
                s1 = await client.post(
                    "/api/v1/account/identities/github/link",
                    headers={
                        "Authorization": f"Bearer {a1}",
                        "Cookie": f"codeatlas_refresh_token={r1}",
                        "X-Reauth-Token": p1,
                    },
                )
                st1 = parse_qs(urlparse(s1.json()["authorization_url"]).query)["state"][0]
                c1 = s1.cookies.get("codeatlas_oauth_state")
                assert c1

                with patch(
                    "app.api.routes.auth.httpx.AsyncClient",
                    return_value=_mock_gh_http(7776661, "r1@example.com"),
                ):
                    cb_a, cb_b = await asyncio.gather(
                        client.get(
                            f"/api/v1/auth/github/callback?code=c1&state={st1}",
                            headers={
                                "Cookie": (
                                    f"codeatlas_oauth_state={c1}; codeatlas_refresh_token={r1}"
                                )
                            },
                            follow_redirects=False,
                        ),
                        client.get(
                            f"/api/v1/auth/github/callback?code=c1&state={st1}",
                            headers={
                                "Cookie": (
                                    f"codeatlas_oauth_state={c1}; codeatlas_refresh_token={r1}"
                                )
                            },
                            follow_redirects=False,
                        ),
                    )
                locs = [cb_a.headers["location"], cb_b.headers["location"]]
                assert sum("link_status=success" in loc for loc in locs) == 1
                assert sum("reason=replayed_state" in loc for loc in locs) == 1

                # 2. Linking callback racing with password change
                client.cookies.clear()
                s2 = await client.post(
                    "/api/v1/account/identities/github/link",
                    headers={
                        "Authorization": f"Bearer {a2}",
                        "Cookie": f"codeatlas_refresh_token={r2}",
                        "X-Reauth-Token": p2,
                    },
                )
                st2 = parse_qs(urlparse(s2.json()["authorization_url"]).query)["state"][0]
                c2 = s2.cookies.get("codeatlas_oauth_state")
                assert c2

                with patch(
                    "app.api.routes.auth.httpx.AsyncClient",
                    return_value=_mock_gh_http(7776662, "r2@example.com"),
                ):
                    cb2, chg2 = await asyncio.gather(
                        client.get(
                            f"/api/v1/auth/github/callback?code=c2&state={st2}",
                            headers={
                                "Cookie": (
                                    f"codeatlas_oauth_state={c2}; codeatlas_refresh_token={r2}"
                                )
                            },
                            follow_redirects=False,
                        ),
                        client.post(
                            "/api/v1/account/password/change",
                            json={
                                "current_password": "ConcurrentLink123!",
                                "new_password": "ChangedRacePass9!",
                            },
                            headers={
                                "Authorization": f"Bearer {a2}",
                                "Cookie": f"codeatlas_refresh_token={r2}",
                            },
                        ),
                    )
                assert cb2.status_code == 302
                assert chg2.status_code in (200, 401)
                # Exactly one mutation wins; never both succeeding on stale sv/refresh
                assert not (
                    "link_status=success" in cb2.headers["location"] and chg2.status_code == 200
                )
    finally:
        fastapi_app.dependency_overrides.clear()
        await _cleanup_users(session_factory, [u1, u2])
        await engine.dispose()


@pytest.mark.asyncio
async def test_ordinary_oauth_login_racing_with_explicit_linking() -> None:
    engine = create_async_engine(get_test_database_url(), poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    settings = get_settings()

    u1, f1, a1, r1 = await _seed_pwd_user(session_factory, email=f"lvsl-{uuid4()}@codeatlas.dev")
    race_gh_id = 999111222
    race_gh_email = f"race-login-{uuid4()}@example.com"

    p1, _ = create_reauth_proof(
        user_id=u1,
        session_family=f1,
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
        mock_settings = settings.model_copy(
            update={"github_client_id": "gh-id", "github_client_secret": "gh-sec"}
        )
        with (
            patch("app.services.account.get_settings", return_value=mock_settings),
            patch("app.api.routes.account.get_settings", return_value=mock_settings),
            patch("app.api.routes.auth.get_settings", return_value=mock_settings),
            patch("app.services.auth.get_settings", return_value=mock_settings),
        ):
            transport = ASGITransport(app=fastapi_app, raise_app_exceptions=False)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                s_link = await client.post(
                    "/api/v1/account/identities/github/link",
                    headers={
                        "Authorization": f"Bearer {a1}",
                        "Cookie": f"codeatlas_refresh_token={r1}",
                        "X-Reauth-Token": p1,
                    },
                )
                st_link = parse_qs(urlparse(s_link.json()["authorization_url"]).query)["state"][0]
                c_link = s_link.cookies.get("codeatlas_oauth_state")

                s_login = await client.get("/api/v1/auth/github/start", follow_redirects=False)
                st_login = parse_qs(urlparse(s_login.headers["location"]).query)["state"][0]
                c_login = s_login.cookies.get("codeatlas_oauth_state")
                assert c_link and c_login

                with (
                    patch(
                        "app.api.routes.auth.httpx.AsyncClient",
                        return_value=_mock_gh_http(race_gh_id, race_gh_email),
                    ),
                    patch(
                        "app.services.auth.httpx.AsyncClient",
                        return_value=_mock_gh_http(race_gh_id, race_gh_email),
                    ),
                ):
                    cb_link, cb_login = await asyncio.gather(
                        client.get(
                            f"/api/v1/auth/github/callback?code=clink&state={st_link}",
                            headers={
                                "Cookie": (
                                    f"codeatlas_oauth_state={c_link}; codeatlas_refresh_token={r1}"
                                )
                            },
                            follow_redirects=False,
                        ),
                        client.get(
                            f"/api/v1/auth/github/callback?code=clogin&state={st_login}",
                            headers={"Cookie": f"codeatlas_oauth_state={c_login}"},
                            follow_redirects=False,
                        ),
                    )
                assert cb_link.status_code in (302, 307)
                assert cb_login.status_code in (302, 307)

        async with session_factory() as verify_s:
            idents = (
                (
                    await verify_s.execute(
                        select(UserIdentity).where(
                            UserIdentity.provider == "github",
                            UserIdentity.provider_user_id == str(race_gh_id),
                        )
                    )
                )
                .scalars()
                .all()
            )
            assert len(idents) == 1
            # If link won, no orphaned User was created for race_gh_email
            if idents[0].user_id == u1:
                orphan = (
                    await verify_s.execute(select(User).where(User.email == race_gh_email))
                ).scalar_one_or_none()
                assert orphan is None
    finally:
        fastapi_app.dependency_overrides.clear()
        await _cleanup_users(session_factory, [u1], extra_emails=[race_gh_email])
        await engine.dispose()


@pytest.mark.asyncio
async def test_linking_callback_racing_with_logout_and_distinct_transactions() -> None:
    """Verify linking callback vs logout race and distinct same-provider linking races."""
    engine = create_async_engine(get_test_database_url(), poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def _override_get_db():
        async with session_factory() as s:
            yield s

    u_logout, fam_logout, acc_logout, ref_logout = await _seed_pwd_user(
        session_factory, email=f"link-logout-{uuid4().hex[:8]}@example.com"
    )
    u_dup, fam_dup, acc_dup, ref_dup = await _seed_pwd_user(
        session_factory, email=f"link-dup-{uuid4().hex[:8]}@example.com"
    )

    settings = get_settings()
    mock_settings = settings.model_copy(
        update={
            "github_client_id": "test-gh-id",
            "github_client_secret": "test-gh-secret",
        }
    )

    try:
        fastapi_app.dependency_overrides[get_db] = _override_get_db
        with (
            patch("app.services.account.get_settings", return_value=mock_settings),
            patch("app.api.routes.account.get_settings", return_value=mock_settings),
            patch("app.api.routes.auth.get_settings", return_value=mock_settings),
        ):
            async with AsyncClient(
                transport=ASGITransport(app=fastapi_app), base_url="http://testserver"
            ) as client:
                # 1. Linking callback vs logout race
                p_logout, _ = create_reauth_proof(
                    user_id=u_logout,
                    session_family=fam_logout,
                    security_version=1,
                    purpose="link_identity",
                    target="github",
                    assurance_level="password_verified",
                    settings=mock_settings,
                )
                s_logout = await client.post(
                    "/api/v1/account/identities/github/link",
                    headers={
                        "Authorization": f"Bearer {acc_logout}",
                        "Cookie": f"codeatlas_refresh_token={ref_logout}",
                        "X-Reauth-Token": p_logout,
                    },
                )
                assert s_logout.status_code == 200
                st_logout = parse_qs(urlparse(s_logout.json()["authorization_url"]).query)["state"][
                    0
                ]
                c_logout = s_logout.cookies.get("codeatlas_oauth_state")
                assert c_logout

                with patch(
                    "app.api.routes.auth.httpx.AsyncClient",
                    return_value=_mock_gh_http(910111, "logout-race@example.com"),
                ):
                    cb_res, logout_res = await asyncio.gather(
                        client.get(
                            f"/api/v1/auth/github/callback?code=c1&state={st_logout}",
                            headers={
                                "Cookie": (
                                    f"codeatlas_oauth_state={c_logout}; "
                                    f"codeatlas_refresh_token={ref_logout}"
                                )
                            },
                            follow_redirects=False,
                        ),
                        client.post(
                            "/api/v1/auth/logout",
                            headers={"Cookie": f"codeatlas_refresh_token={ref_logout}"},
                        ),
                    )
                assert cb_res.status_code in (302, 307)
                assert logout_res.status_code == 200

                async with session_factory() as chk_s:
                    rf_row = (
                        await chk_s.execute(
                            select(RefreshTokenSession).where(
                                RefreshTokenSession.token_family == fam_logout
                            )
                        )
                    ).scalar_one()
                    assert rf_row.is_revoked is True

                # 2. Two distinct linking transactions for (u_dup, github) with different subjects
                p_dup1, _ = create_reauth_proof(
                    user_id=u_dup,
                    session_family=fam_dup,
                    security_version=1,
                    purpose="link_identity",
                    target="github",
                    assurance_level="password_verified",
                    settings=mock_settings,
                )
                p_dup2, _ = create_reauth_proof(
                    user_id=u_dup,
                    session_family=fam_dup,
                    security_version=1,
                    purpose="link_identity",
                    target="github",
                    assurance_level="password_verified",
                    settings=mock_settings,
                )
                s1 = await client.post(
                    "/api/v1/account/identities/github/link",
                    headers={
                        "Authorization": f"Bearer {acc_dup}",
                        "Cookie": f"codeatlas_refresh_token={ref_dup}",
                        "X-Reauth-Token": p_dup1,
                    },
                )
                s2 = await client.post(
                    "/api/v1/account/identities/github/link",
                    headers={
                        "Authorization": f"Bearer {acc_dup}",
                        "Cookie": f"codeatlas_refresh_token={ref_dup}",
                        "X-Reauth-Token": p_dup2,
                    },
                )
                assert s1.status_code == 200 and s2.status_code == 200
                st1 = parse_qs(urlparse(s1.json()["authorization_url"]).query)["state"][0]
                st2 = parse_qs(urlparse(s2.json()["authorization_url"]).query)["state"][0]
                c1 = s1.cookies.get("codeatlas_oauth_state")
                c2 = s2.cookies.get("codeatlas_oauth_state")
                assert c1 and c2

                gh_clients = [
                    _mock_gh_http(910221, "dup1@example.com"),
                    _mock_gh_http(910222, "dup2@example.com"),
                ]
                with patch("app.api.routes.auth.httpx.AsyncClient", side_effect=gh_clients):
                    r_dup1, r_dup2 = await asyncio.gather(
                        client.get(
                            f"/api/v1/auth/github/callback?code=d1&state={st1}",
                            headers={
                                "Cookie": (
                                    f"codeatlas_oauth_state={c1}; codeatlas_refresh_token={ref_dup}"
                                )
                            },
                            follow_redirects=False,
                        ),
                        client.get(
                            f"/api/v1/auth/github/callback?code=d2&state={st2}",
                            headers={
                                "Cookie": (
                                    f"codeatlas_oauth_state={c2}; codeatlas_refresh_token={ref_dup}"
                                )
                            },
                            follow_redirects=False,
                        ),
                    )
                locs = [r_dup1.headers["location"], r_dup2.headers["location"]]
                assert sum("link_status=success" in loc for loc in locs) == 1
                assert (
                    sum(
                        "link_status=already_linked" in loc or "link_status=error" in loc
                        for loc in locs
                    )
                    == 1
                )

                async with session_factory() as chk_dup:
                    gh_idents = (
                        (
                            await chk_dup.execute(
                                select(UserIdentity).where(
                                    UserIdentity.user_id == u_dup,
                                    UserIdentity.provider == "github",
                                )
                            )
                        )
                        .scalars()
                        .all()
                    )
                    assert len(gh_idents) == 1
    finally:
        fastapi_app.dependency_overrides.clear()
        await _cleanup_users(session_factory, [u_logout, u_dup])
        await engine.dispose()

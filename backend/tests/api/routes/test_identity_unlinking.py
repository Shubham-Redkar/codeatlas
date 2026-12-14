from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_db
from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    create_reauth_proof,
    decode_access_token,
    generate_secure_random_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.database.models import RefreshTokenSession, Repository, User
from app.database.repositories import create_refresh_token, create_user_identity
from app.main import app as fastapi_app


@pytest_asyncio.fixture
async def unlink_client(db_session: AsyncSession):
    async def override_get_db():
        yield db_session

    fastapi_app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=fastapi_app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    fastapi_app.dependency_overrides.clear()


async def _seed_account(
    db_session: AsyncSession,
    *,
    email: str | None = None,
    password: str | None = "SecurePass123!",
    providers: list[tuple[str, str]] | None = None,
    session_auth_method: str | None = "password",
) -> tuple[User, str, str, object]:
    user = User(
        email=email or f"unlink-{uuid4()}@codeatlas.dev",
        hashed_password=hash_password(password) if password else None,
        display_name="Unlink User",
        is_active=True,
        is_verified=True,
    )
    db_session.add(user)
    await db_session.flush()

    for prov, sub in providers or []:
        await create_user_identity(
            db_session,
            user_id=user.id,
            provider=prov,
            provider_user_id=sub,
            provider_email=user.email,
            is_email_verified=True,
        )

    family = uuid4()
    raw_refresh = generate_secure_random_token()
    await create_refresh_token(
        db_session,
        user.id,
        hash_token(raw_refresh),
        datetime.now(UTC) + timedelta(days=7),
        token_family=family,
        auth_method=session_auth_method,
    )
    await db_session.flush()

    access = create_access_token(
        user.id,
        user.email,
        settings=get_settings(),
        session_family=family,
        security_version=user.security_version,
    )
    return user, access, raw_refresh, family


@pytest.mark.asyncio
async def test_unlink_all_seven_eligibility_combinations_and_remaining_method_policy(
    unlink_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    settings = get_settings()

    # 1. Google-only -> reject last method (409)
    u_g, a_g, r_g, f_g = await _seed_account(
        db_session,
        password=None,
        providers=[("google", f"g-last-{uuid4()}")],
        session_auth_method="google",
    )
    p_g, _ = create_reauth_proof(
        user_id=u_g.id,
        session_family=f_g,  # type: ignore[arg-type]
        purpose="unlink_identity",
        target="google",
        assurance_level="google_fresh_reauth",
        security_version=u_g.security_version,
        settings=settings,
    )
    resp_g_last = await unlink_client.delete(
        "/api/v1/account/identities/google",
        headers={
            "Authorization": f"Bearer {a_g}",
            "Cookie": f"codeatlas_refresh_token={r_g}",
            "X-Reauth-Token": p_g,
        },
    )
    assert resp_g_last.status_code == 409

    # 2. GitHub-only -> reject last method (409)
    u_gh, a_gh, r_gh, f_gh = await _seed_account(
        db_session,
        password=None,
        providers=[("github", f"gh-last-{uuid4()}")],
        session_auth_method="github",
    )
    p_gh, _ = create_reauth_proof(
        user_id=u_gh.id,
        session_family=f_gh,  # type: ignore[arg-type]
        purpose="unlink_identity",
        target="github",
        assurance_level="github_session_reauth",
        security_version=u_gh.security_version,
        settings=settings,
    )
    resp_gh_last = await unlink_client.delete(
        "/api/v1/account/identities/github",
        headers={
            "Authorization": f"Bearer {a_gh}",
            "Cookie": f"codeatlas_refresh_token={r_gh}",
            "X-Reauth-Token": p_gh,
        },
    )
    assert resp_gh_last.status_code == 409

    # 3. Password + Google -> unlink Google succeeds with password_verified
    u_pg, a_pg, r_pg, f_pg = await _seed_account(
        db_session,
        providers=[("google", f"g-pg-{uuid4()}")],
        session_auth_method="password",
    )
    p_pg, _ = create_reauth_proof(
        user_id=u_pg.id,
        session_family=f_pg,  # type: ignore[arg-type]
        purpose="unlink_identity",
        target="google",
        assurance_level="password_verified",
        security_version=u_pg.security_version,
        settings=settings,
    )
    resp_pg = await unlink_client.delete(
        "/api/v1/account/identities/google",
        headers={
            "Authorization": f"Bearer {a_pg}",
            "Cookie": f"codeatlas_refresh_token={r_pg}",
            "X-Reauth-Token": p_pg,
        },
    )
    assert resp_pg.status_code == 200
    assert resp_pg.headers.get("cache-control") == "no-store"

    # Unconnected provider after removal -> 404
    new_tok_pg = resp_pg.json()["access_token"]
    new_ref_pg = resp_pg.cookies.get("codeatlas_refresh_token")
    await db_session.refresh(u_pg)
    p_pg_again, _ = create_reauth_proof(
        user_id=u_pg.id,
        session_family=f_pg,  # type: ignore[arg-type]
        purpose="unlink_identity",
        target="google",
        assurance_level="password_verified",
        security_version=u_pg.security_version,
        settings=settings,
    )
    resp_404 = await unlink_client.delete(
        "/api/v1/account/identities/google",
        headers={
            "Authorization": f"Bearer {new_tok_pg}",
            "Cookie": f"codeatlas_refresh_token={new_ref_pg}",
            "X-Reauth-Token": p_pg_again,
        },
    )
    assert resp_404.status_code == 404

    # 4. Google + GitHub -> cannot unlink Google (even at /reauthenticate/oauth/google/start -> 403)
    u_ggh, a_ggh, r_ggh, f_ggh = await _seed_account(
        db_session,
        password=None,
        providers=[("google", f"g-ggh-{uuid4()}"), ("github", f"gh-ggh-{uuid4()}")],
        session_auth_method="google",
    )
    with patch("app.services.account.get_settings") as mock_acct_s:
        mock_acct_s.return_value = settings.model_copy(
            update={"google_client_id": "g-id", "google_client_secret": "g-sec"}
        )
        reauth_self = await unlink_client.post(
            "/api/v1/account/reauthenticate/oauth/google/start",
            json={"purpose": "unlink_identity", "target": "google"},
            headers={
                "Authorization": f"Bearer {a_ggh}",
                "Cookie": f"codeatlas_refresh_token={r_ggh}",
            },
        )
    assert reauth_self.status_code == 403

    # Google proof crafted for removing Google must also be rejected at DELETE (403)
    p_g_self, _ = create_reauth_proof(
        user_id=u_ggh.id,
        session_family=f_ggh,  # type: ignore[arg-type]
        purpose="unlink_identity",
        target="google",
        assurance_level="google_fresh_reauth",
        security_version=u_ggh.security_version,
        settings=settings,
    )
    resp_g_self = await unlink_client.delete(
        "/api/v1/account/identities/google",
        headers={
            "Authorization": f"Bearer {a_ggh}",
            "Cookie": f"codeatlas_refresh_token={r_ggh}",
            "X-Reauth-Token": p_g_self,
        },
    )
    assert resp_g_self.status_code == 403

    # 5. Google + GitHub -> unlink GitHub with google_fresh_reauth succeeds!
    p_g_for_gh, _ = create_reauth_proof(
        user_id=u_ggh.id,
        session_family=f_ggh,  # type: ignore[arg-type]
        purpose="unlink_identity",
        target="github",
        assurance_level="google_fresh_reauth",
        security_version=u_ggh.security_version,
        settings=settings,
    )
    resp_ggh_ok = await unlink_client.delete(
        "/api/v1/account/identities/github",
        headers={
            "Authorization": f"Bearer {a_ggh}",
            "Cookie": f"codeatlas_refresh_token={r_ggh}",
            "X-Reauth-Token": p_g_for_gh,
        },
    )
    assert resp_ggh_ok.status_code == 200

    # 6. Password + Google + GitHub -> unlink GitHub with password_verified succeeds
    u_all, a_all, r_all, f_all = await _seed_account(
        db_session,
        providers=[("google", f"g-all-{uuid4()}"), ("github", f"gh-all-{uuid4()}")],
        session_auth_method="password",
    )
    p_all, _ = create_reauth_proof(
        user_id=u_all.id,
        session_family=f_all,  # type: ignore[arg-type]
        purpose="unlink_identity",
        target="github",
        assurance_level="password_verified",
        security_version=u_all.security_version,
        settings=settings,
    )
    resp_all = await unlink_client.delete(
        "/api/v1/account/identities/github",
        headers={
            "Authorization": f"Bearer {a_all}",
            "Cookie": f"codeatlas_refresh_token={r_all}",
            "X-Reauth-Token": p_all,
        },
    )
    assert resp_all.status_code == 200


@pytest.mark.asyncio
async def test_unlink_session_policies_ownership_and_post_unlink_login(
    unlink_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    settings = get_settings()

    # Case B: session authenticated via the provider being removed (github) + other session + repo
    gh_sub = f"gh-case-b-{uuid4()}"
    user, access_tok, raw_refresh, old_family = await _seed_account(
        db_session,
        email="case-b@codeatlas.dev",
        providers=[("github", gh_sub)],
        session_auth_method="github",
    )
    other_family = uuid4()
    await create_refresh_token(
        db_session,
        user.id,
        hash_token(generate_secure_random_token()),
        datetime.now(UTC) + timedelta(days=7),
        token_family=other_family,
        auth_method="password",
    )
    repo = Repository(
        name="case-b-repo",
        url="https://github.com/example/case-b.git",
        user_id=user.id,
    )
    db_session.add(repo)
    await db_session.flush()

    proof, _ = create_reauth_proof(
        user_id=user.id,
        session_family=old_family,  # type: ignore[arg-type]
        purpose="unlink_identity",
        target="github",
        assurance_level="password_verified",
        security_version=user.security_version,
        settings=settings,
    )

    resp = await unlink_client.delete(
        "/api/v1/account/identities/github",
        headers={
            "Authorization": f"Bearer {access_tok}",
            "Cookie": f"codeatlas_refresh_token={raw_refresh}",
            "X-Reauth-Token": proof,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    new_access = data["access_token"]
    new_refresh = resp.cookies.get("codeatlas_refresh_token")
    assert new_refresh and new_refresh != raw_refresh

    claims = decode_access_token(new_access, settings=settings)
    assert claims["sid"] != str(old_family)
    assert claims["sv"] == 2

    # Old family AND other family must both be revoked; new session must have auth_method="password"
    old_rows = (
        (
            await db_session.execute(
                select(RefreshTokenSession).where(RefreshTokenSession.token_family == old_family)
            )
        )
        .scalars()
        .all()
    )
    assert all(r.is_revoked for r in old_rows)
    other_rows = (
        (
            await db_session.execute(
                select(RefreshTokenSession).where(RefreshTokenSession.token_family == other_family)
            )
        )
        .scalars()
        .all()
    )
    assert all(r.is_revoked for r in other_rows)

    new_sess = (
        await db_session.execute(
            select(RefreshTokenSession).where(
                RefreshTokenSession.user_id == user.id,
                RefreshTokenSession.is_revoked.is_(False),
            )
        )
    ).scalar_one()
    assert new_sess.auth_method == "password"

    await db_session.refresh(user)
    await db_session.refresh(repo)
    assert user.email == "case-b@codeatlas.dev"
    assert verify_password("SecurePass123!", user.hashed_password)
    assert repo.user_id == user.id

    # Case C: legacy session (auth_method=None) -> replaced with verified remaining method
    u_leg, a_leg, r_leg, f_leg = await _seed_account(
        db_session,
        providers=[("google", f"g-leg-{uuid4()}")],
        session_auth_method=None,
    )
    p_leg, _ = create_reauth_proof(
        user_id=u_leg.id,
        session_family=f_leg,  # type: ignore[arg-type]
        purpose="unlink_identity",
        target="google",
        assurance_level="password_verified",
        security_version=u_leg.security_version,
        settings=settings,
    )
    resp_leg = await unlink_client.delete(
        "/api/v1/account/identities/google",
        headers={
            "Authorization": f"Bearer {a_leg}",
            "Cookie": f"codeatlas_refresh_token={r_leg}",
            "X-Reauth-Token": p_leg,
        },
    )
    assert resp_leg.status_code == 200
    assert decode_access_token(resp_leg.json()["access_token"], settings=settings)["sid"] != str(
        f_leg
    )

    # Disconnected GitHub login with same email cannot authenticate former account (409 collision)
    with (
        patch("app.api.routes.auth.get_settings") as mock_auth_route_s,
        patch("app.services.auth.get_settings") as mock_auth_svc_s,
    ):
        mock_s = settings.model_copy(
            update={"github_client_id": "gh-id", "github_client_secret": "gh-sec"}
        )
        mock_auth_route_s.return_value = mock_s
        mock_auth_svc_s.return_value = mock_s

        login_start = await unlink_client.get("/api/v1/auth/github/start", follow_redirects=False)
        l_state = parse_qs(urlparse(login_start.headers["location"]).query)["state"][0]
        l_cookie = login_start.cookies.get("codeatlas_oauth_state")
        assert l_cookie

        tok_resp = MagicMock()
        tok_resp.status_code = 200
        tok_resp.json.return_value = {"access_token": "gh-tok"}
        usr_resp = MagicMock()
        usr_resp.status_code = 200
        usr_resp.json.return_value = {"id": 99887766, "login": "caseb"}
        em_resp = MagicMock()
        em_resp.status_code = 200
        em_resp.json.return_value = [
            {"email": "case-b@codeatlas.dev", "primary": True, "verified": True}
        ]
        mock_http = AsyncMock()
        mock_http.__aenter__.return_value = mock_http
        mock_http.post.return_value = tok_resp
        mock_http.get.side_effect = [usr_resp, em_resp]

        with patch("app.services.auth.httpx.AsyncClient", return_value=mock_http):
            login_cb = await unlink_client.get(
                f"/api/v1/auth/github/callback?code=c&state={l_state}",
                headers={"Cookie": f"codeatlas_oauth_state={l_cookie}"},
                follow_redirects=False,
            )
        assert login_cb.status_code in (302, 307)
        assert "account_collision" in login_cb.headers["location"]

    # Explicit relinking remains supported with a fresh proof
    relink_proof, _ = create_reauth_proof(
        user_id=user.id,
        session_family=decode_access_token(new_access, settings=settings)["sid"],  # type: ignore[arg-type]
        purpose="link_identity",
        target="github",
        assurance_level="password_verified",
        security_version=user.security_version,
        settings=settings,
    )
    with patch("app.services.account.get_settings") as mock_acct_s:
        mock_acct_s.return_value = settings.model_copy(
            update={"github_client_id": "gh-id", "github_client_secret": "gh-sec"}
        )
        relink_start = await unlink_client.post(
            "/api/v1/account/identities/github/link",
            headers={
                "Authorization": f"Bearer {new_access}",
                "Cookie": f"codeatlas_refresh_token={new_refresh}",
                "X-Reauth-Token": relink_proof,
            },
        )
    assert relink_start.status_code == 200

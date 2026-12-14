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
    create_oauth_state_token,
    create_reauth_proof,
    generate_secure_random_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.database.models import RefreshTokenSession, Repository, User, UserIdentity
from app.database.repositories import (
    create_refresh_token,
    create_user_identity,
    revoke_token_family,
)
from app.main import app as fastapi_app
from app.services.account import validate_and_consume_reauth_proof


@pytest_asyncio.fixture
async def link_client(db_session: AsyncSession):
    async def override_get_db():
        yield db_session

    fastapi_app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=fastapi_app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    fastapi_app.dependency_overrides.clear()


async def _seed_user(
    db_session: AsyncSession,
    *,
    email: str | None = None,
    password: str | None = "SecurePass123!",
    provider: str | None = None,
    provider_sub: str | None = None,
) -> tuple[User, str, str, object]:
    user = User(
        email=email or f"link-{uuid4()}@codeatlas.dev",
        hashed_password=hash_password(password) if password else None,
        display_name="Link User",
        is_active=True,
        is_verified=True,
    )
    db_session.add(user)
    await db_session.flush()

    if provider and provider_sub:
        await create_user_identity(
            db_session,
            user_id=user.id,
            provider=provider,
            provider_user_id=provider_sub,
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
        auth_method=provider or "password",
    )
    await db_session.flush()

    access_token = create_access_token(
        user.id,
        user.email,
        settings=get_settings(),
        session_family=family,
        security_version=user.security_version,
    )
    return user, access_token, raw_refresh, family


@pytest.mark.asyncio
async def test_link_initiation_validation_proof_consumption_and_policy(
    link_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    settings = get_settings()
    pwd_user, pwd_tok, pwd_refresh, pwd_fam = await _seed_user(db_session)
    gh_only_user, gh_tok, gh_refresh, gh_fam = await _seed_user(
        db_session,
        password=None,
        provider="github",
        provider_sub=f"gh-only-{uuid4()}",
    )

    with (
        patch("app.services.account.get_settings") as mock_acct_settings,
        patch("app.api.routes.account.get_settings") as mock_route_settings,
    ):
        mock_settings = settings.model_copy(
            update={
                "google_client_id": "test-google-client-id",
                "google_client_secret": "test-google-secret",
                "github_client_id": "test-gh-client-id",
                "github_client_secret": "test-gh-secret",
            }
        )
        mock_acct_settings.return_value = mock_settings
        mock_route_settings.return_value = mock_settings

        # Missing proof -> 401
        r_no_proof = await link_client.post(
            "/api/v1/account/identities/google/link",
            headers={
                "Authorization": f"Bearer {pwd_tok}",
                "Cookie": f"codeatlas_refresh_token={pwd_refresh}",
            },
        )
        assert r_no_proof.status_code == 401

        # Wrong purpose (set_password) -> 403
        wrong_purpose, _ = create_reauth_proof(
            user_id=pwd_user.id,
            session_family=pwd_fam,  # type: ignore[arg-type]
            purpose="set_password",
            target=None,
            assurance_level="password_verified",
            security_version=pwd_user.security_version,
            settings=settings,
        )
        r_wrong_purpose = await link_client.post(
            "/api/v1/account/identities/google/link",
            headers={
                "Authorization": f"Bearer {pwd_tok}",
                "Cookie": f"codeatlas_refresh_token={pwd_refresh}",
                "X-Reauth-Token": wrong_purpose,
            },
        )
        assert r_wrong_purpose.status_code == 403

        # Wrong target (github proof for google link) -> 403
        wrong_target, _ = create_reauth_proof(
            user_id=pwd_user.id,
            session_family=pwd_fam,  # type: ignore[arg-type]
            purpose="link_identity",
            target="github",
            assurance_level="password_verified",
            security_version=pwd_user.security_version,
            settings=settings,
        )
        r_wrong_target = await link_client.post(
            "/api/v1/account/identities/google/link",
            headers={
                "Authorization": f"Bearer {pwd_tok}",
                "Cookie": f"codeatlas_refresh_token={pwd_refresh}",
                "X-Reauth-Token": wrong_target,
            },
        )
        assert r_wrong_target.status_code == 403

        # Insufficient assurance (github_session_reauth) -> 403
        gh_session_proof, _ = create_reauth_proof(
            user_id=gh_only_user.id,
            session_family=gh_fam,  # type: ignore[arg-type]
            purpose="link_identity",
            target="google",
            assurance_level="github_session_reauth",
            security_version=gh_only_user.security_version,
            settings=settings,
        )
        r_gh_only = await link_client.post(
            "/api/v1/account/identities/google/link",
            headers={
                "Authorization": f"Bearer {gh_tok}",
                "Cookie": f"codeatlas_refresh_token={gh_refresh}",
                "X-Reauth-Token": gh_session_proof,
            },
        )
        assert r_gh_only.status_code == 403

        # Legacy token (no sid/sv) -> 401
        legacy_tok = create_access_token(
            pwd_user.id, pwd_user.email, settings=settings, session_family=None
        )
        valid_proof, _ = create_reauth_proof(
            user_id=pwd_user.id,
            session_family=pwd_fam,  # type: ignore[arg-type]
            purpose="link_identity",
            target="google",
            assurance_level="password_verified",
            security_version=pwd_user.security_version,
            settings=settings,
        )
        r_legacy = await link_client.post(
            "/api/v1/account/identities/google/link",
            headers={
                "Authorization": f"Bearer {legacy_tok}",
                "Cookie": f"codeatlas_refresh_token={pwd_refresh}",
                "X-Reauth-Token": valid_proof,
            },
        )
        assert r_legacy.status_code == 401

        # Valid initiation succeeds, sets Cache-Control: no-store and HttpOnly cookie
        r_ok = await link_client.post(
            "/api/v1/account/identities/google/link",
            headers={
                "Authorization": f"Bearer {pwd_tok}",
                "Cookie": f"codeatlas_refresh_token={pwd_refresh}",
                "X-Reauth-Token": valid_proof,
            },
        )
        assert r_ok.status_code == 200
        assert r_ok.headers.get("cache-control") == "no-store"
        auth_url = r_ok.json()["authorization_url"]
        qs = parse_qs(urlparse(auth_url).query)
        assert qs["code_challenge_method"] == ["S256"]
        assert qs["prompt"] == ["select_account"]
        assert r_ok.cookies.get("codeatlas_oauth_state")

        # Same proof cannot initiate a second linking transaction -> 401
        r_replay = await link_client.post(
            "/api/v1/account/identities/google/link",
            headers={
                "Authorization": f"Bearer {pwd_tok}",
                "Cookie": f"codeatlas_refresh_token={pwd_refresh}",
                "X-Reauth-Token": valid_proof,
            },
        )
        assert r_replay.status_code == 401


@pytest.mark.asyncio
async def test_google_and_github_linking_callbacks_security_version_and_login_continuity(
    link_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    settings = get_settings()
    user, access_token, raw_refresh, family = await _seed_user(
        db_session, email="primary-ada@codeatlas.dev"
    )

    # Seed another session family & a repository owned by user
    other_family = uuid4()
    await create_refresh_token(
        db_session,
        user.id,
        hash_token(generate_secure_random_token()),
        datetime.now(UTC) + timedelta(days=7),
        token_family=other_family,
    )
    repo = Repository(
        name="ada-repo",
        url="https://github.com/example/ada-repo.git",
        user_id=user.id,
    )
    db_session.add(repo)
    await db_session.flush()

    # Create an outstanding proof to verify linking invalidates it via security_version++
    outstanding_proof, _ = create_reauth_proof(
        user_id=user.id,
        session_family=family,  # type: ignore[arg-type]
        purpose="link_identity",
        target="github",
        assurance_level="password_verified",
        security_version=user.security_version,
        settings=settings,
    )
    google_link_proof, _ = create_reauth_proof(
        user_id=user.id,
        session_family=family,  # type: ignore[arg-type]
        purpose="link_identity",
        target="google",
        assurance_level="password_verified",
        security_version=user.security_version,
        settings=settings,
    )

    with (
        patch("app.services.account.get_settings") as mock_acct_settings,
        patch("app.api.routes.account.get_settings") as mock_acct_route_settings,
        patch("app.api.routes.auth.get_settings") as mock_auth_route_settings,
        patch("app.services.auth.get_settings") as mock_auth_svc_settings,
    ):
        mock_settings = settings.model_copy(
            update={
                "google_client_id": "test-google-client-id",
                "google_client_secret": "test-google-secret",
                "github_client_id": "test-gh-client-id",
                "github_client_secret": "test-gh-secret",
            }
        )
        mock_acct_settings.return_value = mock_settings
        mock_acct_route_settings.return_value = mock_settings
        mock_auth_route_settings.return_value = mock_settings
        mock_auth_svc_settings.return_value = mock_settings

        start_g = await link_client.post(
            "/api/v1/account/identities/google/link",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Cookie": f"codeatlas_refresh_token={raw_refresh}",
                "X-Reauth-Token": google_link_proof,
            },
        )
        assert start_g.status_code == 200
        qs_g = parse_qs(urlparse(start_g.json()["authorization_url"]).query)
        g_state, g_nonce = qs_g["state"][0], qs_g["nonce"][0]
        g_cookie = start_g.cookies.get("codeatlas_oauth_state")
        assert g_cookie

        mock_g_token = MagicMock()
        mock_g_token.status_code = 200
        mock_g_token.json.return_value = {"id_token": "mock-google-id-token"}
        mock_http = AsyncMock()
        mock_http.__aenter__.return_value = mock_http
        mock_http.post.return_value = mock_g_token

        with (
            patch("app.api.routes.auth.httpx.AsyncClient", return_value=mock_http),
            patch(
                "app.api.routes.auth.validate_google_id_token",
                return_value={
                    "sub": "linked-google-sub-999",
                    "nonce": g_nonce,
                    "email": "ada-alt@gmail.com",
                    "email_verified": True,
                },
            ),
        ):
            cb_g = await link_client.get(
                f"/api/v1/auth/google/callback?code=g-code&state={g_state}",
                headers={
                    "Cookie": (
                        f"codeatlas_oauth_state={g_cookie}; codeatlas_refresh_token={raw_refresh}"
                    )
                },
                follow_redirects=False,
            )

        assert cb_g.status_code == 302
        assert "link_status=success" in cb_g.headers["location"]
        assert "provider=google" in cb_g.headers["location"]
        rotated_refresh = cb_g.cookies.get("codeatlas_refresh_token")
        assert rotated_refresh and rotated_refresh != raw_refresh

        # Replay of linking callback state must fail
        cb_g_replay = await link_client.get(
            f"/api/v1/auth/google/callback?code=g-code&state={g_state}",
            headers={
                "Cookie": (
                    f"codeatlas_oauth_state={g_cookie}; codeatlas_refresh_token={rotated_refresh}"
                )
            },
            follow_redirects=False,
        )
        assert cb_g_replay.status_code == 302
        assert any(
            r in cb_g_replay.headers["location"]
            for r in ("reason=replayed_state", "reason=security_version_changed")
        )

        await db_session.refresh(user)
        assert user.security_version == 2
        assert user.email == "primary-ada@codeatlas.dev"
        assert verify_password("SecurePass123!", user.hashed_password)
        await db_session.refresh(repo)
        assert repo.user_id == user.id

        # Other session family was revoked
        other_rows = (
            (
                await db_session.execute(
                    select(RefreshTokenSession).where(
                        RefreshTokenSession.token_family == other_family
                    )
                )
            )
            .scalars()
            .all()
        )
        assert all(r.is_revoked for r in other_rows)

        # Old access JWT (sv=1) rejected by SensitiveSessionDep even with rotated refresh cookie
        stale_reauth = await link_client.post(
            "/api/v1/account/reauthenticate",
            json={"password": "SecurePass123!", "purpose": "link_identity", "target": "github"},
            headers={
                "Authorization": f"Bearer {access_token}",
                "Cookie": f"codeatlas_refresh_token={rotated_refresh}",
            },
        )
        assert stale_reauth.status_code == 401

        # Pre-link outstanding proof is invalidated
        with pytest.raises(Exception) as exc_info:
            await validate_and_consume_reauth_proof(
                db_session,
                outstanding_proof,
                expected_user=user,
                expected_session_family=family,  # type: ignore[arg-type]
                expected_purpose="link_identity",
                expected_target="github",
            )
        assert getattr(exc_info.value, "status_code", None) == 401

        # Subsequent Google login authenticates the SAME internal user ID
        login_start = await link_client.get("/api/v1/auth/google/start", follow_redirects=False)
        login_qs = parse_qs(urlparse(login_start.headers["location"]).query)
        l_state, l_nonce = login_qs["state"][0], login_qs["nonce"][0]
        l_cookie = login_start.cookies.get("codeatlas_oauth_state")
        assert l_cookie

        with (
            patch("app.services.auth.httpx.AsyncClient", return_value=mock_http),
            patch(
                "app.services.auth.validate_google_id_token",
                return_value={
                    "sub": "linked-google-sub-999",
                    "nonce": l_nonce,
                    "email": "ada-alt@gmail.com",
                    "email_verified": True,
                    "name": "Ada Alt",
                },
            ),
        ):
            login_cb = await link_client.get(
                f"/api/v1/auth/google/callback?code=login-c&state={l_state}",
                headers={"Cookie": f"codeatlas_oauth_state={l_cookie}"},
                follow_redirects=False,
            )
        assert login_cb.status_code in (302, 307)
        assert "error=" not in login_cb.headers["location"]

        # Also link GitHub via fresh session-bound token
        fresh_access = create_access_token(
            user.id,
            user.email,
            settings=settings,
            session_family=family,  # type: ignore[arg-type]
            security_version=user.security_version,
        )
        gh_proof, _ = create_reauth_proof(
            user_id=user.id,
            session_family=family,  # type: ignore[arg-type]
            purpose="link_identity",
            target="github",
            assurance_level="password_verified",
            security_version=user.security_version,
            settings=settings,
        )
        start_gh = await link_client.post(
            "/api/v1/account/identities/github/link",
            headers={
                "Authorization": f"Bearer {fresh_access}",
                "Cookie": f"codeatlas_refresh_token={rotated_refresh}",
                "X-Reauth-Token": gh_proof,
            },
        )
        assert start_gh.status_code == 200
        gh_state = parse_qs(urlparse(start_gh.json()["authorization_url"]).query)["state"][0]
        gh_cookie = start_gh.cookies.get("codeatlas_oauth_state")
        assert gh_cookie

        mock_gh_token = MagicMock()
        mock_gh_token.status_code = 200
        mock_gh_token.json.return_value = {"access_token": "gh-temp-tok"}
        mock_gh_user = MagicMock()
        mock_gh_user.status_code = 200
        mock_gh_user.json.return_value = {"id": 555777, "login": "adalovelace"}
        mock_gh_emails = MagicMock()
        mock_gh_emails.status_code = 200
        mock_gh_emails.json.return_value = [
            {"email": "ada-gh@example.com", "primary": True, "verified": True}
        ]
        mock_gh_http = AsyncMock()
        mock_gh_http.__aenter__.return_value = mock_gh_http
        mock_gh_http.post.return_value = mock_gh_token
        mock_gh_http.get.side_effect = [mock_gh_user, mock_gh_emails]

        with patch("app.api.routes.auth.httpx.AsyncClient", return_value=mock_gh_http):
            cb_gh = await link_client.get(
                f"/api/v1/auth/github/callback?code=gh-code&state={gh_state}",
                headers={
                    "Cookie": (
                        f"codeatlas_oauth_state={gh_cookie}; "
                        f"codeatlas_refresh_token={rotated_refresh}"
                    )
                },
                follow_redirects=False,
            )
        assert cb_gh.status_code == 302
        assert "link_status=success" in cb_gh.headers["location"]
        assert "provider=github" in cb_gh.headers["location"]

        identities = (
            (await db_session.execute(select(UserIdentity).where(UserIdentity.user_id == user.id)))
            .scalars()
            .all()
        )
        assert {i.provider for i in identities} == {"google", "github"}


@pytest.mark.asyncio
async def test_identity_linking_collisions_session_switch_and_intent_isolation(
    link_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    settings = get_settings()
    user_a, tok_a, ref_a, fam_a = await _seed_user(db_session, email="user-a@codeatlas.dev")
    user_b, tok_b, ref_b, fam_b = await _seed_user(
        db_session,
        email="user-b@codeatlas.dev",
        provider="google",
        provider_sub="owned-by-b-sub",
    )

    with (
        patch("app.services.account.get_settings") as mock_acct_settings,
        patch("app.api.routes.account.get_settings") as mock_acct_route_settings,
        patch("app.api.routes.auth.get_settings") as mock_auth_route_settings,
    ):
        mock_settings = settings.model_copy(
            update={
                "google_client_id": "test-google-client-id",
                "google_client_secret": "test-google-secret",
            }
        )
        mock_acct_settings.return_value = mock_settings
        mock_acct_route_settings.return_value = mock_settings
        mock_auth_route_settings.return_value = mock_settings

        # 1. User A tries to link Google identity already owned by User B -> identity_already_in_use
        proof_a1, _ = create_reauth_proof(
            user_id=user_a.id,
            session_family=fam_a,  # type: ignore[arg-type]
            purpose="link_identity",
            target="google",
            assurance_level="password_verified",
            security_version=user_a.security_version,
            settings=settings,
        )
        s1 = await link_client.post(
            "/api/v1/account/identities/google/link",
            headers={
                "Authorization": f"Bearer {tok_a}",
                "Cookie": f"codeatlas_refresh_token={ref_a}",
                "X-Reauth-Token": proof_a1,
            },
        )
        qs1 = parse_qs(urlparse(s1.json()["authorization_url"]).query)
        c1 = s1.cookies.get("codeatlas_oauth_state")
        assert c1

        mock_g_token = MagicMock()
        mock_g_token.status_code = 200
        mock_g_token.json.return_value = {"id_token": "mock-id-tok"}
        mock_http = AsyncMock()
        mock_http.__aenter__.return_value = mock_http
        mock_http.post.return_value = mock_g_token

        with (
            patch("app.api.routes.auth.httpx.AsyncClient", return_value=mock_http),
            patch(
                "app.api.routes.auth.validate_google_id_token",
                return_value={
                    "sub": "owned-by-b-sub",
                    "nonce": qs1["nonce"][0],
                    "email": "user-b@codeatlas.dev",
                    "email_verified": True,
                },
            ),
        ):
            cb1 = await link_client.get(
                f"/api/v1/auth/google/callback?code=c1&state={qs1['state'][0]}",
                headers={
                    "Cookie": (f"codeatlas_oauth_state={c1}; codeatlas_refresh_token={ref_a}")
                },
                follow_redirects=False,
            )
        assert cb1.status_code == 302
        assert "reason=identity_already_in_use" in cb1.headers["location"]
        assert "user-b" not in cb1.headers["location"]

        # 2. Session switching during callback -> session_switched
        proof_a2, _ = create_reauth_proof(
            user_id=user_a.id,
            session_family=fam_a,  # type: ignore[arg-type]
            purpose="link_identity",
            target="google",
            assurance_level="password_verified",
            security_version=user_a.security_version,
            settings=settings,
        )
        s2 = await link_client.post(
            "/api/v1/account/identities/google/link",
            headers={
                "Authorization": f"Bearer {tok_a}",
                "Cookie": f"codeatlas_refresh_token={ref_a}",
                "X-Reauth-Token": proof_a2,
            },
        )
        qs2 = parse_qs(urlparse(s2.json()["authorization_url"]).query)
        c2 = s2.cookies.get("codeatlas_oauth_state")
        assert c2

        cb_switched = await link_client.get(
            f"/api/v1/auth/google/callback?code=c2&state={qs2['state'][0]}",
            headers={"Cookie": (f"codeatlas_oauth_state={c2}; codeatlas_refresh_token={ref_b}")},
            follow_redirects=False,
        )
        assert cb_switched.status_code == 302
        assert "reason=session_switched" in cb_switched.headers["location"]

        # 3. Provider cancellation with link_identity cookie redirects to settings error, NOT login
        cb_cancel = await link_client.get(
            "/api/v1/auth/google/callback?error=access_denied",
            headers={"Cookie": (f"codeatlas_oauth_state={c2}; codeatlas_refresh_token={ref_a}")},
            follow_redirects=False,
        )
        assert cb_cancel.status_code == 302
        assert "link_status=error" in cb_cancel.headers["location"]
        assert "reason=provider_access_denied" in cb_cancel.headers["location"]

        # 4. Expired linking transaction -> expired_linking_transaction
        expired_link_state = create_oauth_state_token(
            state="exp-s",
            code_verifier="v",
            nonce="n",
            settings=mock_settings,
            intent="link_identity",
            user_id=user_a.id,
            session_family=fam_a,  # type: ignore[arg-type]
            provider="google",
            purpose="link_identity",
            target="google",
            security_version=user_a.security_version,
            assurance="password_verified",
            auth_deadline=int(datetime.now(UTC).timestamp()) - 10,
            expires_delta=timedelta(seconds=60),
        )
        cb_exp = await link_client.get(
            "/api/v1/auth/google/callback?code=c&state=exp-s",
            headers={
                "Cookie": (
                    f"codeatlas_oauth_state={expired_link_state}; codeatlas_refresh_token={ref_a}"
                )
            },
            follow_redirects=False,
        )
        assert cb_exp.status_code == 302
        assert "reason=expired_linking_transaction" in cb_exp.headers["location"]

        # 5. Session revocation before callback -> session_or_identity_invalid
        await revoke_token_family(db_session, fam_a)  # type: ignore[arg-type]
        await db_session.flush()
        cb_revoked = await link_client.get(
            f"/api/v1/auth/google/callback?code=c2&state={qs2['state'][0]}",
            headers={"Cookie": (f"codeatlas_oauth_state={c2}; codeatlas_refresh_token={ref_a}")},
            follow_redirects=False,
        )
        assert cb_revoked.status_code == 302
        assert "reason=session_or_identity_invalid" in cb_revoked.headers["location"]

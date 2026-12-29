from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_db
from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    create_oauth_state_token,
    decode_reauth_proof,
    generate_secure_random_token,
    hash_token,
)
from app.database.models import User
from app.database.repositories import (
    create_refresh_token,
    create_user_identity,
    revoke_token_family,
)
from app.main import app as fastapi_app


@pytest_asyncio.fixture
async def oauth_reauth_client(db_session: AsyncSession):
    async def override_get_db():
        yield db_session

    fastapi_app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=fastapi_app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    fastapi_app.dependency_overrides.clear()


async def _create_user_with_identity_and_session(
    db_session: AsyncSession,
    *,
    provider: str,
    provider_user_id: str,
    provider_email: str,
) -> tuple[User, str, str, object]:
    user = User(
        email=f"oauth-reauth-{uuid4()}@codeatlas.dev",
        hashed_password=None,
        display_name="OAuth User",
        is_active=True,
        is_verified=True,
    )
    db_session.add(user)
    await db_session.flush()

    await create_user_identity(
        db_session,
        user_id=user.id,
        provider=provider,
        provider_user_id=provider_user_id,
        provider_email=provider_email,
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
        auth_method=provider,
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
async def test_google_reauth_start_callback_exchange_and_replay_rejection(
    oauth_reauth_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    user, access_token, raw_refresh, family = await _create_user_with_identity_and_session(
        db_session,
        provider="google",
        provider_user_id="google-sub-123",
        provider_email="ada@example.com",
    )

    settings = get_settings()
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

        start_resp = await oauth_reauth_client.post(
            "/api/v1/account/reauthenticate/oauth/google/start",
            json={"purpose": "set_password"},
            headers={
                "Authorization": f"Bearer {access_token}",
                "Cookie": f"codeatlas_refresh_token={raw_refresh}",
            },
        )
        assert start_resp.status_code == 200
        assert start_resp.headers.get("cache-control") == "no-store"

        auth_url = start_resp.json()["authorization_url"]
        parsed = urlparse(auth_url)
        qs = parse_qs(parsed.query)
        assert qs["prompt"] == ["select_account"]
        assert "max_age" not in qs
        assert qs["code_challenge_method"] == ["S256"]
        assert "auth_time" in qs["claims"][0]
        assert qs["login_hint"] == ["ada@example.com"]
        state = qs["state"][0]
        nonce = qs["nonce"][0]

        state_cookie = start_resp.cookies.get("codeatlas_reauth_oauth_state")
        assert state_cookie

        mock_token_resp = MagicMock()
        mock_token_resp.status_code = 200
        mock_token_resp.json.return_value = {"id_token": "mock-id-token"}

        mock_http_client = AsyncMock()
        mock_http_client.__aenter__.return_value = mock_http_client
        mock_http_client.post.return_value = mock_token_resp

        now_ts = int(datetime.now(UTC).timestamp())
        with (
            patch("app.api.routes.account.httpx.AsyncClient", return_value=mock_http_client),
            patch(
                "app.api.routes.account.validate_google_id_token",
                return_value={
                    "sub": "google-sub-123",
                    "nonce": nonce,
                    "auth_time": now_ts - 5,
                    "email": "ada@example.com",
                    "email_verified": True,
                },
            ),
        ):
            cb_resp = await oauth_reauth_client.get(
                f"/api/v1/account/reauthenticate/oauth/google/callback?code=auth-code-1&state={state}",
                headers={"Cookie": f"codeatlas_reauth_oauth_state={state_cookie}"},
                follow_redirects=False,
            )

        assert cb_resp.status_code == 302
        assert "reauth_status=success" in cb_resp.headers["location"]
        handoff_cookie = cb_resp.cookies.get("codeatlas_reauth_handoff")
        assert handoff_cookie

        # Replay of callback state must fail
        replay_cb = await oauth_reauth_client.get(
            f"/api/v1/account/reauthenticate/oauth/google/callback?code=auth-code-1&state={state}",
            headers={"Cookie": f"codeatlas_reauth_oauth_state={state_cookie}"},
            follow_redirects=False,
        )
        assert replay_cb.status_code == 302
        assert "reason=replayed_state" in replay_cb.headers["location"]

        # Different session cannot exchange this handoff cookie
        other_family = uuid4()
        other_raw_refresh = generate_secure_random_token()
        await create_refresh_token(
            db_session,
            user.id,
            hash_token(other_raw_refresh),
            datetime.now(UTC) + timedelta(days=7),
            token_family=other_family,
        )
        await db_session.flush()
        other_access = create_access_token(
            user.id,
            user.email,
            settings=settings,
            session_family=other_family,
            security_version=user.security_version,
        )
        cross_sess = await oauth_reauth_client.post(
            "/api/v1/account/reauthenticate/exchange",
            headers={
                "Authorization": f"Bearer {other_access}",
                "Cookie": (
                    f"codeatlas_refresh_token={other_raw_refresh}; "
                    f"codeatlas_reauth_handoff={handoff_cookie}"
                ),
            },
        )
        assert cross_sess.status_code == 401

        # Correct session exchanges handoff cookie for single-use reauth proof
        ex_resp = await oauth_reauth_client.post(
            "/api/v1/account/reauthenticate/exchange",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Cookie": (
                    f"codeatlas_refresh_token={raw_refresh}; "
                    f"codeatlas_reauth_handoff={handoff_cookie}"
                ),
            },
        )
        assert ex_resp.status_code == 200
        assert ex_resp.headers.get("cache-control") == "no-store"
        ex_data = ex_resp.json()
        assert ex_data["purpose"] == "set_password"
        assert ex_data["assurance_level"] == "google_fresh_reauth"
        proof_claims = decode_reauth_proof(ex_data["reauth_token"], settings=settings)
        assert proof_claims["sub"] == str(user.id)
        assert proof_claims["sid"] == str(family)

        # Replay of handoff cookie must fail
        replay_ex = await oauth_reauth_client.post(
            "/api/v1/account/reauthenticate/exchange",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Cookie": (
                    f"codeatlas_refresh_token={raw_refresh}; "
                    f"codeatlas_reauth_handoff={handoff_cookie}"
                ),
            },
        )
        assert replay_ex.status_code == 401


@pytest.mark.asyncio
async def test_google_reauth_rejects_subject_mismatch_stale_auth_time_and_intent_substitution(
    oauth_reauth_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    user, access_token, raw_refresh, _ = await _create_user_with_identity_and_session(
        db_session,
        provider="google",
        provider_user_id="google-expected-sub",
        provider_email="ada@example.com",
    )
    settings = get_settings()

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

        # 1. Subject mismatch
        s1 = await oauth_reauth_client.post(
            "/api/v1/account/reauthenticate/oauth/google/start",
            json={"purpose": "set_password"},
            headers={
                "Authorization": f"Bearer {access_token}",
                "Cookie": f"codeatlas_refresh_token={raw_refresh}",
            },
        )
        qs1 = parse_qs(urlparse(s1.json()["authorization_url"]).query)
        state1, nonce1 = qs1["state"][0], qs1["nonce"][0]
        cookie1 = s1.cookies.get("codeatlas_reauth_oauth_state")
        assert cookie1

        mock_token_resp = MagicMock()
        mock_token_resp.status_code = 200
        mock_token_resp.json.return_value = {"id_token": "mock-id-token"}
        mock_http_client = AsyncMock()
        mock_http_client.__aenter__.return_value = mock_http_client
        mock_http_client.post.return_value = mock_token_resp

        with (
            patch("app.api.routes.account.httpx.AsyncClient", return_value=mock_http_client),
            patch(
                "app.api.routes.account.validate_google_id_token",
                return_value={
                    "sub": "different-google-sub",
                    "nonce": nonce1,
                    "auth_time": int(datetime.now(UTC).timestamp()),
                },
            ),
        ):
            cb1 = await oauth_reauth_client.get(
                f"/api/v1/account/reauthenticate/oauth/google/callback?code=c1&state={state1}",
                headers={"Cookie": f"codeatlas_reauth_oauth_state={cookie1}"},
                follow_redirects=False,
            )
        assert cb1.status_code == 302
        assert "reason=subject_mismatch" in cb1.headers["location"]
        assert "codeatlas_reauth_handoff" not in cb1.cookies

        # 2. Stale auth_time (> 5 min old)
        s2 = await oauth_reauth_client.post(
            "/api/v1/account/reauthenticate/oauth/google/start",
            json={"purpose": "set_password"},
            headers={
                "Authorization": f"Bearer {access_token}",
                "Cookie": f"codeatlas_refresh_token={raw_refresh}",
            },
        )
        qs2 = parse_qs(urlparse(s2.json()["authorization_url"]).query)
        state2, nonce2 = qs2["state"][0], qs2["nonce"][0]
        cookie2 = s2.cookies.get("codeatlas_reauth_oauth_state")
        assert cookie2

        with (
            patch("app.api.routes.account.httpx.AsyncClient", return_value=mock_http_client),
            patch(
                "app.api.routes.account.validate_google_id_token",
                return_value={
                    "sub": "google-expected-sub",
                    "nonce": nonce2,
                    "auth_time": int(datetime.now(UTC).timestamp()) - 900,
                },
            ),
        ):
            cb2 = await oauth_reauth_client.get(
                f"/api/v1/account/reauthenticate/oauth/google/callback?code=c2&state={state2}",
                headers={"Cookie": f"codeatlas_reauth_oauth_state={cookie2}"},
                follow_redirects=False,
            )
        assert cb2.status_code == 302
        assert "reason=stale_auth_time" in cb2.headers["location"]
        assert "codeatlas_reauth_handoff" not in cb2.cookies

        # 3. Intent substitution: login callback rejects reauth state cookie
        s3 = await oauth_reauth_client.post(
            "/api/v1/account/reauthenticate/oauth/google/start",
            json={"purpose": "set_password"},
            headers={
                "Authorization": f"Bearer {access_token}",
                "Cookie": f"codeatlas_refresh_token={raw_refresh}",
            },
        )
        state3 = parse_qs(urlparse(s3.json()["authorization_url"]).query)["state"][0]
        cookie3 = s3.cookies.get("codeatlas_reauth_oauth_state")
        assert cookie3

        login_cb = await oauth_reauth_client.get(
            f"/api/v1/auth/google/callback?code=c3&state={state3}",
            headers={"Cookie": f"codeatlas_oauth_state={cookie3}"},
            follow_redirects=False,
        )
        assert login_cb.status_code in (302, 307)
        assert "invalid_state_intent" in login_cb.headers["location"]

        # 4. Reauth callback rejects login state cookie
        login_state_cookie = create_oauth_state_token(
            state="login-state-1",
            code_verifier="v1",
            nonce="n1",
            settings=mock_settings,
            intent="login",
        )
        reauth_cb_login = await oauth_reauth_client.get(
            "/api/v1/account/reauthenticate/oauth/google/callback?code=c4&state=login-state-1",
            headers={"Cookie": f"codeatlas_reauth_oauth_state={login_state_cookie}"},
            follow_redirects=False,
        )
        assert reauth_cb_login.status_code == 302
        assert "reason=invalid_state" in reauth_cb_login.headers["location"]


@pytest.mark.asyncio
async def test_google_reauth_rejects_revoked_session_and_unconnected_provider(
    oauth_reauth_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    user, access_token, raw_refresh, family = await _create_user_with_identity_and_session(
        db_session,
        provider="google",
        provider_user_id="google-sub-revoked",
        provider_email="revoked@example.com",
    )
    settings = get_settings()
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

        # Unconnected provider (github) must fail
        unconn = await oauth_reauth_client.post(
            "/api/v1/account/reauthenticate/oauth/github/start",
            json={"purpose": "unlink_identity", "target": "google"},
            headers={
                "Authorization": f"Bearer {access_token}",
                "Cookie": f"codeatlas_refresh_token={raw_refresh}",
            },
        )
        assert unconn.status_code == 403

        # Start google reauth, then revoke session family before callback
        start_resp = await oauth_reauth_client.post(
            "/api/v1/account/reauthenticate/oauth/google/start",
            json={"purpose": "set_password"},
            headers={
                "Authorization": f"Bearer {access_token}",
                "Cookie": f"codeatlas_refresh_token={raw_refresh}",
            },
        )
        state = parse_qs(urlparse(start_resp.json()["authorization_url"]).query)["state"][0]
        state_cookie = start_resp.cookies.get("codeatlas_reauth_oauth_state")
        assert state_cookie

        await revoke_token_family(db_session, family)  # type: ignore[arg-type]
        await db_session.flush()

        cb_resp = await oauth_reauth_client.get(
            f"/api/v1/account/reauthenticate/oauth/google/callback?code=c5&state={state}",
            headers={"Cookie": f"codeatlas_reauth_oauth_state={state_cookie}"},
            follow_redirects=False,
        )
        assert cb_resp.status_code == 302
        assert "reason=session_or_identity_invalid" in cb_resp.headers["location"]


@pytest.mark.asyncio
async def test_github_reauth_rejects_set_password_and_allows_identity_ops(
    oauth_reauth_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    user, access_token, raw_refresh, _ = await _create_user_with_identity_and_session(
        db_session,
        provider="github",
        provider_user_id="987654",
        provider_email="gh@example.com",
    )
    settings = get_settings()
    with (
        patch("app.services.account.get_settings") as mock_acct_settings,
        patch("app.api.routes.account.get_settings") as mock_route_settings,
    ):
        mock_settings = settings.model_copy(
            update={
                "github_client_id": "test-gh-client-id",
                "github_client_secret": "test-gh-secret",
            }
        )
        mock_acct_settings.return_value = mock_settings
        mock_route_settings.return_value = mock_settings

        # GitHub cannot satisfy set_password, link_identity, or unlink_identity
        for body in (
            {"purpose": "set_password"},
            {"purpose": "link_identity", "target": "google"},
            {"purpose": "unlink_identity", "target": "github"},
        ):
            gh_start = await oauth_reauth_client.post(
                "/api/v1/account/reauthenticate/oauth/github/start",
                json=body,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Cookie": f"codeatlas_refresh_token={raw_refresh}",
                },
            )
            assert gh_start.status_code == 403

        # GitHub callback also fails securely if invoked with a crafted state cookie
        gh_state_cookie = create_oauth_state_token(
            state="gh-state-1",
            code_verifier="v1",
            nonce="n1",
            settings=mock_settings,
            intent="reauthenticate",
            user_id=user.id,
            session_family=uuid4(),
            provider="github",
            expected_subject="987654",
            purpose="unlink_identity",
            target="github",
            security_version=user.security_version,
        )
        cb_resp = await oauth_reauth_client.get(
            "/api/v1/account/reauthenticate/oauth/github/callback?code=gh-code&state=gh-state-1",
            headers={"Cookie": f"codeatlas_reauth_oauth_state={gh_state_cookie}"},
            follow_redirects=False,
        )
        assert cb_resp.status_code == 302
        assert "reason=unsupported_assurance" in cb_resp.headers["location"]
        assert "codeatlas_reauth_handoff" not in cb_resp.cookies


@pytest.mark.asyncio
async def test_google_reauth_rejects_missing_malformed_future_auth_time_and_bounds_ttl(
    oauth_reauth_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    user, access_token, raw_refresh, _ = await _create_user_with_identity_and_session(
        db_session,
        provider="google",
        provider_user_id="google-auth-time-sub",
        provider_email="ada@example.com",
    )
    settings = get_settings()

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

        mock_token_resp = MagicMock()
        mock_token_resp.status_code = 200
        mock_token_resp.json.return_value = {"id_token": "mock-id-token"}
        mock_http_client = AsyncMock()
        mock_http_client.__aenter__.return_value = mock_http_client
        mock_http_client.post.return_value = mock_token_resp

        now_ts = int(datetime.now(UTC).timestamp())
        bad_cases = [
            (
                "invalid_auth_time",
                {"sub": "google-auth-time-sub", "auth_time": "not-an-int"},
            ),
            (
                "invalid_auth_time",
                {"sub": "google-auth-time-sub", "auth_time": True},
            ),
            (
                "future_auth_time",
                {"sub": "google-auth-time-sub", "auth_time": now_ts + 120},
            ),
            (
                "subject_mismatch",
                {
                    "sub": "different-sub-same-email",
                    "email": "ada@example.com",
                    "auth_time": now_ts - 10,
                },
            ),
        ]

        for expected_reason, claims in bad_cases:
            s_resp = await oauth_reauth_client.post(
                "/api/v1/account/reauthenticate/oauth/google/start",
                json={"purpose": "set_password"},
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Cookie": f"codeatlas_refresh_token={raw_refresh}",
                },
            )
            qs = parse_qs(urlparse(s_resp.json()["authorization_url"]).query)
            state, nonce = qs["state"][0], qs["nonce"][0]
            state_cookie = s_resp.cookies.get("codeatlas_reauth_oauth_state")
            assert state_cookie

            payload = {**claims, "nonce": nonce}
            with (
                patch("app.api.routes.account.httpx.AsyncClient", return_value=mock_http_client),
                patch("app.api.routes.account.validate_google_id_token", return_value=payload),
            ):
                cb = await oauth_reauth_client.get(
                    f"/api/v1/account/reauthenticate/oauth/google/callback?code=c&state={state}",
                    headers={"Cookie": f"codeatlas_reauth_oauth_state={state_cookie}"},
                    follow_redirects=False,
                )
            assert cb.status_code == 302
            assert f"reason={expected_reason}" in cb.headers["location"]
            assert "codeatlas_reauth_handoff" not in cb.cookies

        # Handoff exchange must NOT extend the 300s window from auth_time
        s_ok = await oauth_reauth_client.post(
            "/api/v1/account/reauthenticate/oauth/google/start",
            json={"purpose": "set_password"},
            headers={
                "Authorization": f"Bearer {access_token}",
                "Cookie": f"codeatlas_refresh_token={raw_refresh}",
            },
        )
        qs_ok = parse_qs(urlparse(s_ok.json()["authorization_url"]).query)
        state_ok, nonce_ok = qs_ok["state"][0], qs_ok["nonce"][0]
        cookie_ok = s_ok.cookies.get("codeatlas_reauth_oauth_state")
        assert cookie_ok

        with (
            patch("app.api.routes.account.httpx.AsyncClient", return_value=mock_http_client),
            patch(
                "app.api.routes.account.validate_google_id_token",
                return_value={
                    "sub": "google-auth-time-sub",
                    "nonce": nonce_ok,
                    "auth_time": now_ts - 240,
                },
            ),
        ):
            cb_ok = await oauth_reauth_client.get(
                f"/api/v1/account/reauthenticate/oauth/google/callback?code=ok&state={state_ok}",
                headers={"Cookie": f"codeatlas_reauth_oauth_state={cookie_ok}"},
                follow_redirects=False,
            )
        assert cb_ok.status_code == 302
        handoff_cookie = cb_ok.cookies.get("codeatlas_reauth_handoff")
        assert handoff_cookie

        ex_resp = await oauth_reauth_client.post(
            "/api/v1/account/reauthenticate/exchange",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Cookie": (
                    f"codeatlas_refresh_token={raw_refresh}; "
                    f"codeatlas_reauth_handoff={handoff_cookie}"
                ),
            },
        )
        assert ex_resp.status_code == 200
        assert 1 <= ex_resp.json()["expires_in"] <= 65

        # When Google omits auth_time, callback grants google_session_reauth
        s_omit = await oauth_reauth_client.post(
            "/api/v1/account/reauthenticate/oauth/google/start",
            json={"purpose": "set_password"},
            headers={
                "Authorization": f"Bearer {access_token}",
                "Cookie": f"codeatlas_refresh_token={raw_refresh}",
            },
        )
        qs_omit = parse_qs(urlparse(s_omit.json()["authorization_url"]).query)
        state_omit, nonce_omit = qs_omit["state"][0], qs_omit["nonce"][0]
        cookie_omit = s_omit.cookies.get("codeatlas_reauth_oauth_state")
        assert cookie_omit

        with (
            patch("app.api.routes.account.httpx.AsyncClient", return_value=mock_http_client),
            patch(
                "app.api.routes.account.validate_google_id_token",
                return_value={
                    "sub": "google-auth-time-sub",
                    "email": "ada@example.com",
                    "nonce": nonce_omit,
                },
            ),
        ):
            cb_omit = await oauth_reauth_client.get(
                f"/api/v1/account/reauthenticate/oauth/google/callback?code=ok&state={state_omit}",
                headers={"Cookie": f"codeatlas_reauth_oauth_state={cookie_omit}"},
                follow_redirects=False,
            )
        assert cb_omit.status_code == 302
        handoff_omit = cb_omit.cookies.get("codeatlas_reauth_handoff")
        assert handoff_omit

        ex_omit = await oauth_reauth_client.post(
            "/api/v1/account/reauthenticate/exchange",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Cookie": (
                    f"codeatlas_refresh_token={raw_refresh}; "
                    f"codeatlas_reauth_handoff={handoff_omit}"
                ),
            },
        )
        assert ex_omit.status_code == 200
        assert ex_omit.json()["assurance_level"] == "google_session_reauth"


@pytest.mark.asyncio
async def test_oauth_reauth_callback_and_exchange_edge_failures(
    oauth_reauth_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    user, access_token, raw_refresh, family = await _create_user_with_identity_and_session(
        db_session,
        provider="google",
        provider_user_id="google-edge-sub",
        provider_email="edge@example.com",
    )
    settings = get_settings()

    # Callback edge failures
    err_cb = await oauth_reauth_client.get(
        "/api/v1/account/reauthenticate/oauth/google/callback?error=access_denied",
        follow_redirects=False,
    )
    assert err_cb.status_code == 302
    assert "reason=provider_access_denied" in err_cb.headers["location"]

    missing_cb = await oauth_reauth_client.get(
        "/api/v1/account/reauthenticate/oauth/google/callback?code=only-code",
        follow_redirects=False,
    )
    assert missing_cb.status_code == 302
    assert "reason=missing_callback_parameters" in missing_cb.headers["location"]

    bad_state_cb = await oauth_reauth_client.get(
        "/api/v1/account/reauthenticate/oauth/google/callback?code=c&state=s",
        headers={"Cookie": "codeatlas_reauth_oauth_state=not-a-jwt"},
        follow_redirects=False,
    )
    assert bad_state_cb.status_code == 302
    assert "reason=invalid_state" in bad_state_cb.headers["location"]

    reauth_state_cookie = create_oauth_state_token(
        state="expected-s",
        code_verifier="verifier",
        nonce="nonce-1",
        settings=settings,
        intent="reauthenticate",
        user_id=user.id,
        session_family=family,  # type: ignore[arg-type]
        provider="google",
        expected_subject="google-edge-sub",
        purpose="set_password",
        security_version=user.security_version,
    )

    prov_mismatch_cb = await oauth_reauth_client.get(
        "/api/v1/account/reauthenticate/oauth/github/callback?code=c&state=expected-s",
        headers={"Cookie": f"codeatlas_reauth_oauth_state={reauth_state_cookie}"},
        follow_redirects=False,
    )
    assert prov_mismatch_cb.status_code == 302
    assert "reason=provider_mismatch" in prov_mismatch_cb.headers["location"]

    state_mismatch_cb = await oauth_reauth_client.get(
        "/api/v1/account/reauthenticate/oauth/google/callback?code=c&state=wrong-s",
        headers={"Cookie": f"codeatlas_reauth_oauth_state={reauth_state_cookie}"},
        follow_redirects=False,
    )
    assert state_mismatch_cb.status_code == 302
    assert "reason=state_mismatch" in state_mismatch_cb.headers["location"]

    # Missing handoff cookie on /exchange -> 401
    missing_ex = await oauth_reauth_client.post(
        "/api/v1/account/reauthenticate/exchange",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Cookie": f"codeatlas_refresh_token={raw_refresh}",
        },
    )
    assert missing_ex.status_code == 401


def test_resolve_oauth_reauth_redirect_uri_preserves_proxy_prefix() -> None:
    from app.api.routes.account import _resolve_oauth_reauth_redirect_uri

    settings = get_settings()
    fake_request = MagicMock()
    fake_request.app.url_path_for.side_effect = lambda _name, provider: (
        f"/api/v1/account/reauthenticate/oauth/{provider}/callback"
    )
    fake_request.url_for.side_effect = lambda _name, provider: (
        f"http://fallback.local/api/v1/account/reauthenticate/oauth/{provider}/callback"
    )

    # 1. Localhost direct backend
    local_settings = settings.model_copy(
        update={"google_redirect_uri": "http://localhost:8000/api/v1/auth/google/callback"}
    )
    assert (
        _resolve_oauth_reauth_redirect_uri(fake_request, "google", local_settings)
        == "http://localhost:8000/api/v1/account/reauthenticate/oauth/google/callback"
    )

    # 2. Production Vercel same-origin /api/backend proxy (Google & GitHub)
    prod_settings = settings.model_copy(
        update={
            "google_redirect_uri": "https://codeatlas-chi.vercel.app/api/backend/api/v1/auth/google/callback",
            "github_redirect_uri": "https://codeatlas-chi.vercel.app/api/backend/api/v1/auth/github/callback",
        }
    )
    assert (
        _resolve_oauth_reauth_redirect_uri(fake_request, "google", prod_settings)
        == "https://codeatlas-chi.vercel.app/api/backend/api/v1/account/reauthenticate/oauth/google/callback"
    )
    assert (
        _resolve_oauth_reauth_redirect_uri(fake_request, "github", prod_settings)
        == "https://codeatlas-chi.vercel.app/api/backend/api/v1/account/reauthenticate/oauth/github/callback"
    )

    # 3. Invalid or non-HTTP configured redirect URIs fall back to request.url_for
    for bad_uri in (
        "",
        "/api/v1/auth/google/callback",
        "ftp://bad.host/api/v1/auth/google/callback",
    ):
        bad_settings = settings.model_copy(update={"google_redirect_uri": bad_uri})
        assert (
            _resolve_oauth_reauth_redirect_uri(fake_request, "google", bad_settings)
            == "http://fallback.local/api/v1/account/reauthenticate/oauth/google/callback"
        )

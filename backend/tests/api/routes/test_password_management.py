import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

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
from app.database.models import ConsumedSecurityToken, RefreshTokenSession, User
from app.database.repositories import create_refresh_token, create_user_identity
from app.main import app as fastapi_app
from tests.conftest import get_test_database_url


@pytest_asyncio.fixture
async def pwd_client(db_session: AsyncSession):
    async def override_get_db():
        yield db_session

    fastapi_app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=fastapi_app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    fastapi_app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_set_initial_password_success_replay_and_policy(
    pwd_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    settings = get_settings()
    user = User(
        email=f"set-pwd-{uuid4()}@codeatlas.dev",
        hashed_password=None,
        display_name="Google User",
        is_active=True,
        is_verified=True,
    )
    db_session.add(user)
    await db_session.flush()

    await create_user_identity(
        db_session,
        user_id=user.id,
        provider="google",
        provider_user_id=f"g-sub-{uuid4()}",
        provider_email=user.email,
        is_email_verified=True,
    )

    fam_current = uuid4()
    raw_current = generate_secure_random_token()
    await create_refresh_token(
        db_session,
        user.id,
        hash_token(raw_current),
        datetime.now(UTC) + timedelta(days=7),
        token_family=fam_current,
        auth_method="google",
    )
    fam_other = uuid4()
    raw_other = generate_secure_random_token()
    await create_refresh_token(
        db_session,
        user.id,
        hash_token(raw_other),
        datetime.now(UTC) + timedelta(days=7),
        token_family=fam_other,
        auth_method="google",
    )
    await db_session.flush()

    access_token = create_access_token(
        user.id,
        user.email,
        settings=settings,
        session_family=fam_current,
        security_version=user.security_version,
    )

    # GitHub session assurance must be rejected for set_password
    gh_proof, _ = create_reauth_proof(
        user_id=user.id,
        session_family=fam_current,
        purpose="set_password",
        target=None,
        assurance_level="github_session_reauth",
        security_version=user.security_version,
        settings=settings,
    )
    gh_resp = await pwd_client.post(
        "/api/v1/account/password/set",
        json={"new_password": "NewStrongPassword123!"},
        headers={
            "Authorization": f"Bearer {access_token}",
            "Cookie": f"codeatlas_refresh_token={raw_current}",
            "X-Reauth-Token": gh_proof,
        },
    )
    assert gh_resp.status_code == 403

    # Valid google_fresh_reauth proof succeeds
    google_proof, _ = create_reauth_proof(
        user_id=user.id,
        session_family=fam_current,
        purpose="set_password",
        target=None,
        assurance_level="google_fresh_reauth",
        security_version=user.security_version,
        settings=settings,
    )
    resp = await pwd_client.post(
        "/api/v1/account/password/set",
        json={"new_password": "NewStrongPassword123!"},
        headers={
            "Authorization": f"Bearer {access_token}",
            "Cookie": f"codeatlas_refresh_token={raw_current}",
            "X-Reauth-Token": google_proof,
        },
    )
    assert resp.status_code == 200
    assert resp.headers.get("cache-control") == "no-store"
    data = resp.json()
    assert data["user"]["has_password"] is True
    assert decode_access_token(data["access_token"], settings=settings)["sid"] == str(fam_current)

    rotated_cookie = resp.cookies.get("codeatlas_refresh_token")
    assert rotated_cookie and rotated_cookie != raw_current

    await db_session.refresh(user)
    assert user.security_version == 2
    assert verify_password("NewStrongPassword123!", user.hashed_password)

    # Other session was revoked
    other_rows = (
        (
            await db_session.execute(
                select(RefreshTokenSession).where(RefreshTokenSession.token_family == fam_other)
            )
        )
        .scalars()
        .all()
    )
    assert all(r.is_revoked for r in other_rows)

    # Current session preserved auth_method="google" on rotation
    curr_rows = (
        (
            await db_session.execute(
                select(RefreshTokenSession).where(
                    RefreshTokenSession.token_family == fam_current,
                    RefreshTokenSession.is_revoked.is_(False),
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(curr_rows) == 1
    assert curr_rows[0].auth_method == "google"

    # Second set attempt with new proof fails with 409 Conflict
    second_proof, _ = create_reauth_proof(
        user_id=user.id,
        session_family=fam_current,
        purpose="set_password",
        target=None,
        assurance_level="google_fresh_reauth",
        security_version=user.security_version,
        settings=settings,
    )
    dup_resp = await pwd_client.post(
        "/api/v1/account/password/set",
        json={"new_password": "AnotherStrongPassword123!"},
        headers={
            "Authorization": f"Bearer {data['access_token']}",
            "Cookie": f"codeatlas_refresh_token={rotated_cookie}",
            "X-Reauth-Token": second_proof,
        },
    )
    assert dup_resp.status_code == 409

    # User can now log in with email + password
    login_resp = await pwd_client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": "NewStrongPassword123!"},
    )
    assert login_resp.status_code == 200


@pytest.mark.asyncio
async def test_password_endpoints_validation_and_missing_prerequisites(
    pwd_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    settings = get_settings()
    oauth_user = User(
        email=f"edge-oauth-{uuid4()}@codeatlas.dev",
        hashed_password=None,
        display_name="Edge OAuth",
        is_active=True,
        is_verified=True,
    )
    pwd_user = User(
        email=f"edge-pwd-{uuid4()}@codeatlas.dev",
        hashed_password=hash_password("ValidPass123!"),
        display_name="Edge Pwd",
        is_active=True,
        is_verified=True,
    )
    db_session.add_all([oauth_user, pwd_user])
    await db_session.flush()

    fam1, fam2 = uuid4(), uuid4()
    raw1, raw2 = generate_secure_random_token(), generate_secure_random_token()
    await create_refresh_token(
        db_session,
        oauth_user.id,
        hash_token(raw1),
        datetime.now(UTC) + timedelta(days=7),
        token_family=fam1,
    )
    await create_refresh_token(
        db_session,
        pwd_user.id,
        hash_token(raw2),
        datetime.now(UTC) + timedelta(days=7),
        token_family=fam2,
    )
    await db_session.flush()

    tok1 = create_access_token(
        oauth_user.id,
        oauth_user.email,
        settings=settings,
        session_family=fam1,
        security_version=oauth_user.security_version,
    )
    tok2 = create_access_token(
        pwd_user.id,
        pwd_user.email,
        settings=settings,
        session_family=fam2,
        security_version=pwd_user.security_version,
    )

    # Missing X-Reauth-Token on /password/set -> 401
    no_reauth = await pwd_client.post(
        "/api/v1/account/password/set",
        json={"new_password": "StrongPassword1!"},
        headers={"Authorization": f"Bearer {tok1}", "Cookie": f"codeatlas_refresh_token={raw1}"},
    )
    assert no_reauth.status_code == 401

    # /password/change on OAuth-only user -> 400
    no_pwd_chg = await pwd_client.post(
        "/api/v1/account/password/change",
        json={"current_password": "ValidPass123!", "new_password": "StrongPassword2!"},
        headers={"Authorization": f"Bearer {tok1}", "Cookie": f"codeatlas_refresh_token={raw1}"},
    )
    assert no_pwd_chg.status_code == 400

    # /password/change with same password -> 400
    same_pwd = await pwd_client.post(
        "/api/v1/account/password/change",
        json={"current_password": "ValidPass123!", "new_password": "ValidPass123!"},
        headers={"Authorization": f"Bearer {tok2}", "Cookie": f"codeatlas_refresh_token={raw2}"},
    )
    assert same_pwd.status_code == 400


@pytest.mark.asyncio
async def test_change_password_revokes_other_sessions_and_invalidates_outstanding_proofs(
    pwd_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    settings = get_settings()
    user = User(
        email=f"chg-pwd-{uuid4()}@codeatlas.dev",
        hashed_password=hash_password("OldPassword123!"),
        display_name="Password User",
        is_active=True,
        is_verified=True,
    )
    db_session.add(user)
    await db_session.flush()

    fam_current = uuid4()
    raw_current = generate_secure_random_token()
    await create_refresh_token(
        db_session,
        user.id,
        hash_token(raw_current),
        datetime.now(UTC) + timedelta(days=7),
        token_family=fam_current,
        auth_method="password",
    )
    fam_other = uuid4()
    raw_other = generate_secure_random_token()
    await create_refresh_token(
        db_session,
        user.id,
        hash_token(raw_other),
        datetime.now(UTC) + timedelta(days=7),
        token_family=fam_other,
        auth_method="password",
    )
    await db_session.flush()

    access_token = create_access_token(
        user.id,
        user.email,
        settings=settings,
        session_family=fam_current,
        security_version=user.security_version,
    )

    # Outstanding reauth proof issued at security_version=user.security_version (1)
    pre_change_proof, _ = create_reauth_proof(
        user_id=user.id,
        session_family=fam_current,
        purpose="unlink_identity",
        target="google",
        assurance_level="password_verified",
        security_version=user.security_version,
        settings=settings,
    )

    # Wrong current password -> 401
    bad_resp = await pwd_client.post(
        "/api/v1/account/password/change",
        json={"current_password": "WrongPassword123!", "new_password": "NewPassword456!"},
        headers={
            "Authorization": f"Bearer {access_token}",
            "Cookie": f"codeatlas_refresh_token={raw_current}",
        },
    )
    assert bad_resp.status_code == 401

    # Valid password change -> 200
    ok_resp = await pwd_client.post(
        "/api/v1/account/password/change",
        json={"current_password": "OldPassword123!", "new_password": "NewPassword456!"},
        headers={
            "Authorization": f"Bearer {access_token}",
            "Cookie": f"codeatlas_refresh_token={raw_current}",
        },
    )
    assert ok_resp.status_code == 200
    assert ok_resp.headers.get("cache-control") == "no-store"
    rotated_cookie = ok_resp.cookies.get("codeatlas_refresh_token")
    assert rotated_cookie and rotated_cookie != raw_current

    await db_session.refresh(user)
    assert user.security_version == 2
    assert verify_password("NewPassword456!", user.hashed_password)

    # Other session was revoked
    other_rows = (
        (
            await db_session.execute(
                select(RefreshTokenSession).where(RefreshTokenSession.token_family == fam_other)
            )
        )
        .scalars()
        .all()
    )
    assert all(r.is_revoked for r in other_rows)

    # Old password fails, new password succeeds
    old_login = await pwd_client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": "OldPassword123!"},
    )
    assert old_login.status_code == 401
    new_login = await pwd_client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": "NewPassword456!"},
    )
    assert new_login.status_code == 200

    # Pre-change reauth proof is now invalid because security_version incremented
    from app.services.account import validate_and_consume_reauth_proof

    with pytest.raises(Exception) as exc_info:
        await validate_and_consume_reauth_proof(
            db_session,
            pre_change_proof,
            expected_user=user,
            expected_session_family=fam_current,
            expected_purpose="unlink_identity",
            expected_target="google",
        )
    assert getattr(exc_info.value, "status_code", None) == 401


@pytest.mark.asyncio
async def test_concurrent_set_password_requests_allow_only_one_winner() -> None:
    db_url = get_test_database_url()
    engine = create_async_engine(db_url, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    settings = get_settings()

    user_id = uuid4()
    family = uuid4()
    raw_refresh = generate_secure_random_token()
    email = f"concurrent-set-{user_id}@codeatlas.dev"

    async with session_factory() as seed_session:
        user = User(
            id=user_id,
            email=email,
            hashed_password=None,
            display_name="Concurrent Set User",
            is_active=True,
            is_verified=True,
        )
        seed_session.add(user)
        await seed_session.flush()
        await create_refresh_token(
            seed_session,
            user.id,
            hash_token(raw_refresh),
            datetime.now(UTC) + timedelta(days=7),
            token_family=family,
            auth_method="google",
        )
        await seed_session.commit()

    access_token = create_access_token(
        user_id, email, settings=settings, session_family=family, security_version=1
    )
    proof1, _ = create_reauth_proof(
        user_id=user_id,
        session_family=family,
        purpose="set_password",
        target=None,
        assurance_level="google_fresh_reauth",
        security_version=1,
        settings=settings,
    )
    proof2, _ = create_reauth_proof(
        user_id=user_id,
        session_family=family,
        purpose="set_password",
        target=None,
        assurance_level="google_fresh_reauth",
        security_version=1,
        settings=settings,
    )

    async def override_concurrent_db():
        async with session_factory() as req_session:
            yield req_session

    fastapi_app.dependency_overrides[get_db] = override_concurrent_db
    try:
        transport = ASGITransport(app=fastapi_app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r1, r2 = await asyncio.gather(
                client.post(
                    "/api/v1/account/password/set",
                    json={"new_password": "ConcurrentPassword1!"},
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Cookie": f"codeatlas_refresh_token={raw_refresh}",
                        "X-Reauth-Token": proof1,
                    },
                ),
                client.post(
                    "/api/v1/account/password/set",
                    json={"new_password": "ConcurrentPassword2!"},
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Cookie": f"codeatlas_refresh_token={raw_refresh}",
                        "X-Reauth-Token": proof2,
                    },
                ),
            )
        statuses = sorted([r1.status_code, r2.status_code])
        assert statuses[0] == 200
        assert statuses[1] in (401, 409)
    finally:
        fastapi_app.dependency_overrides.clear()
        async with session_factory() as cleanup_session:
            await cleanup_session.execute(
                delete(ConsumedSecurityToken).where(ConsumedSecurityToken.purpose == "reauth_proof")
            )
            await cleanup_session.execute(
                delete(RefreshTokenSession).where(RefreshTokenSession.user_id == user_id)
            )
            await cleanup_session.execute(delete(User).where(User.id == user_id))
            await cleanup_session.commit()
        await engine.dispose()

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import pytest_asyncio
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.dependencies import get_db
from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    create_reauth_proof,
    decode_access_token,
    decode_oauth_state_token,
    decode_reauth_proof,
    generate_secure_random_token,
    hash_password,
    hash_token,
)
from app.database.models import User
from app.database.repositories import create_refresh_token
from app.main import app as fastapi_app
from app.services.account import validate_and_consume_reauth_proof
from tests.conftest import get_test_database_url


@pytest_asyncio.fixture
async def reauth_client(db_session: AsyncSession):
    async def override_get_db():
        yield db_session

    fastapi_app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=fastapi_app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    fastapi_app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_reauthenticate_password_endpoint_and_token_separation(
    reauth_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    settings = get_settings()
    pwd_user = User(
        email=f"reauth-pwd-{uuid4()}@codeatlas.dev",
        hashed_password=hash_password("SecurePass123"),
        display_name="Reauth Pwd",
        is_active=True,
        is_verified=True,
    )
    oauth_user = User(
        email=f"reauth-oauth-{uuid4()}@codeatlas.dev",
        hashed_password=None,
        display_name="Reauth OAuth",
        is_active=True,
        is_verified=True,
    )
    db_session.add_all([pwd_user, oauth_user])
    await db_session.flush()

    fam_pwd = uuid4()
    raw_pwd = generate_secure_random_token()
    await create_refresh_token(
        db_session,
        pwd_user.id,
        hash_token(raw_pwd),
        datetime.now(UTC) + timedelta(days=7),
        token_family=fam_pwd,
    )
    fam_oauth = uuid4()
    raw_oauth = generate_secure_random_token()
    await create_refresh_token(
        db_session,
        oauth_user.id,
        hash_token(raw_oauth),
        datetime.now(UTC) + timedelta(days=7),
        token_family=fam_oauth,
    )
    await db_session.flush()

    pwd_access = create_access_token(
        pwd_user.id,
        pwd_user.email,
        settings=settings,
        session_family=fam_pwd,
        security_version=pwd_user.security_version,
    )
    oauth_access = create_access_token(
        oauth_user.id,
        oauth_user.email,
        settings=settings,
        session_family=fam_oauth,
        security_version=oauth_user.security_version,
    )

    # 1. Valid password reauth succeeds with Cache-Control: no-store
    reauth_client.cookies.set("codeatlas_refresh_token", raw_pwd)
    res = await reauth_client.post(
        "/api/v1/account/reauthenticate",
        json={"password": "SecurePass123", "purpose": "link_identity", "target": "google"},
        headers={"Authorization": f"Bearer {pwd_access}"},
    )
    assert res.status_code == 200
    assert res.headers.get("cache-control") == "no-store"
    body = res.json()
    assert body["purpose"] == "link_identity"
    assert body["target"] == "google"
    assert body["assurance_level"] == "password_verified"
    assert body["expires_in"] == 300

    # Token separation: reauth proof cannot be used as access or oauth_flow token
    with pytest.raises(HTTPException) as exc_acc:
        decode_access_token(body["reauth_token"], settings=settings)
    assert exc_acc.value.status_code == 401
    with pytest.raises(HTTPException) as exc_oauth:
        decode_oauth_state_token(body["reauth_token"], settings=settings)
    assert exc_oauth.value.status_code == 400
    with pytest.raises(HTTPException) as exc_reauth:
        decode_reauth_proof(pwd_access, settings=settings)
    assert exc_reauth.value.status_code == 401

    # 2. Wrong password rejected
    bad_res = await reauth_client.post(
        "/api/v1/account/reauthenticate",
        json={"password": "WrongPassword1", "purpose": "link_identity", "target": "google"},
        headers={"Authorization": f"Bearer {pwd_access}"},
    )
    assert bad_res.status_code == 401

    # 3. Password user requesting set_password rejected with 409
    conflict_res = await reauth_client.post(
        "/api/v1/account/reauthenticate",
        json={"password": "SecurePass123", "purpose": "set_password"},
        headers={"Authorization": f"Bearer {pwd_access}"},
    )
    assert conflict_res.status_code == 409

    # 4. OAuth-only user rejected with 400
    reauth_client.cookies.set("codeatlas_refresh_token", raw_oauth)
    oauth_res = await reauth_client.post(
        "/api/v1/account/reauthenticate",
        json={"password": "AnyPassword1", "purpose": "set_password"},
        headers={"Authorization": f"Bearer {oauth_access}"},
    )
    assert oauth_res.status_code == 400


@pytest.mark.asyncio
async def test_validate_and_consume_reauth_proof_checks_and_invalidation(
    db_session: AsyncSession,
) -> None:
    settings = get_settings()
    user = User(
        email=f"proof-{uuid4()}@codeatlas.dev",
        hashed_password=None,
        display_name="Proof User",
        security_version=1,
    )
    other = User(
        email=f"proof-other-{uuid4()}@codeatlas.dev",
        hashed_password=None,
        display_name="Other",
        security_version=1,
    )
    db_session.add_all([user, other])
    await db_session.flush()

    fam = uuid4()
    token, _ = create_reauth_proof(
        user_id=user.id,
        session_family=fam,
        purpose="set_password",
        target=None,
        assurance_level="google_fresh_reauth",
        security_version=user.security_version,
        settings=settings,
    )

    # Wrong user -> 403
    with pytest.raises(HTTPException) as exc:
        await validate_and_consume_reauth_proof(
            db_session,
            token,
            expected_user=other,
            expected_session_family=fam,
            expected_purpose="set_password",
        )
    assert exc.value.status_code == 403

    # Wrong session family -> 401
    with pytest.raises(HTTPException) as exc:
        await validate_and_consume_reauth_proof(
            db_session,
            token,
            expected_user=user,
            expected_session_family=uuid4(),
            expected_purpose="set_password",
        )
    assert exc.value.status_code == 401

    # Wrong operation -> 403
    with pytest.raises(HTTPException) as exc:
        await validate_and_consume_reauth_proof(
            db_session,
            token,
            expected_user=user,
            expected_session_family=fam,
            expected_purpose="link_identity",
            expected_target="google",
        )
    assert exc.value.status_code == 403

    # Credential change (security_version bumped) invalidates outstanding proof -> 401
    user.security_version = 2
    with pytest.raises(HTTPException) as exc:
        await validate_and_consume_reauth_proof(
            db_session,
            token,
            expected_user=user,
            expected_session_family=fam,
            expected_purpose="set_password",
        )
    assert exc.value.status_code == 401
    user.security_version = 1

    # Expired proof -> 401
    expired_token, _ = create_reauth_proof(
        user_id=user.id,
        session_family=fam,
        purpose="set_password",
        target=None,
        assurance_level="google_fresh_reauth",
        security_version=1,
        settings=settings,
        expires_delta=timedelta(seconds=-5),
    )
    with pytest.raises(HTTPException) as exc:
        await validate_and_consume_reauth_proof(
            db_session,
            expired_token,
            expected_user=user,
            expected_session_family=fam,
            expected_purpose="set_password",
        )
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_concurrent_reauth_proof_consumption_allows_only_one() -> None:
    """Real PostgreSQL concurrency test: one proof can be consumed by at most one caller."""
    test_url = get_test_database_url()
    engine = create_async_engine(test_url, poolclass=NullPool)
    maker = async_sessionmaker(engine, expire_on_commit=False)

    user = User(
        id=uuid4(),
        email=f"race-proof-{uuid4()}@codeatlas.dev",
        display_name="Race Proof",
        security_version=1,
    )
    fam = uuid4()
    token, _ = create_reauth_proof(
        user_id=user.id,
        session_family=fam,
        purpose="set_password",
        target=None,
        assurance_level="google_fresh_reauth",
        security_version=1,
        settings=get_settings(),
    )

    async def _try_consume():
        async with maker() as sess:
            try:
                await validate_and_consume_reauth_proof(
                    sess,
                    token,
                    expected_user=user,
                    expected_session_family=fam,
                    expected_purpose="set_password",
                )
                await sess.commit()
                return "ok"
            except HTTPException as exc:
                await sess.rollback()
                return f"err:{exc.status_code}"

    try:
        r1, r2 = await asyncio.gather(_try_consume(), _try_consume())
        assert sorted([r1, r2]) == ["err:401", "ok"]
    finally:
        await engine.dispose()

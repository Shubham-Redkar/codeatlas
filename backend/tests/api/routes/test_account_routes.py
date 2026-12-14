from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_db
from app.core.config import get_settings
from app.core.security import create_access_token, hash_password
from app.database.models import Repository, User, UserIdentity
from app.main import app as fastapi_app


@pytest_asyncio.fixture
async def account_client(db_session: AsyncSession):
    async def override_get_db():
        yield db_session

    fastapi_app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=fastapi_app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    fastapi_app.dependency_overrides.clear()


def _auth_headers(user: User) -> dict[str, str]:
    token = create_access_token(user_id=user.id, email=user.email, settings=get_settings())
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_account_endpoints_require_authentication(account_client: AsyncClient) -> None:
    assert (await account_client.get("/api/v1/auth/me")).status_code == 401
    assert (
        await account_client.patch("/api/v1/account/profile", json={"display_name": "Test"})
    ).status_code == 401
    assert (await account_client.get("/api/v1/account/identities")).status_code == 401


@pytest.mark.asyncio
async def test_auth_me_returns_safe_profile_with_has_password(
    account_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    pwd_user = User(
        email=f"pwd-{uuid4()}@codeatlas.dev",
        hashed_password=hash_password("SecurePass123"),
        display_name="Password User",
        is_active=True,
        is_verified=True,
    )
    oauth_user = User(
        email=f"oauth-{uuid4()}@codeatlas.dev",
        hashed_password=None,
        display_name="OAuth User",
        is_active=True,
        is_verified=True,
    )
    db_session.add_all([pwd_user, oauth_user])
    await db_session.flush()

    res_pwd = await account_client.get("/api/v1/auth/me", headers=_auth_headers(pwd_user))
    assert res_pwd.status_code == 200
    body_pwd = res_pwd.json()
    assert body_pwd["has_password"] is True
    assert "hashed_password" not in body_pwd

    res_oauth = await account_client.get("/api/v1/auth/me", headers=_auth_headers(oauth_user))
    assert res_oauth.status_code == 200
    body_oauth = res_oauth.json()
    assert body_oauth["has_password"] is False
    assert "hashed_password" not in body_oauth


@pytest.mark.asyncio
async def test_update_profile_display_name_and_preserves_ownership(
    account_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    user = User(
        email=f"profile-{uuid4()}@codeatlas.dev",
        hashed_password=hash_password("SecurePass123"),
        display_name="Original Name",
        is_active=True,
        is_verified=True,
    )
    other_user = User(
        email=f"other-{uuid4()}@codeatlas.dev",
        hashed_password=hash_password("SecurePass123"),
        display_name="Other User",
        is_active=True,
        is_verified=True,
    )
    db_session.add_all([user, other_user])
    await db_session.flush()

    repo = Repository(
        name="owned-repo",
        url=f"https://github.com/org/repo-{uuid4()}",
        branch="main",
        user_id=user.id,
    )
    db_session.add(repo)
    await db_session.flush()

    res = await account_client.patch(
        "/api/v1/account/profile",
        json={"display_name": "  Ada Lovelace  "},
        headers=_auth_headers(user),
    )
    assert res.status_code == 200
    data = res.json()
    assert data["display_name"] == "Ada Lovelace"
    assert data["email"] == user.email
    assert data["id"] == str(user.id)

    # Other user untouched, repository ownership preserved
    refreshed_other = (
        await db_session.execute(select(User).where(User.id == other_user.id))
    ).scalar_one()
    assert refreshed_other.display_name == "Other User"
    refreshed_repo = (
        await db_session.execute(select(Repository).where(Repository.id == repo.id))
    ).scalar_one()
    assert refreshed_repo.user_id == user.id


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        {"display_name": ""},
        {"display_name": "   "},
        {"display_name": "A" * 101},
        {"display_name": "Valid", "email": "hacked@codeatlas.dev"},
        {"display_name": "Valid", "id": str(uuid4())},
        {"display_name": "Valid", "hashed_password": "evil"},
        {"display_name": "Valid", "is_verified": True},
        {"display_name": "Valid", "is_active": False},
    ],
)
async def test_update_profile_rejects_invalid_and_mass_assignment_fields(
    account_client: AsyncClient,
    db_session: AsyncSession,
    payload: dict[str, object],
) -> None:
    user = User(
        email=f"validate-{uuid4()}@codeatlas.dev",
        hashed_password=hash_password("SecurePass123"),
        display_name="Safe Name",
    )
    db_session.add(user)
    await db_session.flush()

    res = await account_client.patch(
        "/api/v1/account/profile",
        json=payload,
        headers=_auth_headers(user),
    )
    assert res.status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("has_pwd", "providers", "expected_count"),
    [
        (True, [], 1),
        (False, ["google"], 1),
        (False, ["github"], 1),
        (False, ["google", "github"], 2),
        (True, ["google"], 2),
        (True, ["github"], 2),
        (True, ["google", "github"], 3),
    ],
)
async def test_list_identities_combinations_and_isolation(
    account_client: AsyncClient,
    db_session: AsyncSession,
    has_pwd: bool,
    providers: list[str],
    expected_count: int,
) -> None:
    user = User(
        email=f"combo-{uuid4()}@codeatlas.dev",
        hashed_password=hash_password("SecurePass123") if has_pwd else None,
        display_name="Combo User",
        is_verified=True,
    )
    stranger = User(
        email=f"stranger-{uuid4()}@codeatlas.dev",
        hashed_password=None,
        display_name="Stranger",
        is_verified=True,
    )
    db_session.add_all([user, stranger])
    await db_session.flush()

    for prov in providers:
        db_session.add(
            UserIdentity(
                user_id=user.id,
                provider=prov,
                provider_user_id=f"{prov}-sub-{uuid4()}",
                provider_email=f"{prov}-{uuid4()}@example.com",
                is_email_verified=True,
            )
        )
    # Stranger's identity must never leak
    db_session.add(
        UserIdentity(
            user_id=stranger.id,
            provider="google",
            provider_user_id=f"stranger-sub-{uuid4()}",
            provider_email="stranger@gmail.com",
            is_email_verified=True,
        )
    )
    await db_session.flush()

    res = await account_client.get("/api/v1/account/identities", headers=_auth_headers(user))
    assert res.status_code == 200
    body = res.json()
    assert body["has_password"] is has_pwd
    assert body["usable_auth_methods_count"] == expected_count
    assert [i["provider"] for i in body["identities"]] == sorted(providers)
    for item in body["identities"]:
        assert set(item.keys()) == {"provider", "provider_email", "is_email_verified", "created_at"}

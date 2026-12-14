import asyncio
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.database.models import User, UserIdentity
from tests.conftest import get_test_database_url


@pytest.mark.asyncio
async def test_create_user_identity_model(db_session: AsyncSession) -> None:
    """Verify UserIdentity creation and relationship with User model."""
    user = User(
        email="identity_model_test@codeatlas.dev",
        hashed_password=None,
        display_name="Identity Tester",
        is_active=True,
        is_verified=True,
    )
    db_session.add(user)
    await db_session.flush()

    identity = UserIdentity(
        user_id=user.id,
        provider="google",
        provider_user_id="google-sub-model-12345",
        provider_email="identity_model_test@codeatlas.dev",
        is_email_verified=True,
    )
    db_session.add(identity)
    await db_session.flush()

    result = await db_session.execute(select(UserIdentity).where(UserIdentity.id == identity.id))
    persisted = result.scalar_one()

    assert persisted.user_id == user.id
    assert persisted.provider == "google"
    assert persisted.provider_user_id == "google-sub-model-12345"
    assert persisted.provider_email == "identity_model_test@codeatlas.dev"
    assert persisted.is_email_verified is True


@pytest.mark.asyncio
async def test_user_identity_unique_constraint(db_session: AsyncSession) -> None:
    """Verify that (provider, provider_user_id) composite unique constraint is enforced."""
    user1 = User(
        email="user1_ident@codeatlas.dev",
        hashed_password=None,
        display_name="User 1",
    )
    user2 = User(
        email="user2_ident@codeatlas.dev",
        hashed_password=None,
        display_name="User 2",
    )
    db_session.add_all([user1, user2])
    await db_session.flush()

    identity1 = UserIdentity(
        user_id=user1.id,
        provider="google",
        provider_user_id="duplicate-sub-9999",
        provider_email="user1_ident@codeatlas.dev",
    )
    db_session.add(identity1)
    await db_session.flush()

    identity2 = UserIdentity(
        user_id=user2.id,
        provider="google",
        provider_user_id="duplicate-sub-9999",
        provider_email="user2_ident@codeatlas.dev",
    )
    db_session.add(identity2)
    with pytest.raises(IntegrityError):
        await db_session.flush()

    await db_session.rollback()


@pytest.mark.asyncio
async def test_user_can_link_google_and_github_identities(db_session: AsyncSession) -> None:
    """One user can link both a Google identity and a GitHub identity."""
    user = User(
        email="multi_provider@codeatlas.dev",
        hashed_password=None,
        display_name="Multi Provider",
    )
    db_session.add(user)
    await db_session.flush()

    google_ident = UserIdentity(
        user_id=user.id,
        provider="google",
        provider_user_id="google-sub-multi-1",
        provider_email="multi@gmail.com",
    )
    github_ident = UserIdentity(
        user_id=user.id,
        provider="github",
        provider_user_id="github-id-multi-1",
        provider_email="multi@github.com",
    )
    db_session.add_all([google_ident, github_ident])
    await db_session.flush()

    result = await db_session.execute(select(UserIdentity).where(UserIdentity.user_id == user.id))
    identities = list(result.scalars().all())
    assert {i.provider for i in identities} == {"google", "github"}


@pytest.mark.asyncio
async def test_user_cannot_link_two_identities_for_same_provider(db_session: AsyncSession) -> None:
    """Enforce (user_id, provider) uniqueness: one identity per provider per user."""
    user = User(
        email="dup_provider_user@codeatlas.dev",
        hashed_password=None,
        display_name="Dup Provider",
    )
    db_session.add(user)
    await db_session.flush()

    ident1 = UserIdentity(
        user_id=user.id,
        provider="github",
        provider_user_id="github-sub-1",
    )
    db_session.add(ident1)
    await db_session.flush()

    ident2 = UserIdentity(
        user_id=user.id,
        provider="github",
        provider_user_id="github-sub-2",
    )
    db_session.add(ident2)
    with pytest.raises(IntegrityError):
        await db_session.flush()

    await db_session.rollback()


@pytest.mark.asyncio
async def test_concurrent_same_provider_subject_different_users_enforces_uniqueness() -> None:
    """Concurrent same (provider, provider_user_id) inserts across users allow only 1."""
    test_url = get_test_database_url()
    engine = create_async_engine(test_url, poolclass=NullPool)
    maker = async_sessionmaker(engine, expire_on_commit=False)

    u1_id = uuid4()
    u2_id = uuid4()
    shared_subject = f"race-sub-{uuid4()}"

    async with maker() as setup_sess:
        setup_sess.add_all(
            [
                User(id=u1_id, email=f"race1-{u1_id}@codeatlas.dev", display_name="Race 1"),
                User(id=u2_id, email=f"race2-{u2_id}@codeatlas.dev", display_name="Race 2"),
            ]
        )
        await setup_sess.commit()

    async def _insert(user_id):
        async with maker() as sess:
            sess.add(
                UserIdentity(
                    user_id=user_id,
                    provider="google",
                    provider_user_id=shared_subject,
                )
            )
            try:
                await sess.commit()
                return "ok"
            except IntegrityError:
                await sess.rollback()
                return "integrity_error"

    try:
        r1, r2 = await asyncio.gather(_insert(u1_id), _insert(u2_id))
        assert sorted([r1, r2]) == ["integrity_error", "ok"]
    finally:
        async with maker() as cleanup_sess:
            for uid in (u1_id, u2_id):
                u = (
                    await cleanup_sess.execute(select(User).where(User.id == uid))
                ).scalar_one_or_none()
                if u is not None:
                    await cleanup_sess.delete(u)
            await cleanup_sess.commit()
        await engine.dispose()


@pytest.mark.asyncio
async def test_concurrent_same_user_same_provider_different_subjects_enforces_uniqueness() -> None:
    """Concurrent inserts of different subjects for the same (user_id, provider) allow only 1."""
    test_url = get_test_database_url()
    engine = create_async_engine(test_url, poolclass=NullPool)
    maker = async_sessionmaker(engine, expire_on_commit=False)

    uid = uuid4()
    async with maker() as setup_sess:
        setup_sess.add(User(id=uid, email=f"race-single-{uid}@codeatlas.dev", display_name="Race"))
        await setup_sess.commit()

    async def _insert(sub: str):
        async with maker() as sess:
            sess.add(
                UserIdentity(
                    user_id=uid,
                    provider="github",
                    provider_user_id=sub,
                )
            )
            try:
                await sess.commit()
                return "ok"
            except IntegrityError:
                await sess.rollback()
                return "integrity_error"

    try:
        r1, r2 = await asyncio.gather(_insert(f"gh-a-{uuid4()}"), _insert(f"gh-b-{uuid4()}"))
        assert sorted([r1, r2]) == ["integrity_error", "ok"]
    finally:
        async with maker() as cleanup_sess:
            u = (
                await cleanup_sess.execute(select(User).where(User.id == uid))
            ).scalar_one_or_none()
            if u is not None:
                await cleanup_sess.delete(u)
            await cleanup_sess.commit()
        await engine.dispose()

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import User, UserIdentity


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

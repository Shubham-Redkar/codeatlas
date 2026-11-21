import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.repositories.user import create_user
from app.database.repositories.user_identity import (
    create_user_identity,
    get_user_identities_by_user_id,
    get_user_identity_by_provider,
)


@pytest.mark.asyncio
async def test_user_identity_repository_crud(db_session: AsyncSession) -> None:
    """Verify create_user_identity and query functions."""
    user = await create_user(
        session=db_session,
        email="repo_ident_test@codeatlas.dev",
        hashed_password=None,
        display_name="Repo Tester",
        is_verified=True,
    )

    created_ident = await create_user_identity(
        session=db_session,
        user_id=user.id,
        provider="google",
        provider_user_id="google-repo-sub-8888",
        provider_email="repo_ident_test@codeatlas.dev",
        is_email_verified=True,
    )

    assert created_ident.id is not None
    assert created_ident.user_id == user.id

    # Lookup by provider and subject
    found = await get_user_identity_by_provider(
        session=db_session,
        provider="google",
        provider_user_id="google-repo-sub-8888",
    )
    assert found is not None
    assert found.id == created_ident.id
    assert found.provider_email == "repo_ident_test@codeatlas.dev"

    # Case insensitivity lookup
    found_case = await get_user_identity_by_provider(
        session=db_session,
        provider="GOOGLE",
        provider_user_id="google-repo-sub-8888",
    )
    assert found_case is not None
    assert found_case.id == created_ident.id

    # Lookup by user id
    user_identities = await get_user_identities_by_user_id(db_session, user.id)
    assert len(user_identities) == 1
    assert user_identities[0].id == created_ident.id

from sqlalchemy.ext.asyncio import AsyncSession

from ..database.models import User
from ..database.repositories import (
    get_user_identities_by_user_id,
    update_user_display_name,
)
from ..schemas.account import (
    AccountIdentitiesResponse,
    AccountProfileUpdateRequest,
    LinkedIdentitySummary,
)
from ..schemas.auth import UserResponse

SUPPORTED_PROVIDERS = frozenset({"google", "github"})


def get_account_profile(user: User) -> UserResponse:
    """Serialize safe account profile fields for the authenticated user."""
    return UserResponse.model_validate(user)


async def update_account_profile(
    session: AsyncSession,
    user: User,
    request: AccountProfileUpdateRequest,
) -> UserResponse:
    """Update supported non-sensitive profile fields for the authenticated user."""
    updated_user = await update_user_display_name(
        session=session,
        user=user,
        display_name=request.display_name,
    )
    await session.commit()
    return UserResponse.model_validate(updated_user)


async def get_connected_identities(
    session: AsyncSession,
    user: User,
) -> AccountIdentitiesResponse:
    """Retrieve connected authentication methods and locally configured method count."""
    identities = await get_user_identities_by_user_id(session, user.id)
    summaries = [
        LinkedIdentitySummary.model_validate(identity)
        for identity in identities
        if identity.provider in SUPPORTED_PROVIDERS
    ]
    has_password = user.hashed_password is not None
    usable_auth_methods_count = (1 if has_password else 0) + len(summaries)
    return AccountIdentitiesResponse(
        has_password=has_password,
        usable_auth_methods_count=usable_auth_methods_count,
        identities=summaries,
    )

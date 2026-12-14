from fastapi import APIRouter, Response, status

from ...schemas.account import (
    AccountIdentitiesResponse,
    AccountProfileUpdateRequest,
    ReauthenticatePasswordRequest,
    ReauthenticateResponse,
)
from ...schemas.auth import UserResponse
from ...services.account import (
    get_connected_identities,
    reauthenticate_with_password,
    update_account_profile,
)
from ..dependencies import CurrentUserDep, SensitiveSessionDep, SessionDep

router = APIRouter(
    prefix="/account",
    tags=["account"],
)


@router.patch(
    "/profile",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
)
async def update_profile(
    request_data: AccountProfileUpdateRequest,
    current_user: CurrentUserDep,
    session: SessionDep,
) -> UserResponse:
    """Update supported non-sensitive profile fields for the authenticated user."""
    return await update_account_profile(
        session=session,
        user=current_user,
        request=request_data,
    )


@router.get(
    "/identities",
    response_model=AccountIdentitiesResponse,
    status_code=status.HTTP_200_OK,
)
async def list_identities(
    current_user: CurrentUserDep,
    session: SessionDep,
) -> AccountIdentitiesResponse:
    """List locally configured authentication methods for the authenticated user."""
    return await get_connected_identities(
        session=session,
        user=current_user,
    )


@router.post(
    "/reauthenticate",
    response_model=ReauthenticateResponse,
    status_code=status.HTTP_200_OK,
)
async def reauthenticate_password(
    request_data: ReauthenticatePasswordRequest,
    response: Response,
    ctx: SensitiveSessionDep,
) -> ReauthenticateResponse:
    """Verify current password and issue a short-lived, single-use reauthentication proof."""
    response.headers["Cache-Control"] = "no-store"
    return await reauthenticate_with_password(ctx=ctx, request=request_data)

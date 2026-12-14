from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SupportedProvider = Literal["google", "github"]


class AccountProfileUpdateRequest(BaseModel):
    """Payload for updating non-sensitive account profile fields."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    display_name: str = Field(
        min_length=1,
        max_length=100,
        description="Updated user display name.",
        examples=["Ada Lovelace"],
    )


class LinkedIdentitySummary(BaseModel):
    """Safe summary of an externally linked OAuth identity."""

    model_config = ConfigDict(
        from_attributes=True,
        extra="forbid",
    )

    provider: SupportedProvider
    provider_email: str | None = None
    is_email_verified: bool
    created_at: datetime


class AccountIdentitiesResponse(BaseModel):
    """Summary of all locally configured authentication methods for the current user."""

    model_config = ConfigDict(
        extra="forbid",
    )

    has_password: bool
    usable_auth_methods_count: int
    identities: list[LinkedIdentitySummary]

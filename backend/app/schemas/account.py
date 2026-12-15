from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SupportedProvider = Literal["google", "github"]
ReauthPurpose = Literal["set_password", "link_identity", "unlink_identity"]
ReauthAssuranceLevel = Literal[
    "password_verified",
    "google_fresh_reauth",
    "google_session_reauth",
    "github_session_reauth",
]


class ReauthenticatePasswordRequest(BaseModel):
    """Payload for password-based sensitive-operation reauthentication."""

    model_config = ConfigDict(
        extra="forbid",
    )

    password: str = Field(
        min_length=1,
        max_length=128,
        description="Current account password.",
    )
    purpose: ReauthPurpose = Field(
        description="Target sensitive operation.",
    )
    target: SupportedProvider | None = Field(
        default=None,
        description="Target provider when purpose is link_identity or unlink_identity.",
    )


class ReauthenticateResponse(BaseModel):
    """Short-lived, single-use reauthentication proof response."""

    model_config = ConfigDict(
        extra="forbid",
    )

    reauth_token: str
    expires_in: int
    purpose: ReauthPurpose
    target: SupportedProvider | None = None
    assurance_level: ReauthAssuranceLevel


class OAuthReauthStartRequest(BaseModel):
    """Payload to initiate OAuth identity re-verification for a sensitive operation."""

    model_config = ConfigDict(
        extra="forbid",
    )

    purpose: ReauthPurpose = Field(
        description="Target sensitive operation.",
    )
    target: SupportedProvider | None = Field(
        default=None,
        description="Target provider when purpose is link_identity or unlink_identity.",
    )


class OAuthReauthStartResponse(BaseModel):
    """Response containing the provider authorization URL for re-verification."""

    model_config = ConfigDict(
        extra="forbid",
    )

    authorization_url: str


class IdentityLinkStartResponse(BaseModel):
    """Response containing the provider authorization URL for explicit identity linking."""

    model_config = ConfigDict(
        extra="forbid",
    )

    authorization_url: str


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


class SetPasswordRequest(BaseModel):
    """Payload for setting an initial password on an OAuth-only account."""

    model_config = ConfigDict(
        extra="forbid",
    )

    new_password: str = Field(
        min_length=8,
        max_length=128,
        description="New password (minimum 8 characters, at least one digit and one letter).",
    )


class ChangePasswordRequest(BaseModel):
    """Payload for changing an existing account password."""

    model_config = ConfigDict(
        extra="forbid",
    )

    current_password: str = Field(
        min_length=1,
        max_length=128,
        description="Current account password.",
    )
    new_password: str = Field(
        min_length=8,
        max_length=128,
        description="New password (minimum 8 characters, at least one digit and one letter).",
    )

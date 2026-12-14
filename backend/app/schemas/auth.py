from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserRegisterRequest(BaseModel):
    """Payload for registering a new user account with email and password."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    email: EmailStr = Field(
        description="User email address.",
        examples=["user@example.com"],
    )
    password: str = Field(
        min_length=8,
        max_length=128,
        description="User password (minimum 8 characters, at least one digit and one letter).",
        examples=["SecurePass123!"],
    )
    display_name: str = Field(
        min_length=1,
        max_length=100,
        description="User display name.",
        examples=["Jane Doe"],
    )


class UserLoginRequest(BaseModel):
    """Payload for logging into an existing account."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    email: EmailStr = Field(
        description="User email address.",
        examples=["user@example.com"],
    )
    password: str = Field(
        min_length=1,
        max_length=128,
        description="User account password.",
        examples=["SecurePass123!"],
    )


class UserResponse(BaseModel):
    """Public user profile information."""

    model_config = ConfigDict(
        from_attributes=True,
        extra="forbid",
    )

    id: UUID
    email: EmailStr
    display_name: str
    is_active: bool
    is_verified: bool
    created_at: datetime
    has_password: bool = False


class TokenResponse(BaseModel):
    """Authentication response returning access token and current user profile."""

    model_config = ConfigDict(
        extra="forbid",
    )

    access_token: str
    token_type: str = "bearer"
    expires_in: int = Field(
        description="Expiration time of the access token in seconds.",
    )
    user: UserResponse

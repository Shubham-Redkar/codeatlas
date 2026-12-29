import base64
import hashlib
import math
import re
import secrets
import threading
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import HTTPException, status

from .config import Settings, get_settings

# Argon2id password hasher with recommended parameters (64 MiB per op)
_PASSWORD_HASHER = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
)
_ARGON2_SEMAPHORE = threading.BoundedSemaphore(value=get_settings().argon2_max_concurrency)

# Minimum password policy: at least 8 characters, at least 1 digit, at least 1 letter/symbol
PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 128
_PASSWORD_HAS_DIGIT = re.compile(r"\d")
_PASSWORD_HAS_LETTER = re.compile(r"[a-zA-Z]")


def validate_password_strength(password: str) -> None:
    """Validate that the password satisfies security requirements."""
    if len(password) < PASSWORD_MIN_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Password must be at least {PASSWORD_MIN_LENGTH} characters long.",
        )
    if len(password) > PASSWORD_MAX_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Password must not exceed {PASSWORD_MAX_LENGTH} characters.",
        )
    if not _PASSWORD_HAS_DIGIT.search(password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must contain at least one digit.",
        )
    if not _PASSWORD_HAS_LETTER.search(password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must contain at least one letter.",
        )


def hash_password(password: str) -> str:
    """Hash a password using Argon2id."""
    with _ARGON2_SEMAPHORE:
        return _PASSWORD_HASHER.hash(password)


def verify_password(plain_password: str, hashed_password: str | None) -> bool:
    """Verify a password against an Argon2id hash. Safely rejects passwordless OAuth accounts."""
    if not hashed_password:
        return False
    try:
        with _ARGON2_SEMAPHORE:
            return _PASSWORD_HASHER.verify(hashed_password, plain_password)
    except (VerifyMismatchError, Exception):
        return False


def generate_pkce_pair() -> tuple[str, str]:
    """Generate PKCE code_verifier (64-byte URL-safe string) and S256 code_challenge."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return verifier, challenge


def create_oauth_state_token(
    state: str,
    code_verifier: str,
    nonce: str,
    settings: Settings | None = None,
    *,
    intent: str = "login",
    user_id: UUID | None = None,
    session_family: UUID | None = None,
    provider: str | None = None,
    expected_subject: str | None = None,
    purpose: str | None = None,
    target: str | None = None,
    security_version: int | None = None,
    assurance: str | None = None,
    auth_deadline: int | None = None,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a short-lived signed state token for OAuth authorization code flow with PKCE."""
    app_settings = settings or get_settings()
    now = datetime.now(UTC)
    expire = now + (expires_delta if expires_delta is not None else timedelta(minutes=10))
    payload: dict[str, Any] = {
        "jti": str(uuid4()),
        "state": state,
        "code_verifier": code_verifier,
        "nonce": nonce,
        "intent": intent,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "iss": "codeatlas",
        "type": "oauth_flow",
    }
    if user_id is not None:
        payload["sub"] = str(user_id)
    if session_family is not None:
        payload["sid"] = str(session_family)
    if provider is not None:
        payload["provider"] = provider
    if expected_subject is not None:
        payload["expected_subject"] = expected_subject
    if purpose is not None:
        payload["op"] = purpose
    if target is not None:
        payload["target"] = target
    if security_version is not None:
        payload["sv"] = security_version
    if assurance is not None:
        payload["assurance"] = assurance
    if auth_deadline is not None:
        payload["auth_deadline"] = auth_deadline
    return jwt.encode(
        payload,
        app_settings.jwt_secret_key,
        algorithm=app_settings.jwt_algorithm,
    )


_MAX_JWT_IAT_FUTURE_SKEW_SECONDS = 30


def _decode_jwt(
    token: str,
    *,
    settings: Settings,
    required_claims: list[str],
) -> dict[str, Any]:
    """Decode and validate a CodeAtlas JWT with bounded future-iat clock-skew tolerance."""
    payload = jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
        issuer="codeatlas",
        options={"require": required_claims, "verify_iat": False},
    )
    iat = payload.get("iat")
    if not isinstance(iat, (int, float)) or isinstance(iat, bool) or not math.isfinite(iat):
        raise jwt.InvalidIssuedAtError("Issued At claim (iat) must be numeric.")
    if iat > datetime.now(UTC).timestamp() + _MAX_JWT_IAT_FUTURE_SKEW_SECONDS:
        raise jwt.ImmatureSignatureError("The token is not yet valid (iat).")
    return payload


def decode_oauth_state_token(
    token: str,
    settings: Settings | None = None,
    *,
    expected_intent: str | None = None,
    allowed_intents: frozenset[str] | None = None,
) -> dict[str, Any]:
    """Decode and validate a temporary OAuth state token."""
    app_settings = settings or get_settings()
    try:
        payload = _decode_jwt(
            token,
            settings=app_settings,
            required_claims=["jti", "state", "code_verifier", "nonce", "exp", "iat", "iss"],
        )
        if payload.get("type") != "oauth_flow":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid OAuth state type.",
            )
        flow_intent = str(payload.get("intent", "login"))
        if expected_intent is not None and flow_intent != expected_intent:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid OAuth flow intent.",
            )
        if allowed_intents is not None and flow_intent not in allowed_intents:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid OAuth flow intent.",
            )
        return payload
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OAuth authorization flow expired. Please try again.",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid OAuth state parameter.",
        ) from exc


def generate_secure_random_token(nbytes: int = 48) -> str:
    """Generate a cryptographically secure random token (URL-safe string)."""
    return secrets.token_urlsafe(nbytes)


def hash_token(token: str) -> str:
    """Compute SHA-256 hex digest of a token for secure database storage."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_access_token(
    user_id: UUID,
    email: str,
    settings: Settings | None = None,
    expires_delta: timedelta | None = None,
    session_family: UUID | None = None,
    security_version: int | None = None,
) -> str:
    """Create a short-lived signed JWT access token, optionally bound to a session family."""
    app_settings = settings or get_settings()
    now = datetime.now(UTC)
    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + timedelta(minutes=app_settings.jwt_access_token_expire_minutes)

    payload: dict[str, str | int] = {
        "sub": str(user_id),
        "email": email,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "iss": "codeatlas",
        "type": "access",
    }
    if session_family is not None:
        payload["sid"] = str(session_family)
    if security_version is not None:
        payload["sv"] = security_version

    return jwt.encode(
        payload,
        app_settings.jwt_secret_key,
        algorithm=app_settings.jwt_algorithm,
    )


def decode_access_token(
    token: str,
    settings: Settings | None = None,
) -> dict[str, str | int]:
    """Decode and validate a JWT access token."""
    app_settings = settings or get_settings()
    try:
        payload = _decode_jwt(
            token,
            settings=app_settings,
            required_claims=["sub", "exp", "iat", "iss"],
        )
        if payload.get("type") != "access":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token type.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return payload
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Access token has expired.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid access token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


REAUTH_PROOF_EXPIRE_SECONDS = 300
REAUTH_HANDOFF_EXPIRE_SECONDS = 120
REAUTH_ALLOWED_PURPOSES = frozenset({"set_password", "link_identity", "unlink_identity"})
REAUTH_ALLOWED_ASSURANCES = frozenset(
    {
        "password_verified",
        "google_fresh_reauth",
        "google_session_reauth",
        "github_session_reauth",
    }
)
REAUTH_OPERATION_ASSURANCE_POLICY: dict[str, frozenset[str]] = {
    "set_password": frozenset(
        {"password_verified", "google_fresh_reauth", "google_session_reauth"}
    ),
    "link_identity": frozenset(
        {"password_verified", "google_fresh_reauth", "google_session_reauth"}
    ),
    "unlink_identity": frozenset(
        {"password_verified", "google_fresh_reauth", "google_session_reauth"}
    ),
}


def create_reauth_handoff_token(
    *,
    user_id: UUID,
    session_family: UUID,
    purpose: str,
    target: str | None,
    assurance_level: str,
    security_version: int,
    auth_verified_at: int | None = None,
    settings: Settings | None = None,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a short-lived, single-use HttpOnly handoff token from OAuth reauth callback."""
    if purpose not in REAUTH_ALLOWED_PURPOSES:
        raise ValueError(f"Unsupported reauthentication purpose: {purpose}")
    if assurance_level not in REAUTH_ALLOWED_ASSURANCES:
        raise ValueError(f"Unsupported reauthentication assurance level: {assurance_level}")

    app_settings = settings or get_settings()
    ttl_seconds = (
        min(int(expires_delta.total_seconds()), REAUTH_HANDOFF_EXPIRE_SECONDS)
        if expires_delta is not None
        else REAUTH_HANDOFF_EXPIRE_SECONDS
    )
    now = datetime.now(UTC)
    expire = now + timedelta(seconds=ttl_seconds)

    payload: dict[str, Any] = {
        "type": "reauth_handoff",
        "sub": str(user_id),
        "sid": str(session_family),
        "purpose": purpose,
        "target": target,
        "assurance": assurance_level,
        "sv": security_version,
        "auth_verified_at": auth_verified_at
        if auth_verified_at is not None
        else int(now.timestamp()),
        "jti": str(uuid4()),
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "iss": "codeatlas",
    }
    return jwt.encode(
        payload,
        app_settings.jwt_secret_key,
        algorithm=app_settings.jwt_algorithm,
    )


def decode_reauth_handoff_token(
    token: str,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Decode and validate an OAuth reauthentication handoff token."""
    app_settings = settings or get_settings()
    try:
        payload = _decode_jwt(
            token,
            settings=app_settings,
            required_claims=[
                "sub",
                "sid",
                "purpose",
                "assurance",
                "sv",
                "jti",
                "exp",
                "iat",
                "iss",
            ],
        )
        if payload.get("type") != "reauth_handoff":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid reauthentication handoff token type.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        if payload.get("purpose") not in REAUTH_ALLOWED_PURPOSES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Unsupported reauthentication purpose.",
            )
        return payload
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Reauthentication handoff has expired.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid reauthentication handoff token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def create_reauth_proof(
    *,
    user_id: UUID,
    session_family: UUID,
    purpose: str,
    target: str | None,
    assurance_level: str,
    security_version: int,
    settings: Settings | None = None,
    expires_delta: timedelta | None = None,
) -> tuple[str, int]:
    """
    Create a short-lived (max 5 min), operation-bound, session-bound, single-use
    reauthentication proof JWT.
    """
    if purpose not in REAUTH_ALLOWED_PURPOSES:
        raise ValueError(f"Unsupported reauthentication purpose: {purpose}")
    if assurance_level not in REAUTH_ALLOWED_ASSURANCES:
        raise ValueError(f"Unsupported reauthentication assurance level: {assurance_level}")

    app_settings = settings or get_settings()
    ttl_seconds = (
        min(int(expires_delta.total_seconds()), REAUTH_PROOF_EXPIRE_SECONDS)
        if expires_delta is not None
        else REAUTH_PROOF_EXPIRE_SECONDS
    )
    now = datetime.now(UTC)
    expire = now + timedelta(seconds=ttl_seconds)

    payload: dict[str, Any] = {
        "type": "reauth",
        "sub": str(user_id),
        "sid": str(session_family),
        "purpose": purpose,
        "target": target,
        "assurance": assurance_level,
        "sv": security_version,
        "jti": str(uuid4()),
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "iss": "codeatlas",
    }
    token = jwt.encode(
        payload,
        app_settings.jwt_secret_key,
        algorithm=app_settings.jwt_algorithm,
    )
    return token, ttl_seconds


def decode_reauth_proof(
    token: str,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Decode and validate a reauthentication proof JWT (signature, type, issuer, claims)."""
    app_settings = settings or get_settings()
    try:
        payload = _decode_jwt(
            token,
            settings=app_settings,
            required_claims=[
                "sub",
                "sid",
                "purpose",
                "assurance",
                "sv",
                "jti",
                "exp",
                "iat",
                "iss",
            ],
        )
        if payload.get("type") != "reauth":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid reauthentication proof type.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        if payload.get("purpose") not in REAUTH_ALLOWED_PURPOSES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Unsupported reauthentication proof purpose.",
            )
        return payload
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Reauthentication proof has expired.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid reauthentication proof.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

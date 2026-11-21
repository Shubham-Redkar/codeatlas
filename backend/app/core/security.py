import base64
import hashlib
import re
import secrets
import threading
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import HTTPException, status

from .config import Settings, get_settings

# Argon2id password hasher with recommended parameters
_PASSWORD_HASHER = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
)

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
    return _PASSWORD_HASHER.hash(password)


def verify_password(plain_password: str, hashed_password: str | None) -> bool:
    """Verify a password against an Argon2id hash. Safely rejects passwordless OAuth accounts."""
    if not hashed_password:
        return False
    try:
        return _PASSWORD_HASHER.verify(hashed_password, plain_password)
    except (VerifyMismatchError, Exception):
        return False


def generate_pkce_pair() -> tuple[str, str]:
    """Generate PKCE code_verifier (64-byte URL-safe string) and S256 code_challenge."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return verifier, challenge


_CONSUMED_OAUTH_STATES: dict[str, int] = {}
_CONSUMED_OAUTH_LOCK = threading.Lock()


def consume_oauth_state(jti: str, expire_ts: int) -> bool:
    """
    Mark an OAuth flow state token as consumed.
    Returns True if successfully consumed for the first time, False if replayed.
    Cleans up expired tokens beyond their validity window.
    """
    now = int(datetime.now(UTC).timestamp())
    with _CONSUMED_OAUTH_LOCK:
        # Prune expired tokens
        expired_keys = [k for k, exp in _CONSUMED_OAUTH_STATES.items() if exp < now]
        for k in expired_keys:
            del _CONSUMED_OAUTH_STATES[k]

        if jti in _CONSUMED_OAUTH_STATES:
            return False

        _CONSUMED_OAUTH_STATES[jti] = expire_ts
        return True


def create_oauth_state_token(
    state: str,
    code_verifier: str,
    nonce: str,
    settings: Settings | None = None,
) -> str:
    """Create a short-lived signed state token for OAuth authorization code flow with PKCE."""
    app_settings = settings or get_settings()
    now = datetime.now(UTC)
    expire = now + timedelta(minutes=10)
    payload = {
        "jti": str(uuid4()),
        "state": state,
        "code_verifier": code_verifier,
        "nonce": nonce,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "iss": "codeatlas",
        "type": "oauth_flow",
    }
    return jwt.encode(
        payload,
        app_settings.jwt_secret_key,
        algorithm=app_settings.jwt_algorithm,
    )


def decode_oauth_state_token(
    token: str,
    settings: Settings | None = None,
) -> dict[str, str | int]:
    """Decode and validate a temporary OAuth state token."""
    app_settings = settings or get_settings()
    try:
        payload = jwt.decode(
            token,
            app_settings.jwt_secret_key,
            algorithms=[app_settings.jwt_algorithm],
            issuer="codeatlas",
            options={"require": ["jti", "state", "code_verifier", "nonce", "exp", "iat", "iss"]},
        )
        if payload.get("type") != "oauth_flow":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid OAuth state type.",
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
) -> str:
    """Create a short-lived signed JWT access token."""
    app_settings = settings or get_settings()
    now = datetime.now(UTC)
    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + timedelta(minutes=app_settings.jwt_access_token_expire_minutes)

    payload = {
        "sub": str(user_id),
        "email": email,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "iss": "codeatlas",
        "type": "access",
    }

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
        payload = jwt.decode(
            token,
            app_settings.jwt_secret_key,
            algorithms=[app_settings.jwt_algorithm],
            issuer="codeatlas",
            options={"require": ["sub", "exp", "iat", "iss"]},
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

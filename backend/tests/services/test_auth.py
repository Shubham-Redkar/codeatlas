from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import jwt
import pytest
from fastapi import HTTPException, status

from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_secure_random_token,
    hash_password,
    hash_token,
    validate_password_strength,
    verify_password,
)
from app.database.models import RefreshTokenSession, User
from app.schemas.auth import UserLoginRequest, UserRegisterRequest
from app.services.auth import (
    authenticate_user,
    logout_user_session,
    refresh_user_session,
    register_user,
)


def test_password_strength_validation() -> None:
    # Valid passwords
    validate_password_strength("ValidPass123!")
    validate_password_strength("abc123XYZ")

    # Too short (< 8 chars)
    with pytest.raises(HTTPException) as exc:
        validate_password_strength("Short1")
    assert exc.value.status_code == status.HTTP_400_BAD_REQUEST
    assert "at least 8" in exc.value.detail

    # Missing digit
    with pytest.raises(HTTPException) as exc:
        validate_password_strength("NoDigitsHere!")
    assert exc.value.status_code == status.HTTP_400_BAD_REQUEST
    assert "at least one digit" in exc.value.detail

    # Missing letter
    with pytest.raises(HTTPException) as exc:
        validate_password_strength("1234567890!")
    assert exc.value.status_code == status.HTTP_400_BAD_REQUEST
    assert "at least one letter" in exc.value.detail


def test_argon2id_hashing_and_verification() -> None:
    password = "SuperSecretPassword123!"
    hashed = hash_password(password)

    assert hashed != password
    assert hashed.startswith("$argon2id$")
    assert verify_password(password, hashed) is True
    assert verify_password("WrongPassword123!", hashed) is False
    assert verify_password("", hashed) is False


def test_token_generation_and_hashing() -> None:
    token1 = generate_secure_random_token()
    token2 = generate_secure_random_token()

    assert token1 != token2
    assert len(token1) >= 48

    hash1 = hash_token(token1)
    hash2 = hash_token(token2)

    assert len(hash1) == 64
    assert hash1 != hash2
    assert hash1 == hash_token(token1)


def test_jwt_access_token_creation_and_decoding() -> None:
    user_id = uuid4()
    email = "developer@codeatlas.dev"
    test_settings = get_settings().model_copy(
        update={
            "jwt_secret_key": "a-very-long-and-secure-test-secret-key-32-chars",
            "jwt_algorithm": "HS256",
            "jwt_access_token_expire_minutes": 15,
        }
    )

    token = create_access_token(user_id=user_id, email=email, settings=test_settings)
    payload = decode_access_token(token, settings=test_settings)

    assert payload["sub"] == str(user_id)
    assert payload["email"] == email
    assert payload["iss"] == "codeatlas"
    assert payload["type"] == "access"
    assert int(payload["exp"]) > int(payload["iat"])


def test_jwt_access_token_expiration() -> None:
    user_id = uuid4()
    email = "expired@codeatlas.dev"
    test_settings = get_settings().model_copy(
        update={
            "jwt_secret_key": "a-very-long-and-secure-test-secret-key-32-chars",
        }
    )

    # Expired token in the past
    token = create_access_token(
        user_id=user_id,
        email=email,
        settings=test_settings,
        expires_delta=timedelta(seconds=-10),
    )

    with pytest.raises(HTTPException) as exc:
        decode_access_token(token, settings=test_settings)
    assert exc.value.status_code == status.HTTP_401_UNAUTHORIZED
    assert "expired" in exc.value.detail.lower()


def test_jwt_access_token_invalid_signature_or_type() -> None:
    test_settings = get_settings().model_copy(
        update={
            "jwt_secret_key": "a-very-long-and-secure-test-secret-key-32-chars",
        }
    )
    wrong_settings = get_settings().model_copy(
        update={
            "jwt_secret_key": "different-secret-key-also-long-enough-32-chars",
        }
    )

    token = create_access_token(user_id=uuid4(), email="user@codeatlas.dev", settings=test_settings)

    # Wrong secret key
    with pytest.raises(HTTPException) as exc:
        decode_access_token(token, settings=wrong_settings)
    assert exc.value.status_code == status.HTTP_401_UNAUTHORIZED

    # Invalid token type (e.g. type="refresh")
    invalid_payload = {
        "sub": str(uuid4()),
        "email": "user@codeatlas.dev",
        "iat": int(datetime.now(UTC).timestamp()),
        "exp": int((datetime.now(UTC) + timedelta(minutes=15)).timestamp()),
        "iss": "codeatlas",
        "type": "refresh",
    }
    invalid_type_token = jwt.encode(
        invalid_payload,
        test_settings.jwt_secret_key,
        algorithm="HS256",
    )

    with pytest.raises(HTTPException) as exc:
        decode_access_token(invalid_type_token, settings=test_settings)
    assert exc.value.status_code == status.HTTP_401_UNAUTHORIZED
    assert "invalid token type" in exc.value.detail.lower()


@pytest.mark.asyncio
async def test_register_user_duplicate_email() -> None:
    session = AsyncMock()
    existing_user = User(
        id=uuid4(),
        email="existing@codeatlas.dev",
        hashed_password="hash",
        display_name="Existing User",
    )

    mock_execute = MagicMock()
    mock_execute.scalar_one_or_none.return_value = existing_user
    session.execute.return_value = mock_execute

    req = UserRegisterRequest(
        email="existing@codeatlas.dev",
        password="SecurePassword123!",
        display_name="New Attempt",
    )

    with pytest.raises(HTTPException) as exc:
        await register_user(session, req)
    assert exc.value.status_code == status.HTTP_409_CONFLICT


@pytest.mark.asyncio
async def test_authenticate_user_invalid_credentials() -> None:
    session = AsyncMock()
    mock_execute = MagicMock()
    mock_execute.scalar_one_or_none.return_value = None
    session.execute.return_value = mock_execute

    req = UserLoginRequest(
        email="notfound@codeatlas.dev",
        password="Password123!",
    )

    with pytest.raises(HTTPException) as exc:
        await authenticate_user(session, req)
    assert exc.value.status_code == status.HTTP_401_UNAUTHORIZED
    assert "Invalid email or password" in exc.value.detail


@pytest.mark.asyncio
async def test_refresh_user_session_reuse_detection() -> None:
    session = AsyncMock()
    token_family = uuid4()
    revoked_token_record = RefreshTokenSession(
        id=uuid4(),
        user_id=uuid4(),
        token_hash="mockhash",
        token_family=token_family,
        is_revoked=True,  # Already revoked!
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )

    active_user = User(
        id=revoked_token_record.user_id,
        email="reuse@codeatlas.dev",
        hashed_password="hash",
        display_name="Reuse",
        is_active=True,
    )

    with (
        patch("app.services.auth.get_refresh_token_by_hash", return_value=revoked_token_record),
        patch("app.services.auth.get_user_by_id_for_update", return_value=active_user),
        patch(
            "app.services.auth.get_refresh_token_by_id_for_update",
            return_value=revoked_token_record,
        ),
        pytest.raises(HTTPException) as exc,
    ):
        await refresh_user_session(session, "raw-token-that-was-revoked")
    assert exc.value.status_code == status.HTTP_401_UNAUTHORIZED
    assert "token reuse" in exc.value.detail.lower()


@pytest.mark.asyncio
async def test_refresh_user_session_expired() -> None:
    session = AsyncMock()
    token_family = uuid4()
    expired_token_record = RefreshTokenSession(
        id=uuid4(),
        user_id=uuid4(),
        token_hash="mockhash",
        token_family=token_family,
        is_revoked=False,
        expires_at=datetime.now(UTC) - timedelta(seconds=10),  # Expired
    )

    active_user = User(
        id=expired_token_record.user_id,
        email="expired@codeatlas.dev",
        hashed_password="hash",
        display_name="Expired",
        is_active=True,
    )

    with (
        patch("app.services.auth.get_refresh_token_by_hash", return_value=expired_token_record),
        patch("app.services.auth.get_user_by_id_for_update", return_value=active_user),
        patch(
            "app.services.auth.get_refresh_token_by_id_for_update",
            return_value=expired_token_record,
        ),
        pytest.raises(HTTPException) as exc,
    ):
        await refresh_user_session(session, "raw-token-expired")
    assert exc.value.status_code == status.HTTP_401_UNAUTHORIZED
    assert "expired" in exc.value.detail.lower()


@pytest.mark.asyncio
async def test_register_user_success() -> None:
    session = AsyncMock()
    user_id = uuid4()
    req = UserRegisterRequest(
        email="newuser@codeatlas.dev",
        password="SecurePassword123!",
        display_name=" New Developer ",
    )

    created_user = User(
        id=user_id,
        email="newuser@codeatlas.dev",
        hashed_password="hashed_pwd",
        display_name="New Developer",
        is_active=True,
    )

    with (
        patch("app.services.auth.get_user_by_email", return_value=None),
        patch("app.services.auth.create_user", return_value=created_user) as mock_create_user,
        patch("app.services.auth.create_refresh_token") as mock_create_refresh,
    ):
        user, access_token, raw_refresh, expires_in = await register_user(
            session=session,
            request=req,
            user_agent="TestAgent/1.0",
            ip_address="127.0.0.1",
        )

        assert user.id == user_id
        assert user.display_name == "New Developer"
        assert isinstance(access_token, str)
        assert len(access_token) > 20
        assert isinstance(raw_refresh, str)
        assert len(raw_refresh) >= 48
        assert expires_in == 900
        mock_create_user.assert_called_once()
        mock_create_refresh.assert_called_once()


@pytest.mark.asyncio
async def test_authenticate_user_success() -> None:
    session = AsyncMock()
    user_id = uuid4()
    password = "CorrectPassword123!"
    hashed_pwd = hash_password(password)

    user = User(
        id=user_id,
        email="authuser@codeatlas.dev",
        hashed_password=hashed_pwd,
        display_name="Auth User",
        is_active=True,
    )

    req = UserLoginRequest(
        email="authuser@codeatlas.dev",
        password=password,
    )

    with (
        patch("app.services.auth.get_user_by_email", return_value=user),
        patch("app.services.auth.create_refresh_token") as mock_create_refresh,
    ):
        auth_user, access_token, raw_refresh, expires_in = await authenticate_user(
            session=session,
            request=req,
            user_agent="Agent",
            ip_address="192.168.1.1",
        )

        assert auth_user.id == user_id
        assert isinstance(access_token, str)
        assert isinstance(raw_refresh, str)
        assert expires_in == 900
        mock_create_refresh.assert_called_once()


@pytest.mark.asyncio
async def test_authenticate_user_inactive_account() -> None:
    session = AsyncMock()
    password = "CorrectPassword123!"
    hashed_pwd = hash_password(password)

    user = User(
        id=uuid4(),
        email="inactive@codeatlas.dev",
        hashed_password=hashed_pwd,
        display_name="Inactive User",
        is_active=False,
    )

    req = UserLoginRequest(
        email="inactive@codeatlas.dev",
        password=password,
    )

    with patch("app.services.auth.get_user_by_email", return_value=user):
        with pytest.raises(HTTPException) as exc:
            await authenticate_user(session, req)
        assert exc.value.status_code == status.HTTP_403_FORBIDDEN
        assert "inactive" in exc.value.detail.lower()


@pytest.mark.asyncio
async def test_refresh_user_session_success() -> None:
    session = AsyncMock()
    user_id = uuid4()
    family_id = uuid4()
    stored_token = RefreshTokenSession(
        id=uuid4(),
        user_id=user_id,
        token_hash="mockhash",
        token_family=family_id,
        is_revoked=False,
        expires_at=datetime(2035, 1, 1),  # Naive datetime to test line 194
    )
    user = User(
        id=user_id,
        email="valid@codeatlas.dev",
        hashed_password="hash",
        display_name="Valid",
        is_active=True,
    )

    with (
        patch("app.services.auth.get_refresh_token_by_hash", return_value=stored_token),
        patch("app.services.auth.get_user_by_id_for_update", return_value=user),
        patch("app.services.auth.get_refresh_token_by_id_for_update", return_value=stored_token),
        patch("app.services.auth.revoke_refresh_token") as mock_revoke,
        patch("app.services.auth.create_refresh_token") as mock_create_token,
    ):
        ret_user, new_access, new_refresh, exp = await refresh_user_session(
            session=session,
            raw_refresh_token="valid-token",
        )

        assert ret_user.id == user_id
        assert isinstance(new_access, str)
        assert isinstance(new_refresh, str)
        assert exp == 900
        mock_revoke.assert_called_once_with(session, stored_token.id)
        mock_create_token.assert_called_once()


@pytest.mark.asyncio
async def test_refresh_user_session_token_not_found() -> None:
    session = AsyncMock()

    with patch("app.services.auth.get_refresh_token_by_hash", return_value=None):
        with pytest.raises(HTTPException) as exc:
            await refresh_user_session(session, "nonexistent-token")
        assert exc.value.status_code == status.HTTP_401_UNAUTHORIZED
        assert "Invalid refresh token" in exc.value.detail


@pytest.mark.asyncio
async def test_refresh_user_session_user_inactive_or_missing() -> None:
    session = AsyncMock()
    user_id = uuid4()
    stored_token = RefreshTokenSession(
        id=uuid4(),
        user_id=user_id,
        token_hash="mockhash",
        token_family=uuid4(),
        is_revoked=False,
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )

    with (
        patch("app.services.auth.get_refresh_token_by_hash", return_value=stored_token),
        patch("app.services.auth.get_user_by_id_for_update", return_value=None),
    ):
        with pytest.raises(HTTPException) as exc:
            await refresh_user_session(session, "token-for-missing-user")
        assert exc.value.status_code == status.HTTP_401_UNAUTHORIZED
        assert "inactive or not found" in exc.value.detail


@pytest.mark.asyncio
async def test_logout_user_session() -> None:
    session = AsyncMock()
    token_id = uuid4()
    stored_token = RefreshTokenSession(
        id=token_id,
        user_id=uuid4(),
        token_hash="hash",
        token_family=uuid4(),
        is_revoked=False,
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )

    # 1. Successful logout revokes token
    with (
        patch("app.services.auth.get_refresh_token_by_hash", return_value=stored_token),
        patch("app.services.auth.revoke_refresh_token") as mock_revoke,
    ):
        await logout_user_session(session, "raw_token")
        mock_revoke.assert_called_once_with(session, token_id)

    # 2. None or empty token returns immediately without DB calls
    with patch("app.services.auth.get_refresh_token_by_hash") as mock_get:
        await logout_user_session(session, None)
        await logout_user_session(session, "")
        mock_get.assert_not_called()

    # 3. Already revoked token does not re-revoke
    stored_token.is_revoked = True
    with (
        patch("app.services.auth.get_refresh_token_by_hash", return_value=stored_token),
        patch("app.services.auth.revoke_refresh_token") as mock_revoke,
    ):
        await logout_user_session(session, "raw_token")
        mock_revoke.assert_not_called()


def test_validate_google_id_token_missing_client_id() -> None:
    from app.core.config import Settings
    from app.services.auth import validate_google_id_token

    settings = Settings(
        app_name="Test",
        environment="testing",
        log_level="INFO",
        database_url="postgresql+asyncpg://codeatlas:codeatlas@localhost:5432/codeatlas_test",
        ollama_base_url="http://localhost:11434",
        ollama_embedding_model="test-embed",
        ollama_llm_model="test-llm",
        google_client_id=None,
    )
    with pytest.raises(HTTPException) as exc:
        validate_google_id_token("fake-token", "nonce-123", settings=settings)
    assert exc.value.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR


def test_validate_google_id_token_validation_rules() -> None:
    from app.core.config import Settings
    from app.services.auth import validate_google_id_token

    settings = Settings(
        app_name="Test",
        environment="testing",
        log_level="INFO",
        database_url="postgresql+asyncpg://codeatlas:codeatlas@localhost:5432/codeatlas_test",
        ollama_base_url="http://localhost:11434",
        ollama_embedding_model="test-embed",
        ollama_llm_model="test-llm",
        google_client_id="test-client-id.apps.googleusercontent.com",
    )

    mock_key = MagicMock()
    mock_key.key = "test-public-key"
    mock_jwks = MagicMock()
    mock_jwks.get_signing_key_from_jwt.return_value = mock_key

    # 1. Invalid signature / PyJWTError
    with patch("jwt.decode", side_effect=jwt.PyJWTError("bad sig")):
        with pytest.raises(HTTPException) as exc:
            validate_google_id_token(
                "bad-token", "nonce-1", settings=settings, jwks_client=mock_jwks
            )
        assert exc.value.status_code == status.HTTP_401_UNAUTHORIZED
        assert "Invalid Google ID token" in exc.value.detail

    # 2. Issuer mismatch
    with patch(
        "jwt.decode",
        return_value={
            "iss": "https://evil.com",
            "nonce": "nonce-1",
            "sub": "1",
            "email": "a@b.com",
            "email_verified": True,
        },
    ):
        with pytest.raises(HTTPException) as exc:
            validate_google_id_token("token", "nonce-1", settings=settings, jwks_client=mock_jwks)
        assert exc.value.status_code == status.HTTP_401_UNAUTHORIZED
        assert "Invalid Google ID token issuer" in exc.value.detail

    # 3. Nonce mismatch
    with patch(
        "jwt.decode",
        return_value={
            "iss": "https://accounts.google.com",
            "nonce": "wrong-nonce",
            "sub": "1",
            "email": "a@b.com",
            "email_verified": True,
        },
    ):
        with pytest.raises(HTTPException) as exc:
            validate_google_id_token(
                "token", "expected-nonce", settings=settings, jwks_client=mock_jwks
            )
        assert exc.value.status_code == status.HTTP_400_BAD_REQUEST
        assert "mismatched OAuth nonce" in exc.value.detail

    # 4. Missing sub or email
    with patch(
        "jwt.decode",
        return_value={
            "iss": "https://accounts.google.com",
            "nonce": "nonce-ok",
            "sub": "",
            "email": "a@b.com",
            "email_verified": True,
        },
    ):
        with pytest.raises(HTTPException) as exc:
            validate_google_id_token("token", "nonce-ok", settings=settings, jwks_client=mock_jwks)
        assert exc.value.status_code == status.HTTP_400_BAD_REQUEST
        assert "missing required subject or email" in exc.value.detail

    # 5. Unverified email
    with patch(
        "jwt.decode",
        return_value={
            "iss": "https://accounts.google.com",
            "nonce": "nonce-ok",
            "sub": "123",
            "email": "a@b.com",
            "email_verified": False,
        },
    ):
        with pytest.raises(HTTPException) as exc:
            validate_google_id_token("token", "nonce-ok", settings=settings, jwks_client=mock_jwks)
        assert exc.value.status_code == status.HTTP_400_BAD_REQUEST
        assert "Google email address is not verified" in exc.value.detail

    # 6. Valid token success
    valid_payload = {
        "iss": "https://accounts.google.com",
        "aud": settings.google_client_id,
        "nonce": "nonce-ok",
        "sub": "google-sub-valid",
        "email": "verified@gmail.com",
        "email_verified": True,
        "name": "Verified User",
    }
    with patch("jwt.decode", return_value=valid_payload):
        payload = validate_google_id_token(
            "token", "nonce-ok", settings=settings, jwks_client=mock_jwks
        )
        assert payload["sub"] == "google-sub-valid"
        assert payload["email"] == "verified@gmail.com"


@pytest.mark.asyncio
async def test_handle_google_oauth_callback_account_collision_raises_409() -> None:
    """Security verification: Google OAuth rejects auto-linking when verified email matches."""
    from unittest.mock import AsyncMock, patch
    from uuid import uuid4

    from app.core.config import Settings
    from app.database.models import User
    from app.services.auth import handle_google_oauth_callback

    mock_session = AsyncMock()
    mock_session.add = MagicMock()

    settings = Settings(
        app_name="Test",
        environment="testing",
        log_level="INFO",
        database_url="postgresql+asyncpg://codeatlas:codeatlas@localhost:5432/codeatlas_test",
        ollama_base_url="http://localhost:11434",
        ollama_embedding_model="test-embed",
        ollama_llm_model="test-llm",
        jwt_secret_key="secret-key-32-chars-minimum-length-req",
        google_client_id="test-google-client-id",
    )

    mock_payload = {
        "sub": "google-sub-collision",
        "email": "collision-google@example.com",
        "email_verified": True,
        "name": "Collision Google",
    }

    existing_user = User(
        id=uuid4(),
        email="collision-google@example.com",
        hashed_password="some_argon2_hash",
        display_name="Existing User",
        is_active=True,
        is_verified=True,
    )

    with (
        patch("app.services.auth.validate_google_id_token", return_value=mock_payload),
        patch("app.services.auth.get_user_identity_by_provider", return_value=None),
        patch("app.services.auth.get_user_by_email", return_value=existing_user),
    ):
        with pytest.raises(HTTPException) as exc_info:
            await handle_google_oauth_callback(
                session=mock_session,
                id_token="fake-id-token",
                expected_nonce="expected-nonce",
                settings=settings,
            )
        assert exc_info.value.status_code == 409
        assert "An account with this email address already exists" in exc_info.value.detail

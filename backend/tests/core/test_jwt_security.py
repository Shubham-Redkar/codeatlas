from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import jwt
import pytest
from fastapi import HTTPException

from app.core.config import Settings, get_settings
from app.core.security import (
    create_access_token,
    create_oauth_state_token,
    create_reauth_handoff_token,
    create_reauth_proof,
    decode_access_token,
    decode_oauth_state_token,
    decode_reauth_handoff_token,
    decode_reauth_proof,
)


def _base_payload(kind: str, now: datetime) -> dict[str, Any]:
    iat = int(now.timestamp())
    exp = int((now + timedelta(minutes=5)).timestamp())
    if kind == "oauth_state":
        return {
            "type": "oauth_flow",
            "intent": "login",
            "jti": str(uuid4()),
            "state": "state-123",
            "code_verifier": "verifier-123",
            "nonce": "nonce-123",
            "iat": iat,
            "exp": exp,
            "iss": "codeatlas",
        }
    if kind == "access":
        return {
            "type": "access",
            "sub": str(uuid4()),
            "email": "user@example.com",
            "sid": str(uuid4()),
            "sv": 1,
            "iat": iat,
            "exp": exp,
            "iss": "codeatlas",
        }
    if kind == "reauth_handoff":
        return {
            "type": "reauth_handoff",
            "sub": str(uuid4()),
            "sid": str(uuid4()),
            "purpose": "link_identity",
            "target": "github",
            "assurance": "password_verified",
            "sv": 1,
            "jti": str(uuid4()),
            "iat": iat,
            "exp": exp,
            "iss": "codeatlas",
        }
    return {
        "type": "reauth",
        "sub": str(uuid4()),
        "sid": str(uuid4()),
        "purpose": "unlink_identity",
        "target": "github",
        "assurance": "password_verified",
        "sv": 1,
        "jti": str(uuid4()),
        "iat": iat,
        "exp": exp,
        "iss": "codeatlas",
    }


def _decode_for_kind(kind: str, token: str, settings: Settings) -> dict[str, Any]:
    if kind == "oauth_state":
        return decode_oauth_state_token(token, settings=settings)
    if kind == "access":
        return decode_access_token(token, settings=settings)
    if kind == "reauth_handoff":
        return decode_reauth_handoff_token(token, settings=settings)
    return decode_reauth_proof(token, settings=settings)


def _expected_error_status(kind: str) -> int:
    return 400 if kind == "oauth_state" else 401


@pytest.mark.parametrize("kind", ["oauth_state", "access", "reauth_handoff", "reauth_proof"])
def test_jwt_decoders_accept_valid_tokens_from_creators(kind: str) -> None:
    settings = get_settings()
    if kind == "oauth_state":
        token = create_oauth_state_token(
            state="s1", code_verifier="v1", nonce="n1", settings=settings
        )
    elif kind == "access":
        token = create_access_token(
            uuid4(), "u@example.com", settings=settings, session_family=uuid4(), security_version=1
        )
    elif kind == "reauth_handoff":
        token = create_reauth_handoff_token(
            user_id=uuid4(),
            session_family=uuid4(),
            purpose="link_identity",
            target="github",
            assurance_level="google_fresh_reauth",
            security_version=1,
            settings=settings,
        )
    else:
        token, _ = create_reauth_proof(
            user_id=uuid4(),
            session_family=uuid4(),
            purpose="unlink_identity",
            target="github",
            assurance_level="password_verified",
            security_version=1,
            settings=settings,
        )

    payload = _decode_for_kind(kind, token, settings)
    assert payload["iss"] == "codeatlas"


@pytest.mark.parametrize("kind", ["oauth_state", "access", "reauth_handoff", "reauth_proof"])
def test_jwt_decoders_allow_small_future_iat_within_30s(kind: str) -> None:
    settings = get_settings()
    now = datetime.now(UTC)
    payload = _base_payload(kind, now)
    payload["iat"] = int((now + timedelta(seconds=15)).timestamp())
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)

    decoded = _decode_for_kind(kind, token, settings)
    assert decoded["iat"] == payload["iat"]


@pytest.mark.parametrize("kind", ["oauth_state", "access", "reauth_handoff", "reauth_proof"])
def test_jwt_decoders_reject_future_iat_beyond_30s(kind: str) -> None:
    settings = get_settings()
    now = datetime.now(UTC)
    payload = _base_payload(kind, now)
    payload["iat"] = int((now + timedelta(seconds=45)).timestamp())
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)

    with pytest.raises(HTTPException) as exc_info:
        _decode_for_kind(kind, token, settings)
    assert exc_info.value.status_code == _expected_error_status(kind)


@pytest.mark.parametrize("kind", ["oauth_state", "access", "reauth_handoff", "reauth_proof"])
def test_jwt_decoders_strictly_reject_small_expiration(kind: str) -> None:
    settings = get_settings()
    now = datetime.now(UTC)
    payload = _base_payload(kind, now)
    payload["iat"] = int((now - timedelta(seconds=60)).timestamp())
    payload["exp"] = int((now - timedelta(seconds=2)).timestamp())
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)

    with pytest.raises(HTTPException) as exc_info:
        _decode_for_kind(kind, token, settings)
    assert exc_info.value.status_code == _expected_error_status(kind)


@pytest.mark.parametrize("kind", ["oauth_state", "access", "reauth_handoff", "reauth_proof"])
def test_jwt_decoders_reject_invalid_signature_and_algorithm(kind: str) -> None:
    settings = get_settings()
    payload = _base_payload(kind, datetime.now(UTC))

    bad_sig_token = jwt.encode(
        payload, "wrong-secret-key-at-least-32-bytes-long", algorithm=settings.jwt_algorithm
    )
    with pytest.raises(HTTPException) as exc_sig:
        _decode_for_kind(kind, bad_sig_token, settings)
    assert exc_sig.value.status_code == _expected_error_status(kind)

    bad_alg_token = jwt.encode(payload, settings.jwt_secret_key, algorithm="HS384")
    with pytest.raises(HTTPException) as exc_alg:
        _decode_for_kind(kind, bad_alg_token, settings)
    assert exc_alg.value.status_code == _expected_error_status(kind)

    none_alg_token = jwt.encode(payload, key="", algorithm="none")
    with pytest.raises(HTTPException) as exc_none:
        _decode_for_kind(kind, none_alg_token, settings)
    assert exc_none.value.status_code == _expected_error_status(kind)


@pytest.mark.parametrize("kind", ["oauth_state", "access", "reauth_handoff", "reauth_proof"])
def test_jwt_decoders_reject_invalid_issuer_and_unexpected_audience(kind: str) -> None:
    settings = get_settings()

    bad_iss = _base_payload(kind, datetime.now(UTC))
    bad_iss["iss"] = "evil-issuer"
    bad_iss_token = jwt.encode(bad_iss, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    with pytest.raises(HTTPException) as exc_iss:
        _decode_for_kind(kind, bad_iss_token, settings)
    assert exc_iss.value.status_code == _expected_error_status(kind)

    bad_aud = _base_payload(kind, datetime.now(UTC))
    bad_aud["aud"] = "unexpected-audience"
    bad_aud_token = jwt.encode(bad_aud, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    with pytest.raises(HTTPException) as exc_aud:
        _decode_for_kind(kind, bad_aud_token, settings)
    assert exc_aud.value.status_code == _expected_error_status(kind)


@pytest.mark.parametrize("kind", ["oauth_state", "access", "reauth_handoff", "reauth_proof"])
@pytest.mark.parametrize("bad_iat", ["not-a-number", True, None])
def test_jwt_decoders_reject_missing_or_malformed_iat_and_missing_required_claims(
    kind: str, bad_iat: Any
) -> None:
    settings = get_settings()

    malformed = _base_payload(kind, datetime.now(UTC))
    if bad_iat is None:
        del malformed["iat"]
    else:
        malformed["iat"] = bad_iat
    malformed_token = jwt.encode(
        malformed, settings.jwt_secret_key, algorithm=settings.jwt_algorithm
    )
    with pytest.raises(HTTPException) as exc_iat:
        _decode_for_kind(kind, malformed_token, settings)
    assert exc_iat.value.status_code == _expected_error_status(kind)

    missing_required = _base_payload(kind, datetime.now(UTC))
    required_key = "jti" if kind == "oauth_state" else "sub"
    del missing_required[required_key]
    missing_token = jwt.encode(
        missing_required, settings.jwt_secret_key, algorithm=settings.jwt_algorithm
    )
    with pytest.raises(HTTPException) as exc_req:
        _decode_for_kind(kind, missing_token, settings)
    assert exc_req.value.status_code == _expected_error_status(kind)


def test_jwt_decoders_reject_cross_type_token_confusion() -> None:
    settings = get_settings()
    access_token = create_access_token(
        uuid4(), "u@example.com", settings=settings, session_family=uuid4(), security_version=1
    )

    with pytest.raises(HTTPException) as exc_oauth:
        decode_oauth_state_token(access_token, settings=settings)
    assert exc_oauth.value.status_code == 400

    with pytest.raises(HTTPException) as exc_handoff:
        decode_reauth_handoff_token(access_token, settings=settings)
    assert exc_handoff.value.status_code == 401

    with pytest.raises(HTTPException) as exc_proof:
        decode_reauth_proof(access_token, settings=settings)
    assert exc_proof.value.status_code == 401

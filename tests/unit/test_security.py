"""Unit tests for passwords, tokens and settings validation."""

import time

import jwt
import pytest
from werkzeug.security import check_password_hash

from app.core.config import Settings, settings
from app.core.errors import ApiError
from app.core.security import (
    bearer_token,
    create_access_token,
    decode_token,
    hash_password,
    verify_credentials,
)


def error_of(call, *args):
    """Run a function that must fail and return its ApiError."""
    with pytest.raises(ApiError) as caught:
        call(*args)
    return caught.value


def test_password_is_hashed_and_salted():
    first = hash_password("secret")
    second = hash_password("secret")
    assert first != "secret"
    assert first != second
    assert check_password_hash(first, "secret")


def test_verify_credentials(credentials):
    assert verify_credentials(credentials["username"], credentials["password"])
    assert not verify_credentials(credentials["username"], "wrong")
    assert not verify_credentials("nobody", credentials["password"])


def test_token_round_trip():
    token, lifetime = create_access_token("tester")
    assert lifetime == settings.jwt_expire_minutes * 60
    assert decode_token(token)["sub"] == "tester"


def test_tampered_token_is_rejected():
    token, _ = create_access_token("tester")
    tampered = token[:-2] + ("aa" if token[-2:] != "aa" else "bb")
    error = error_of(decode_token, tampered)
    assert (error.status, error.code) == (401, "invalid_token")


def test_token_signed_with_another_secret_is_rejected():
    forged = jwt.encode({"sub": "x", "exp": int(time.time()) + 60}, "z" * 64, algorithm="HS256")
    assert error_of(decode_token, forged).code == "invalid_token"


def test_token_without_expiry_is_rejected():
    token = jwt.encode({"sub": "x"}, settings.jwt_secret, algorithm="HS256")
    assert error_of(decode_token, token).code == "invalid_token"


def test_expired_token_is_rejected(monkeypatch):
    monkeypatch.setattr(settings, "jwt_expire_minutes", -1)
    token, _ = create_access_token("tester")
    error = error_of(decode_token, token)
    assert (error.status, error.code) == (401, "token_expired")


@pytest.mark.parametrize(
    "header,expected",
    [
        (None, None),
        ("", None),
        ("Basic abc", None),
        ("Bearer", None),
        ("Bearer   ", None),
        ("Bearer abc", "abc"),
        ("bearer abc", "abc"),
    ],
)
def test_bearer_token_parsing(header, expected):
    assert bearer_token(header) == expected


def test_settings_require_a_password_hash(monkeypatch):
    monkeypatch.setenv("AUTH_PASSWORD_HASH", "")
    with pytest.raises(RuntimeError, match="AUTH_PASSWORD_HASH"):
        Settings().validate()


def test_settings_require_a_long_jwt_secret(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "short")
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        Settings().validate()
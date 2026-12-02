"""Password hashing and JWT creation and verification."""

import time

import jwt
from werkzeug.security import check_password_hash, generate_password_hash

from app.core.config import settings
from app.core.errors import ApiError


def hash_password(password):
    """Return a salted hash of the password."""
    return generate_password_hash(password)


def verify_credentials(username, password):
    """Return True when the credentials match the configured user."""
    username_ok = username == settings.auth_username
    password_ok = check_password_hash(settings.auth_password_hash, password)
    return username_ok and password_ok


def create_access_token(username):
    """Create a signed token for the user and return it with its lifetime."""
    now = int(time.time())
    lifetime = settings.jwt_expire_minutes * 60
    payload = {"sub": username, "iat": now, "exp": now + lifetime}
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return token, lifetime


def decode_token(token):
    """Return the token payload or raise a 401 error."""
    try:
        return jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["exp", "sub"]},
        )
    except jwt.ExpiredSignatureError:
        raise ApiError(401, "token_expired", "The access token has expired") from None
    except jwt.InvalidTokenError:
        raise ApiError(401, "invalid_token", "The access token is invalid") from None


def bearer_token(header):
    """Extract the token from an Authorization header, or return None."""
    if not header:
        return None
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()
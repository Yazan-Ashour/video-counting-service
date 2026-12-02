"""Per-user rate limiting backed by Redis."""

from flask import request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

from app.core.config import settings
from app.core.errors import ApiError
from app.core.security import bearer_token, decode_token


def rate_limit_key():
    """Identify the caller by token subject, or by IP address before login."""
    token = bearer_token(request.headers.get("Authorization"))
    if token:
        try:
            return f"user:{decode_token(token)['sub']}"
        except ApiError:
            pass
    return f"ip:{get_remote_address()}"


limiter = Limiter(
    key_func=rate_limit_key,
    storage_uri=settings.rate_limit_storage_uri,
    default_limits=[settings.rate_limit_default],
    headers_enabled=True,
)
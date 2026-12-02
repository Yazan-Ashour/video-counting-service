"""Token endpoint."""

from flask import Blueprint, g, jsonify, request

from app.core.config import settings
from app.core.errors import ApiError
from app.core.rate_limit import limiter
from app.core.security import create_access_token, verify_credentials

auth_bp = Blueprint("auth", __name__)


def read_credentials():
    """Read username and password from a JSON body or form fields."""
    source = request.get_json(silent=True)
    if not isinstance(source, dict):
        source = request.form
    username = source.get("username")
    password = source.get("password")
    if not isinstance(username, str) or not isinstance(password, str):
        raise ApiError(422, "invalid_credentials_format", "username and password are required")
    return username, password


@auth_bp.post("/auth/token")
@limiter.limit(lambda: settings.rate_limit_login)
def issue_token():
    """Exchange valid credentials for a bearer token."""
    username, password = read_credentials()
    if not verify_credentials(username, password):
        raise ApiError(401, "invalid_credentials", "Incorrect username or password")
    g.user = username
    token, lifetime = create_access_token(username)
    return jsonify({"access_token": token, "token_type": "bearer", "expires_in": lifetime})
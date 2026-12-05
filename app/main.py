"""Application factory and WSGI entry point."""

from flask import Flask, g, request

from app.api.auth import auth_bp
from app.api.errors import register_error_handlers
from app.api.health import health_bp
from app.api.routes import api_v1
from app.core.config import settings
from app.core.errors import ApiError
from app.core.rate_limit import limiter
from app.core.security import bearer_token, decode_token
from app.api.middleware import register_request_logging
from app.core.logging import configure_logging
from app.api.docs import spec_bp, swagger_bp


def require_token():
    """Reject requests without a valid bearer token and remember the user."""
    token = bearer_token(request.headers.get("Authorization"))
    if token is None:
        raise ApiError(401, "missing_token", "A bearer token is required")
    g.user = decode_token(token)["sub"]


def create_app():
    """Build and configure the Flask application."""
    settings.validate()
    configure_logging()
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = settings.max_upload_mb * 1024 * 1024
    register_error_handlers(app)
    register_request_logging(app)
    limiter.init_app(app)
    api_v1.before_request(require_token)
    app.register_blueprint(health_bp)
    app.register_blueprint(spec_bp)
    app.register_blueprint(swagger_bp, url_prefix="/docs")    
    app.register_blueprint(auth_bp, url_prefix="/api/v1")
    app.register_blueprint(api_v1, url_prefix="/api/v1")
    limiter.exempt(health_bp)
    return app


app = create_app()
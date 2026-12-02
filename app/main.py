"""Application factory and WSGI entry point."""

from flask import Flask

from app.api.errors import register_error_handlers
from app.api.health import health_bp
from app.api.routes import api_v1
from app.core.config import settings


def create_app():
    """Build and configure the Flask application."""
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = settings.max_upload_mb * 1024 * 1024
    register_error_handlers(app)
    app.register_blueprint(health_bp)
    app.register_blueprint(api_v1, url_prefix="/api/v1")
    return app


app = create_app()
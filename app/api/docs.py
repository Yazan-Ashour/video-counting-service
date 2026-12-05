"""Serves the OpenAPI document and the Swagger UI page."""

from pathlib import Path

from flask import Blueprint, send_file
from flask_swagger_ui import get_swaggerui_blueprint

SPEC_PATH = Path(__file__).with_name("openapi.yaml")
SPEC_URL = "/openapi.yaml"
DOCS_URL = "/docs"

spec_bp = Blueprint("openapi", __name__)
swagger_bp = get_swaggerui_blueprint(
    DOCS_URL,
    SPEC_URL,
    config={"app_name": "Video Counting Service", "persistAuthorization": True},
)


@spec_bp.get(SPEC_URL)
def openapi_spec():
    """Return the OpenAPI 3 document."""
    return send_file(SPEC_PATH, mimetype="application/yaml")
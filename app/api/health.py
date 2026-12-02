"""Liveness and readiness probes."""

from flask import Blueprint, jsonify

from app.api.errors import error_body
from app.services import job_service, storage

health_bp = Blueprint("health", __name__)


@health_bp.get("/health")
def health():
    """Liveness probe."""
    return jsonify({"status": "ok"})


@health_bp.get("/ready")
def ready():
    """Readiness probe that checks the queue backend and model weights."""
    job_service.ping()
    missing = storage.missing_models()
    if missing:
        return error_body("models_missing", f"Missing weights: {', '.join(missing)}"), 503
    return jsonify({"status": "ready"})
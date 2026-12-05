"""Liveness and readiness probes."""

from flask import Blueprint, jsonify

from app.api.errors import error_body
from app.core.config import settings
from app.services import job_service

health_bp = Blueprint("health", __name__)


@health_bp.get("/health")
def health():
    """Liveness probe."""
    return jsonify({"status": "ok"})


@health_bp.get("/ready")
def ready():
    """Readiness probe: queue reachable, a worker alive and the models loaded."""
    job_service.ping()
    workers, loaded = job_service.worker_status()
    if workers == 0:
        return error_body("worker_unavailable", "No worker is running"), 503
    missing = [name for name in settings.allowed_models if name not in loaded]
    if missing:
        return error_body("models_not_loaded", f"Models not loaded: {', '.join(missing)}"), 503
    return jsonify({"status": "ready", "workers": workers, "models": sorted(loaded)})
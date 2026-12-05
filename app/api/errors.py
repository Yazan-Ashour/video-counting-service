"""JSON error handlers shared by every route."""

import logging

from flask import g, jsonify
from redis.exceptions import RedisError
from werkzeug.exceptions import HTTPException

from app.core.errors import ApiError

logger = logging.getLogger(__name__)


def error_body(code, message):
    """Build the standard error payload."""
    return jsonify({"error": {"code": code, "message": message}})


def register_error_handlers(app):
    """Attach the JSON error handlers to the application."""

    @app.errorhandler(ApiError)
    def handle_api_error(exc):
        g.forced_headers = exc.headers
        return error_body(exc.code, exc.message), exc.status, exc.headers

    @app.errorhandler(HTTPException)
    def handle_http_error(exc):
        return error_body(exc.name.lower().replace(" ", "_"), exc.description), exc.code

    @app.errorhandler(RedisError)
    def handle_redis_error(exc):
        logger.error("Redis unavailable: %s", exc)
        return error_body("queue_unavailable", "The job queue is unavailable"), 503

    @app.errorhandler(Exception)
    def handle_unexpected_error(exc):
        logger.exception("Unhandled error")
        return error_body("internal_error", "Internal server error"), 500
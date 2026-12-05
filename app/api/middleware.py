"""Request ID assignment and one structured log line per request."""

import logging
import time
import uuid

from flask import g, request

logger = logging.getLogger("app.request")


def register_request_logging(app):
    """Attach request timing, request IDs and access logging."""

    @app.before_request
    def start_request():
        g.start = time.perf_counter()
        g.request_id = (request.headers.get("X-Request-ID") or uuid.uuid4().hex)[:64]

    @app.after_request
    def log_request(response):
        started = g.get("start", time.perf_counter())
        rule = request.url_rule
        logger.info(
            "request",
            extra={
                "fields": {
                    "request_id": g.get("request_id"),
                    "user": g.get("user"),
                    "method": request.method,
                    "endpoint": rule.rule if rule else "unmatched",
                    "status": response.status_code,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                }
            },
        )
        if g.get("request_id"):
            response.headers["X-Request-ID"] = g.request_id
        if response.status_code < 400:
            response.headers.pop("Retry-After", None)        
        for name, value in g.get("forced_headers", {}).items():
            response.headers[name] = value
        return response
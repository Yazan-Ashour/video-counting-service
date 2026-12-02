"""Tests for the liveness and readiness probes."""

from redis.exceptions import ConnectionError as RedisConnectionError

from app.services import job_service, storage


def test_health_is_public(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_response_carries_a_request_id(client):
    assert client.get("/health").headers["X-Request-ID"]


def test_supplied_request_id_is_echoed(client):
    response = client.get("/health", headers={"X-Request-ID": "trace-42"})
    assert response.headers["X-Request-ID"] == "trace-42"


def test_ready_when_dependencies_are_available(client, monkeypatch):
    monkeypatch.setattr(job_service, "ping", lambda: None)
    monkeypatch.setattr(storage, "missing_models", lambda: [])
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ready"}


def test_ready_reports_missing_models(client, monkeypatch):
    monkeypatch.setattr(job_service, "ping", lambda: None)
    monkeypatch.setattr(storage, "missing_models", lambda: ["yolov8n"])
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.get_json()["error"]["code"] == "models_missing"


def test_ready_reports_unreachable_queue(client, monkeypatch):
    def failing_ping():
        raise RedisConnectionError("down")

    monkeypatch.setattr(job_service, "ping", failing_ping)
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.get_json()["error"]["code"] == "queue_unavailable"


def test_unknown_route_returns_json_404(client):
    response = client.get("/does-not-exist")
    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "not_found"
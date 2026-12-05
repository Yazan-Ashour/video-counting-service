"""Tests for the liveness and readiness probes."""

from redis.exceptions import ConnectionError as RedisConnectionError

from app.core.config import settings
from app.services import job_service


def fake_status(workers, loaded):
    return lambda: (workers, set(loaded))


def test_health_is_public(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_response_carries_a_request_id(client):
    assert client.get("/health").headers["X-Request-ID"]


def test_supplied_request_id_is_echoed(client):
    response = client.get("/health", headers={"X-Request-ID": "trace-42"})
    assert response.headers["X-Request-ID"] == "trace-42"


def test_ready_when_worker_and_models_are_available(client, monkeypatch):
    monkeypatch.setattr(job_service, "ping", lambda: None)
    monkeypatch.setattr(
        job_service, "worker_status", fake_status(1, settings.allowed_models)
    )
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.get_json()["status"] == "ready"
    assert response.get_json()["workers"] == 1


def test_ready_reports_no_worker(client, monkeypatch):
    monkeypatch.setattr(job_service, "ping", lambda: None)
    monkeypatch.setattr(job_service, "worker_status", fake_status(0, []))
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.get_json()["error"]["code"] == "worker_unavailable"


def test_ready_reports_models_not_loaded(client, monkeypatch):
    monkeypatch.setattr(job_service, "ping", lambda: None)
    monkeypatch.setattr(job_service, "worker_status", fake_status(1, ["yolov8n"]))
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.get_json()["error"]["code"] == "models_not_loaded"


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
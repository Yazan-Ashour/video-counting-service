"""Shared fixtures. The environment is configured before the app is imported."""

import os
import tempfile

from werkzeug.security import generate_password_hash

TEST_USERNAME = "tester"
TEST_PASSWORD = "test-password-123"

os.environ.update(
    {
        "DATA_DIR": tempfile.mkdtemp(),
        "MODELS_DIR": tempfile.mkdtemp(),
        "AUTH_USERNAME": TEST_USERNAME,
        "AUTH_PASSWORD_HASH": generate_password_hash(TEST_PASSWORD),
        "JWT_SECRET": "t" * 64,
        "RATE_LIMIT_DEFAULT": "1000 per minute",
        "RATE_LIMIT_LOGIN": "1000 per minute",
        "RATE_LIMIT_STORAGE_URI": "memory://",
        "LOG_LEVEL": "CRITICAL",
    }
)

import pytest

from app.core.rate_limit import limiter
from app.main import app as flask_app
from app.services import job_service


class FakeJob:
    """Minimal stand-in for an RQ job."""

    def __init__(self, job_id, status, meta=None, result=None):
        self.id = job_id
        self.meta = meta or {}
        self.result = result
        self._status = status

    def get_status(self):
        return self._status


@pytest.fixture(autouse=True)
def reset_rate_limits():
    """Start and end every test with empty rate limit counters."""
    limiter.reset()
    yield
    limiter.reset()


@pytest.fixture(autouse=True)
def empty_queue(monkeypatch):
    """Report an empty queue so tests never need Redis."""
    monkeypatch.setattr(job_service, "queue_depth", lambda: 0)


@pytest.fixture
def client():
    return flask_app.test_client()


@pytest.fixture
def credentials():
    return {"username": TEST_USERNAME, "password": TEST_PASSWORD}


@pytest.fixture
def auth_headers(client, credentials):
    response = client.post("/api/v1/auth/token", data=credentials)
    return {"Authorization": f"Bearer {response.get_json()['access_token']}"}


@pytest.fixture
def make_job():
    return FakeJob
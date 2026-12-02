"""Tests for the token endpoint and token enforcement."""

from app.core.config import settings
from app.core.security import create_access_token

LOGIN_URL = "/api/v1/auth/token"
PROTECTED_URL = "/api/v1/jobs/abc"


def test_login_with_form_fields(client, credentials):
    response = client.post(LOGIN_URL, data=credentials)
    body = response.get_json()
    assert response.status_code == 200
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == settings.jwt_expire_minutes * 60
    assert body["access_token"]


def test_login_with_json_body(client, credentials):
    response = client.post(LOGIN_URL, json=credentials)
    assert response.status_code == 200
    assert response.get_json()["access_token"]


def test_login_with_wrong_password(client, credentials):
    response = client.post(LOGIN_URL, data={**credentials, "password": "wrong"})
    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "invalid_credentials"


def test_login_with_unknown_user(client, credentials):
    response = client.post(LOGIN_URL, data={**credentials, "username": "nobody"})
    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "invalid_credentials"


def test_login_with_missing_fields(client):
    response = client.post(LOGIN_URL, data={"username": "tester"})
    assert response.status_code == 422
    assert response.get_json()["error"]["code"] == "invalid_credentials_format"


def test_login_is_rate_limited(client, credentials, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_login", "2 per minute")
    bad = {**credentials, "password": "wrong"}
    statuses = [client.post(LOGIN_URL, data=bad).status_code for _ in range(3)]
    assert statuses == [401, 401, 429]


def test_protected_route_without_token(client):
    response = client.get(PROTECTED_URL)
    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "missing_token"


def test_protected_route_with_wrong_scheme(client):
    response = client.get(PROTECTED_URL, headers={"Authorization": "Basic abc"})
    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "missing_token"


def test_protected_route_with_invalid_token(client):
    response = client.get(PROTECTED_URL, headers={"Authorization": "Bearer not-a-token"})
    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "invalid_token"


def test_protected_route_with_expired_token(client, monkeypatch):
    monkeypatch.setattr(settings, "jwt_expire_minutes", -1)
    token, _ = create_access_token("tester")
    response = client.get(PROTECTED_URL, headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "token_expired"
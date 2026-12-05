"""Tests that the OpenAPI document is valid and matches the real routes."""

import re

import yaml

from app.main import app as flask_app

SKIPPED_PREFIXES = ("/docs", "/openapi.yaml", "/static")


def load_spec(client):
    return yaml.safe_load(client.get("/openapi.yaml").data)


def flask_operations():
    """Return the (method, path) pairs of the real API routes."""
    operations = set()
    for rule in flask_app.url_map.iter_rules():
        if rule.rule.startswith(SKIPPED_PREFIXES):
            continue
        path = re.sub(r"<(?:[^:>]+:)?([^>]+)>", r"{\1}", rule.rule)
        for method in rule.methods - {"HEAD", "OPTIONS"}:
            operations.add((method.lower(), path))
    return operations


def spec_operations(spec):
    return {
        (method, path)
        for path, item in spec["paths"].items()
        for method in item
    }


def test_spec_is_served_and_parses(client):
    response = client.get("/openapi.yaml")
    assert response.status_code == 200
    spec = yaml.safe_load(response.data)
    assert spec["openapi"].startswith("3.")
    assert spec["info"]["title"]


def test_every_route_is_documented(client):
    assert flask_operations() == spec_operations(load_spec(client))


def test_every_operation_has_summary_description_and_responses(client):
    for path, item in load_spec(client)["paths"].items():
        for method, operation in item.items():
            assert operation.get("summary"), (method, path)
            assert operation.get("description"), (method, path)
            assert operation.get("responses"), (method, path)


def test_protected_operations_document_401(client):
    for path, item in load_spec(client)["paths"].items():
        if not path.startswith("/api/v1/jobs"):
            continue
        for method, operation in item.items():
            assert "401" in operation["responses"], (method, path)


def test_public_operations_disable_security(client):
    paths = load_spec(client)["paths"]
    for path, method in [("/health", "get"), ("/ready", "get"), ("/api/v1/auth/token", "post")]:
        assert paths[path][method]["security"] == []


def test_swagger_ui_page_is_served(client):
    response = client.get("/docs/")
    assert response.status_code == 200
    assert b"swagger" in response.data.lower()


def test_swagger_assets_are_bundled(client):
    response = client.get("/docs/swagger-ui-bundle.js")
    assert response.status_code == 200
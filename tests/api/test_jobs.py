"""Tests for the job endpoints."""

import io
import json

import pytest

from app.main import app as flask_app
from app.services import job_service, storage
from app.core.config import settings

JOBS_URL = "/api/v1/jobs"
JOB_ID = "a" * 32
OTHER_JOB_ID = "b" * 32


def file_field(name="clip.mp4", content=b"data"):
    return (io.BytesIO(content), name)


@pytest.mark.parametrize(
    "fields,filename,status,code",
    [
        ({"line": "2,0,1,1"}, "clip.mp4", 422, "invalid_line"),
        ({"line": "abc"}, "clip.mp4", 422, "invalid_line"),
        ({"line": "0.5,0.5,0.5,0.5"}, "clip.mp4", 422, "invalid_line"),
        ({"model": "yolov99"}, "clip.mp4", 422, "invalid_model"),
        ({"confidence": "5"}, "clip.mp4", 422, "invalid_confidence"),
        ({}, "notes.txt", 400, "unsupported_format"),
        ({"line": "0,0.5,1,0.5"}, None, 400, "missing_file"),
    ],
)
def test_create_job_rejects_invalid_input(client, auth_headers, fields, filename, status, code):
    data = dict(fields)
    if filename:
        data["file"] = file_field(filename)
    response = client.post(JOBS_URL, data=data, headers=auth_headers)
    assert response.status_code == status
    assert response.get_json()["error"]["code"] == code


def test_create_job_requires_a_token(client):
    response = client.post(JOBS_URL, data={"file": file_field()})
    assert response.status_code == 401


def test_create_job_returns_202_with_job_id(client, auth_headers, monkeypatch):
    captured = {}

    def fake_submit(params):
        captured.update(params)
        return JOB_ID

    monkeypatch.setattr(job_service, "submit_job", fake_submit)
    response = client.post(
        JOBS_URL,
        data={"file": file_field(), "line": "0,0.6,1,0.6"},
        headers=auth_headers,
    )
    assert response.status_code == 202
    assert response.get_json() == {"job_id": JOB_ID, "status": "pending"}
    assert response.headers["Location"] == f"{JOBS_URL}/{JOB_ID}"
    assert captured["line"] == [0.0, 0.6, 1.0, 0.6]
    assert captured["extension"] == ".mp4"


def test_create_job_rejects_oversized_upload(client, auth_headers, monkeypatch):
    monkeypatch.setitem(flask_app.config, "MAX_CONTENT_LENGTH", 10)
    response = client.post(
        JOBS_URL, data={"file": file_field(content=b"x" * 5000)}, headers=auth_headers
    )
    assert response.status_code == 413
    assert response.get_json()["error"]["code"] == "request_entity_too_large"


def test_unknown_job_id_returns_404(client, auth_headers):
    response = client.get(f"{JOBS_URL}/abc", headers=auth_headers)
    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "job_not_found"


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("queued", "pending"),
        ("started", "processing"),
        ("finished", "completed"),
        ("failed", "failed"),
    ],
)
def test_job_status_labels(client, auth_headers, make_job, monkeypatch, raw, expected):
    monkeypatch.setattr(
        job_service, "get_job", lambda job_id: make_job(job_id, raw, {"progress": 0.5})
    )
    response = client.get(f"{JOBS_URL}/{JOB_ID}", headers=auth_headers)
    assert response.status_code == 200
    assert response.get_json()["status"] == expected


def test_completed_job_includes_summary_and_links(client, auth_headers, make_job, monkeypatch):
    summary = {"totals": {"car": {"in": 1, "out": 0}}}
    monkeypatch.setattr(
        job_service, "get_job", lambda job_id: make_job(job_id, "finished", result=summary)
    )
    body = client.get(f"{JOBS_URL}/{JOB_ID}", headers=auth_headers).get_json()
    assert body["summary"] == summary
    assert body["links"]["result"] == f"{JOBS_URL}/{JOB_ID}/result"


def test_failed_job_exposes_error(client, auth_headers, make_job, monkeypatch):
    meta = {"error": {"code": "invalid_video", "message": "bad file"}}
    monkeypatch.setattr(
        job_service, "get_job", lambda job_id: make_job(job_id, "failed", meta)
    )
    body = client.get(f"{JOBS_URL}/{JOB_ID}", headers=auth_headers).get_json()
    assert body["status"] == "failed"
    assert body["error"]["code"] == "invalid_video"


def test_failed_job_without_details_gets_generic_error(client, auth_headers, make_job, monkeypatch):
    monkeypatch.setattr(job_service, "get_job", lambda job_id: make_job(job_id, "failed"))
    body = client.get(f"{JOBS_URL}/{JOB_ID}", headers=auth_headers).get_json()
    assert body["error"]["code"] == "job_failed"


def test_result_of_unfinished_job_returns_409(client, auth_headers, make_job, monkeypatch):
    monkeypatch.setattr(job_service, "get_job", lambda job_id: make_job(job_id, "queued"))
    response = client.get(f"{JOBS_URL}/{JOB_ID}/result", headers=auth_headers)
    assert response.status_code == 409
    assert response.get_json()["error"]["code"] == "job_not_finished"


def test_result_of_finished_job_returns_report(client, auth_headers, make_job, monkeypatch):
    monkeypatch.setattr(job_service, "get_job", lambda job_id: make_job(job_id, "finished"))
    directory = storage.job_dir(JOB_ID)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "report.json").write_text(json.dumps({"job_id": JOB_ID, "totals": {}}))
    response = client.get(f"{JOBS_URL}/{JOB_ID}/result", headers=auth_headers)
    assert response.status_code == 200
    assert response.get_json()["job_id"] == JOB_ID


def test_result_with_missing_file_returns_404(client, auth_headers, make_job, monkeypatch):
    monkeypatch.setattr(job_service, "get_job", lambda job_id: make_job(job_id, "finished"))
    response = client.get(f"{JOBS_URL}/{OTHER_JOB_ID}/result", headers=auth_headers)
    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "artifact_expired"

def test_create_job_is_rejected_when_the_queue_is_full(client, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "max_queue_depth", 5)
    monkeypatch.setattr(job_service, "queue_depth", lambda: 5)
    response = client.post(JOBS_URL, data={"file": file_field()}, headers=auth_headers)
    assert response.status_code == 503
    assert response.get_json()["error"]["code"] == "queue_full"
    assert response.headers["Retry-After"] == str(settings.queue_retry_after_seconds)


def test_queue_with_room_accepts_jobs(client, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "max_queue_depth", 5)
    monkeypatch.setattr(job_service, "queue_depth", lambda: 4)
    monkeypatch.setattr(job_service, "submit_job", lambda params: JOB_ID)
    response = client.post(JOBS_URL, data={"file": file_field()}, headers=auth_headers)
    assert response.status_code == 202


def test_queue_limit_can_be_disabled(client, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "max_queue_depth", 0)
    monkeypatch.setattr(job_service, "queue_depth", lambda: 1000000)
    monkeypatch.setattr(job_service, "submit_job", lambda params: JOB_ID)
    response = client.post(JOBS_URL, data={"file": file_field()}, headers=auth_headers)
    assert response.status_code == 202    

def test_successful_responses_carry_no_retry_after(client, auth_headers, monkeypatch):
    monkeypatch.setattr(job_service, "submit_job", lambda params: JOB_ID)
    response = client.post(JOBS_URL, data={"file": file_field()}, headers=auth_headers)
    assert response.status_code == 202
    assert "Retry-After" not in response.headers    
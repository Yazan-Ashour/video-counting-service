"""Version 1 routes for video counting jobs."""

from flask import Blueprint, jsonify, request, send_file

from app.schemas import jobs as schemas
from app.services import job_service

api_v1 = Blueprint("api_v1", __name__)


def send_artifact(job_id, key, mimetype):
    """Send a finished job artifact."""
    return send_file(job_service.artifact_path(job_id, key), mimetype=mimetype)


@api_v1.post("/jobs")
def create_job():
    """Accept a video, enqueue it and return the job ID immediately."""
    job_service.ensure_capacity()
    params = schemas.parse_job_request(request.files, request.form)
    job_id = job_service.submit_job(params)
    response = jsonify({"job_id": job_id, "status": "pending"})
    response.status_code = 202
    response.headers["Location"] = f"/api/v1/jobs/{job_id}"
    return response


@api_v1.get("/jobs/<job_id>")
def get_job(job_id):
    """Return job status, progress and summary."""
    return jsonify(schemas.serialize_job(job_service.get_job(job_id)))


@api_v1.get("/jobs/<job_id>/result")
def get_result(job_id):
    """Download the full count report as JSON."""
    return send_artifact(job_id, "json", "application/json")


@api_v1.get("/jobs/<job_id>/result.csv")
def get_result_csv(job_id):
    """Download the count report as CSV."""
    return send_artifact(job_id, "csv", "text/csv")


@api_v1.get("/jobs/<job_id>/video")
def get_video(job_id):
    """Download the annotated video."""
    return send_artifact(job_id, "video", "video/mp4")
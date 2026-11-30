"""HTTP API for submitting video jobs and fetching their results."""

import logging
import re
import shutil
import uuid
from pathlib import Path

from flask import Flask, jsonify, request, send_file
from redis import Redis
from redis.exceptions import RedisError
from rq import Queue
from rq.exceptions import NoSuchJobError
from rq.job import Job
from werkzeug.exceptions import HTTPException

from app import config, storage

logger = logging.getLogger(__name__)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = config.MAX_UPLOAD_MB * 1024 * 1024

redis_connection = Redis.from_url(config.REDIS_URL)
queue = Queue(config.QUEUE_NAME, connection=redis_connection)
JOB_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")


class RequestError(Exception):
    """Client error carrying an HTTP status and a machine-readable code."""

    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def error_body(code, message):
    """Build the standard error payload."""
    return jsonify({"error": {"code": code, "message": message}})


@app.errorhandler(RequestError)
def handle_request_error(exc):
    return error_body(exc.code, exc.message), exc.status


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


def parse_line(raw):
    """Parse 'x1,y1,x2,y2' normalized coordinates."""
    try:
        values = [float(item) for item in raw.split(",")]
    except ValueError:
        raise RequestError(400, "invalid_line", "line must be four numbers") from None
    if len(values) != 4 or any(not 0.0 <= value <= 1.0 for value in values):
        raise RequestError(
            400, "invalid_line", "line must be x1,y1,x2,y2 with values between 0 and 1"
        )
    if values[:2] == values[2:]:
        raise RequestError(400, "invalid_line", "line start and end must differ")
    return values


def parse_confidence(raw):
    """Parse the confidence threshold."""
    try:
        value = float(raw)
    except ValueError:
        raise RequestError(400, "invalid_confidence", "confidence must be a number") from None
    if not 0.0 < value < 1.0:
        raise RequestError(400, "invalid_confidence", "confidence must be between 0 and 1")
    return value


def fetch_job(job_id):
    """Return the job or raise a 404 error."""
    if not JOB_ID_PATTERN.match(job_id):
        raise RequestError(404, "job_not_found", "Job not found")
    try:
        return Job.fetch(job_id, connection=redis_connection)
    except NoSuchJobError:
        raise RequestError(404, "job_not_found", "Job not found") from None


def serialize_job(job):
    """Build the public representation of a job."""
    status = job.get_status()
    error = job.meta.get("error")
    if status == "failed" and error is None:
        error = {"code": "job_failed", "message": "The job failed or timed out"}
    payload = {
        "job_id": job.id,
        "status": status,
        "progress": job.meta.get("progress", 0.0),
        "error": error,
    }
    if status == "finished":
        payload["result"] = job.result
        base = f"/v1/jobs/{job.id}"
        payload["links"] = {
            "video": f"{base}/video",
            "report_json": f"{base}/report.json",
            "report_csv": f"{base}/report.csv",
        }
    return payload


def serve_artifact(job_id, key, mimetype):
    """Send a finished job artifact."""
    job = fetch_job(job_id)
    if job.get_status() != "finished":
        raise RequestError(409, "job_not_finished", "The job has not finished successfully")
    path = storage.output_paths(job_id)[key]
    if not path.is_file():
        raise RequestError(404, "artifact_expired", "The artifact is no longer available")
    return send_file(path, mimetype=mimetype)


@app.get("/health")
def health():
    """Liveness probe."""
    return jsonify({"status": "ok"})


@app.get("/ready")
def ready():
    """Readiness probe that checks the queue backend and model weights."""
    redis_connection.ping()
    missing = [
        name
        for name in config.ALLOWED_MODELS
        if not (config.MODELS_DIR / f"{name}.pt").is_file()
    ]
    if missing:
        return error_body("models_missing", f"Missing weights: {', '.join(missing)}"), 503
    return jsonify({"status": "ready"})


@app.post("/v1/jobs/video")
def create_video_job():
    """Accept a video, enqueue it and return the job ID immediately."""
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        raise RequestError(400, "missing_file", "Multipart field 'file' is required")

    extension = Path(upload.filename).suffix.lower()
    if extension not in config.ALLOWED_EXTENSIONS:
        raise RequestError(
            400,
            "unsupported_format",
            f"Allowed formats: {', '.join(config.ALLOWED_EXTENSIONS)}",
        )

    model = request.form.get("model", config.DEFAULT_MODEL)
    if model not in config.ALLOWED_MODELS:
        raise RequestError(
            400, "invalid_model", f"Allowed models: {', '.join(config.ALLOWED_MODELS)}"
        )
    confidence = parse_confidence(request.form.get("confidence", config.DEFAULT_CONFIDENCE))
    line = parse_line(request.form.get("line", config.DEFAULT_LINE))

    job_id = uuid.uuid4().hex
    directory = storage.job_dir(job_id)
    directory.mkdir(parents=True, exist_ok=True)
    input_path = directory / f"input{extension}"

    try:
        upload.save(input_path)
        if input_path.stat().st_size == 0:
            raise RequestError(400, "empty_file", "The uploaded file is empty")
        queue.enqueue(
            "app.jobs.process_video_job",
            job_id,
            {
                "job_id": job_id,
                "input_path": str(input_path),
                "model": model,
                "confidence": confidence,
                "line": line,
            },
            job_id=job_id,
            job_timeout=config.JOB_TIMEOUT_SECONDS,
            result_ttl=config.RESULT_TTL_SECONDS,
            failure_ttl=config.RESULT_TTL_SECONDS,
        )
    except Exception:
        shutil.rmtree(directory, ignore_errors=True)
        raise

    response = jsonify({"job_id": job_id, "status": "queued"})
    response.status_code = 202
    response.headers["Location"] = f"/v1/jobs/{job_id}"
    return response


@app.get("/v1/jobs/<job_id>")
def get_job(job_id):
    """Return job status, progress and result."""
    return jsonify(serialize_job(fetch_job(job_id)))


@app.get("/v1/jobs/<job_id>/video")
def get_video(job_id):
    """Download the annotated video."""
    return serve_artifact(job_id, "video", "video/mp4")


@app.get("/v1/jobs/<job_id>/report.json")
def get_report_json(job_id):
    """Download the JSON report."""
    return serve_artifact(job_id, "json", "application/json")


@app.get("/v1/jobs/<job_id>/report.csv")
def get_report_csv(job_id):
    """Download the CSV report."""
    return serve_artifact(job_id, "csv", "text/csv")
"""Request validation and response shaping for job endpoints."""

from pathlib import Path

from app.core.config import settings
from app.core.errors import ApiError

STATUS_LABELS = {
    "queued": "pending",
    "scheduled": "pending",
    "deferred": "pending",
    "started": "processing",
    "finished": "completed",
    "failed": "failed",
    "stopped": "failed",
    "canceled": "failed",
}


def parse_line(raw):
    """Parse 'x1,y1,x2,y2' normalized coordinates."""
    try:
        values = [float(item) for item in raw.split(",")]
    except ValueError:
        raise ApiError(422, "invalid_line", "line must be four numbers") from None
    if len(values) != 4 or any(not 0.0 <= value <= 1.0 for value in values):
        raise ApiError(
            422, "invalid_line", "line must be x1,y1,x2,y2 with values between 0 and 1"
        )
    if values[:2] == values[2:]:
        raise ApiError(422, "invalid_line", "line start and end must differ")
    return values


def parse_confidence(raw):
    """Parse the confidence threshold."""
    try:
        value = float(raw)
    except ValueError:
        raise ApiError(422, "invalid_confidence", "confidence must be a number") from None
    if not 0.0 < value < 1.0:
        raise ApiError(422, "invalid_confidence", "confidence must be between 0 and 1")
    return value


def parse_model(raw):
    """Validate the model name against the allowed list."""
    if raw not in settings.allowed_models:
        raise ApiError(
            422, "invalid_model", f"Allowed models: {', '.join(settings.allowed_models)}"
        )
    return raw


def parse_upload(files):
    """Validate the uploaded file field and return the file and its extension."""
    upload = files.get("file")
    if upload is None or not upload.filename:
        raise ApiError(400, "missing_file", "Multipart field 'file' is required")
    extension = Path(upload.filename).suffix.lower()
    if extension not in settings.allowed_extensions:
        raise ApiError(
            400,
            "unsupported_format",
            f"Allowed formats: {', '.join(settings.allowed_extensions)}",
        )
    return upload, extension


def parse_job_request(files, form):
    """Validate a job submission and return its parameters."""
    upload, extension = parse_upload(files)
    return {
        "upload": upload,
        "extension": extension,
        "model": parse_model(form.get("model", settings.default_model)),
        "confidence": parse_confidence(
            form.get("confidence", settings.default_confidence)
        ),
        "line": parse_line(form.get("line", settings.default_line)),
    }


def job_links(job_id):
    """Return the result links of a job."""
    base = f"/api/v1/jobs/{job_id}"
    return {
        "video": f"{base}/video",
        "result": f"{base}/result",
        "result_csv": f"{base}/result.csv",
    }


def serialize_job(job):
    """Build the public representation of a job."""
    raw_status = job.get_status()
    error = job.meta.get("error")
    if raw_status == "failed" and error is None:
        error = {"code": "job_failed", "message": "The job failed or timed out"}
    payload = {
        "job_id": job.id,
        "status": STATUS_LABELS.get(raw_status, "pending"),
        "progress": job.meta.get("progress", 0.0),
        "error": error,
    }
    if raw_status == "finished":
        payload["summary"] = job.result
        payload["links"] = job_links(job.id)
    return payload
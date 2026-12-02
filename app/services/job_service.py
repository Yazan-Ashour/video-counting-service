"""Job queue operations used by the API."""

import re
import shutil
import uuid

from redis import Redis
from rq import Queue
from rq.exceptions import NoSuchJobError
from rq.job import Job

from app.core.config import settings
from app.core.errors import ApiError
from app.services import storage

redis_connection = Redis.from_url(settings.redis_url)
queue = Queue(settings.queue_name, connection=redis_connection)
JOB_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")


def ping():
    """Raise a Redis error when the queue backend is unreachable."""
    redis_connection.ping()


def submit_job(params):
    """Save the upload, enqueue the processing job and return its ID."""
    job_id = uuid.uuid4().hex
    directory = storage.job_dir(job_id)
    directory.mkdir(parents=True, exist_ok=True)
    input_path = directory / f"input{params['extension']}"

    try:
        params["upload"].save(input_path)
        if input_path.stat().st_size == 0:
            raise ApiError(400, "empty_file", "The uploaded file is empty")
        queue.enqueue(
            "app.services.tasks.process_video_job",
            job_id,
            {
                "job_id": job_id,
                "input_path": str(input_path),
                "model": params["model"],
                "confidence": params["confidence"],
                "line": params["line"],
            },
            job_id=job_id,
            job_timeout=settings.job_timeout_seconds,
            result_ttl=settings.result_ttl_seconds,
            failure_ttl=settings.result_ttl_seconds,
        )
    except Exception:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    return job_id


def get_job(job_id):
    """Return the job or raise a 404 error."""
    if not JOB_ID_PATTERN.match(job_id):
        raise ApiError(404, "job_not_found", "Job not found")
    try:
        return Job.fetch(job_id, connection=redis_connection)
    except NoSuchJobError:
        raise ApiError(404, "job_not_found", "Job not found") from None


def artifact_path(job_id, key):
    """Return the path of a finished job artifact."""
    job = get_job(job_id)
    if job.get_status() != "finished":
        raise ApiError(409, "job_not_finished", "The job has not finished successfully")
    path = storage.output_paths(job_id)[key]
    if not path.is_file():
        raise ApiError(404, "artifact_expired", "The artifact is no longer available")
    return path
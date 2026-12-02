"""Background job entry point executed by the worker."""

import logging
from pathlib import Path

from rq import get_current_job

from app.core.errors import ModelError, VideoError
from app.services import storage
from app.services.processor import process_video

logger = logging.getLogger(__name__)


def update_meta(job, **values):
    """Persist progress and error information on the job."""
    job.meta.update(values)
    job.save_meta()


def process_video_job(job_id, options):
    """Process one uploaded video. Any failure fails only this job."""
    job = get_current_job()
    paths = storage.output_paths(job_id)
    update_meta(job, progress=0.0, error=None)

    def on_progress(value):
        update_meta(job, progress=round(value, 3))

    try:
        report = process_video(options, paths, on_progress)
    except VideoError as exc:
        update_meta(job, error={"code": "invalid_video", "message": str(exc)})
        raise
    except ModelError as exc:
        update_meta(job, error={"code": "model_unavailable", "message": str(exc)})
        raise
    except Exception:
        logger.exception("Job %s failed", job_id)
        update_meta(
            job,
            error={"code": "processing_failed", "message": "Unexpected processing error"},
        )
        raise
    finally:
        Path(options["input_path"]).unlink(missing_ok=True)
        paths["raw_video"].unlink(missing_ok=True)

    storage.write_reports(paths, report)
    update_meta(job, progress=1.0)
    return {"totals": report["totals"], "processing": report["processing"]}
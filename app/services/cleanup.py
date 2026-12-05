"""Periodic removal of expired job files."""

import logging
import threading

from app.core.config import settings
from app.services import storage

logger = logging.getLogger(__name__)


def cleanup_once():
    """Remove expired job folders and return how many were deleted."""
    removed = storage.delete_expired_jobs(settings.job_files_ttl_seconds)
    if removed:
        logger.info("Removed %d expired job folders", removed)
    return removed


def run_cleanup_loop(stop_event):
    """Clean up now, then after every cleanup interval until stopped."""
    while True:
        try:
            cleanup_once()
        except Exception:
            logger.exception("Job cleanup failed")
        if stop_event.wait(settings.cleanup_interval_seconds):
            return


def start_cleanup_thread():
    """Start the cleanup loop in a background thread and return its stop event."""
    stop_event = threading.Event()
    thread = threading.Thread(
        target=run_cleanup_loop, args=(stop_event,), daemon=True, name="job-cleanup"
    )
    thread.start()
    return stop_event
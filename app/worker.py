"""Worker process that consumes video jobs from the queue."""

from redis import Redis
from rq import Queue, SimpleWorker

from app.core.config import settings
from app.core.logging import configure_logging
from app.services import job_service
from app.services.processor import MODELS, preload_models
from app.services.cleanup import start_cleanup_thread


def main():
    """Load the models, announce them and block until the worker is stopped."""
    configure_logging()
    preload_models()
    connection = Redis.from_url(settings.redis_url)
    queue = Queue(settings.queue_name, connection=connection)
    worker = SimpleWorker([queue], connection=connection)
    job_service.publish_models(worker.name, MODELS)
    stop_cleanup = start_cleanup_thread()
    try:
        worker.work()
    finally:
        stop_cleanup.set()
        job_service.withdraw_models(worker.name)


if __name__ == "__main__":
    main()
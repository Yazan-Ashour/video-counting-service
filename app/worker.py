"""Worker process that consumes video jobs from the queue."""

from redis import Redis
from rq import Queue, SimpleWorker

from app.core.config import settings
from app.core.logging import configure_logging
from app.services import job_service
from app.services.processor import MODELS, preload_models


def main():
    """Load the models, announce them and block until the worker is stopped."""
    configure_logging()
    preload_models()
    connection = Redis.from_url(settings.redis_url)
    queue = Queue(settings.queue_name, connection=connection)
    worker = SimpleWorker([queue], connection=connection)
    job_service.publish_models(worker.name, MODELS)
    try:
        worker.work()
    finally:
        job_service.withdraw_models(worker.name)


if __name__ == "__main__":
    main()
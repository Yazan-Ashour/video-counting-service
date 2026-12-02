"""Worker process that consumes video jobs from the queue."""

from redis import Redis
from rq import Queue, SimpleWorker

from app.core.config import settings
from app.core.logging import configure_logging
from app.services.processor import preload_models


def main():
    """Start the worker and block until it is stopped."""
    configure_logging()
    configure_logging()
    preload_models()    
    connection = Redis.from_url(settings.redis_url)
    queue = Queue(settings.queue_name, connection=connection)
    SimpleWorker([queue], connection=connection).work()


if __name__ == "__main__":
    main()
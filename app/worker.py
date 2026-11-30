"""Worker process that consumes video jobs from the queue."""

import logging

from redis import Redis
from rq import Queue, SimpleWorker

from app import config


def main():
    """Start the worker and block until it is stopped."""
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s"
    )
    connection = Redis.from_url(config.REDIS_URL)
    queue = Queue(config.QUEUE_NAME, connection=connection)
    SimpleWorker([queue], connection=connection).work()


if __name__ == "__main__":
    main()
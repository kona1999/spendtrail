"""
Worker process entrypoint for async ingestion (Phase 1).

Run:
    python -m pipeline.worker

Consumes the "ingest" RQ queue and runs pipeline.ingest_worker.process_ingest_job
for each upload. Symmetric with api/main.py startup (logging + Sentry), so the
worker emits the same structured logs and error reports as the API.

Deploy as a SECOND compute unit using the SAME Docker image with this command,
sharing REDIS_URL, AZURE_POSTGRES_URL, AZURE_STORAGE_CONNECTION_STRING, and the
encryption keys. See docs/ASYNC_INGESTION.md.
"""

import os
import sys

from core.logging import configure_logging, get_logger
from core.sentry import init_sentry
from core.tracing import init_tracing
from pipeline.queue import QUEUE_NAME


def main() -> None:
    configure_logging()
    init_sentry(component="worker")
    init_tracing(service_name="spendtrail-worker")
    log = get_logger("spendtrail.worker")

    redis_url = os.getenv("REDIS_URL", "")
    if not redis_url:
        log.error("worker_no_redis", hint="Set REDIS_URL to run the ingest worker.")
        sys.exit(1)

    import redis
    from rq import Worker

    conn = redis.Redis.from_url(redis_url)
    conn.ping()
    log.info("worker_starting", queue=QUEUE_NAME)
    Worker([QUEUE_NAME], connection=conn).work(with_scheduler=True)


if __name__ == "__main__":
    main()

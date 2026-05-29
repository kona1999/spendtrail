"""
Central logging configuration.

Goals
-----
1. Every log record is structured (key/value), not a free-form string.
2. Production emits JSON (parseable by Datadog / Loki / CloudWatch).
3. Local dev emits a coloured human-readable line.
4. Existing `logging.getLogger(__name__).info("...")` call sites keep
   working unchanged — they're routed through structlog's stdlib bridge,
   so their messages appear as the `event` field of the JSON record.
5. Per-request context (request_id, user_id, bank, statement_month) is
   propagated via contextvars: bind once at the boundary, every log line
   emitted from that request automatically carries it.

Env knobs
---------
LOG_FORMAT=json|console   default: console
LOG_LEVEL=DEBUG|INFO|...  default: INFO
"""

import logging
import os
import sys

import structlog
from structlog.contextvars import merge_contextvars


_CONFIGURED = False


def configure_logging(
    level: str | None = None,
    fmt: str | None = None,
) -> None:
    """Idempotent — safe to call from multiple entry points."""
    global _CONFIGURED
    if _CONFIGURED:
        return
    _CONFIGURED = True

    level = (level or os.getenv("LOG_LEVEL", "INFO")).upper()
    fmt = (fmt or os.getenv("LOG_FORMAT", "console")).lower()

    # Shared processor chain runs for both structlog and stdlib log records.
    shared_processors: list = [
        merge_contextvars,                              # request_id, user_id, ...
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    if fmt == "json":
        renderer: structlog.types.Processor = structlog.processors.JSONRenderer()
    else:
        renderer = structlog.dev.ConsoleRenderer(colors=sys.stderr.isatty())

    # ── structlog (used directly via structlog.get_logger()) ──
    structlog.configure(
        processors=shared_processors + [
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            logging.getLevelName(level) if isinstance(level, str) else level
        ),
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )

    # ── stdlib bridge ──
    # Any logger.info("hello") flows through this formatter, picks up the
    # contextvars, and renders with the chosen renderer.
    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            renderer,
        ],
    )

    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(formatter)

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)

    # Trim chatty libraries to WARNING unless explicitly overridden
    for noisy in ("urllib3", "httpx", "httpcore", "sqlalchemy.engine"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    """Convenience accessor — equivalent to structlog.get_logger(name)."""
    if not _CONFIGURED:
        configure_logging()
    return structlog.get_logger(name)

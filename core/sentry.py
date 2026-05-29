"""
Sentry error tracking initialization.

init_sentry() is idempotent and a no-op unless SENTRY_DSN is set in the env.
That makes it safe to call unconditionally from every entry point (FastAPI,
Streamlit, orchestrator CLI) — local dev and test environments where the DSN
is missing simply skip the integration.

Env knobs
---------
SENTRY_DSN              required to enable; absence = disabled
SENTRY_ENVIRONMENT      default: "development"
SENTRY_RELEASE          default: unset (Sentry uses git SHA if available)
SENTRY_TRACES_SAMPLE    float 0..1, default 0.0 (performance off by default)
SENTRY_SEND_PII         "true"/"false", default false
"""

import logging
import os

import sentry_sdk
from sentry_sdk.integrations.logging import LoggingIntegration


_INITIALIZED = False


def init_sentry(*, component: str = "spendtrail") -> bool:
    """
    Initialize the Sentry SDK if SENTRY_DSN is configured.

    Returns True if Sentry was initialized, False if disabled (no DSN).
    Adds a `component` tag (e.g. "api", "pipeline", "dashboard") so events
    from different runtimes can be filtered in the Sentry UI.
    """
    global _INITIALIZED
    if _INITIALIZED:
        sentry_sdk.set_tag("component", component)
        return True

    dsn = os.getenv("SENTRY_DSN", "").strip()
    if not dsn:
        return False

    try:
        sample_rate = float(os.getenv("SENTRY_TRACES_SAMPLE", "0.0"))
    except ValueError:
        sample_rate = 0.0

    send_pii = os.getenv("SENTRY_SEND_PII", "false").lower() == "true"

    # Capture WARNING+ as breadcrumbs, ERROR+ as Sentry events.
    # This piggybacks on the structlog/stdlib logging bridge configured in
    # core/logging.py — every logger.error(...) becomes a Sentry event,
    # carrying the contextvars (user_id, request_id, bank, ...) automatically.
    logging_integration = LoggingIntegration(
        level=logging.WARNING,
        event_level=logging.ERROR,
    )

    sentry_sdk.init(
        dsn=dsn,
        environment=os.getenv("SENTRY_ENVIRONMENT", "development"),
        release=os.getenv("SENTRY_RELEASE") or None,
        traces_sample_rate=sample_rate,
        send_default_pii=send_pii,
        integrations=[logging_integration],
        attach_stacktrace=True,
    )
    sentry_sdk.set_tag("component", component)
    _INITIALIZED = True
    return True


def identify_user(user_id: str, email: str | None = None) -> None:
    """Tag the current Sentry scope with user identity. No-op if Sentry disabled."""
    if not _INITIALIZED:
        return
    payload: dict = {"id": str(user_id)}
    if email and os.getenv("SENTRY_SEND_PII", "false").lower() == "true":
        payload["email"] = email
    sentry_sdk.set_user(payload)

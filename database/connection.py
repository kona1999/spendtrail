"""
Database connection management.
Provides a singleton SQLAlchemy engine with per-request user context for RLS.

TLS enforcement (T014)
----------------------
The database connection URL must include `sslmode=require` (or stricter:
`verify-ca`, `verify-full`) so that bytes-in-flight are protected. Without
this, even a perfectly-encrypted-at-rest database leaks data on the wire.

The check is bypassed automatically for localhost connections (handy for
local dev where Postgres is on the same machine and has no certificate).
Override with `DB_REQUIRE_SSL=false` for environments where you have a
private network and intentionally skip TLS.
"""

import logging
import os
from contextlib import contextmanager
from urllib.parse import parse_qs, urlparse

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()

logger = logging.getLogger(__name__)

_engine = None
_read_engine = None

_ACCEPTABLE_SSLMODES = {"require", "verify-ca", "verify-full"}
_LOCALHOST_HOSTS = {"localhost", "127.0.0.1", "::1", ""}


def _assert_ssl_enforced(url: str) -> None:
    """Raise if a remote DB URL doesn't enforce TLS. No-op for localhost."""
    if os.getenv("DB_REQUIRE_SSL", "true").strip().lower() in {"0", "false", "no", "off"}:
        return

    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host in _LOCALHOST_HOSTS:
        return

    sslmode = (parse_qs(parsed.query).get("sslmode") or [""])[0].lower()
    if sslmode in _ACCEPTABLE_SSLMODES:
        return

    raise RuntimeError(
        f"AZURE_POSTGRES_URL points to a remote host ({host}) but does not "
        f"enforce TLS. Append '?sslmode=require' (or verify-ca / verify-full) "
        f"to the connection string. To bypass intentionally (e.g. private "
        f"network), set DB_REQUIRE_SSL=false. Got sslmode='{sslmode or 'unset'}'."
    )


def _get_engine():
    global _engine
    if _engine is None:
        url = os.environ["AZURE_POSTGRES_URL"]
        _assert_ssl_enforced(url)
        _engine = create_engine(
            url,
            pool_size=5,
            max_overflow=10,
            pool_pre_ping=True,
        )
    return _engine


def get_engine():
    """Public accessor for the shared SQLAlchemy engine (e.g. OTel instrumentation)."""
    return _get_engine()


def _get_read_engine():
    """
    Return the read-replica engine, or the primary engine when no replica is
    configured. Set AZURE_POSTGRES_REPLICA_URL (with sslmode=require) to route the
    Gold read path at a replica; unset → full fallback to the primary.
    """
    global _read_engine
    url = os.getenv("AZURE_POSTGRES_REPLICA_URL")
    if not url:
        return _get_engine()
    if _read_engine is None:
        _assert_ssl_enforced(url)
        _read_engine = create_engine(
            url,
            pool_size=5,
            max_overflow=10,
            pool_pre_ping=True,
        )
    return _read_engine


def set_user_context(conn, user_id: str) -> None:
    """SET LOCAL app.user_id so RLS policies can filter by the active user."""
    conn.execute(text("SET LOCAL app.user_id = :uid"), {"uid": str(user_id)})


@contextmanager
def get_conn(user_id: str | None = None):
    """
    Yield a transactional connection. Commits on clean exit, rolls back on exception.
    Sets the RLS user context when user_id is provided.
    """
    with _get_engine().begin() as conn:
        if user_id and user_id != "default":
            set_user_context(conn, user_id)
        yield conn


@contextmanager
def get_read_conn(user_id: str | None = None):
    """
    Yield a read-only connection for analytics reads (the Gold read path).

    Uses the read replica when AZURE_POSTGRES_REPLICA_URL is set, else the primary
    (full fallback). Sets the RLS user context so policies scope by user on the
    replica exactly as on the primary. No writes occur here; the read-only commit
    on a replica is a no-op.
    """
    with _get_read_engine().begin() as conn:
        if user_id and user_id != "default":
            set_user_context(conn, user_id)
        yield conn


@contextmanager
def get_pipeline_conn(user_id: str | None = None):
    """
    SERIALIZABLE connection for pipeline runs (Silver INSERT + view REFRESH).
    Prevents duplicate transaction insertion under concurrent uploads.
    """
    engine = _get_engine()
    with engine.connect() as conn:
        conn = conn.execution_options(isolation_level="SERIALIZABLE")
        with conn.begin():
            if user_id and user_id != "default":
                set_user_context(conn, user_id)
            yield conn

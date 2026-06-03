"""
Shared fixtures for the test suite, including the real-DB integration harness (T041).

The bulk of the suite mocks ``database.connection.get_conn`` and needs no database.
The ``integration``-marked tests in ``tests/integration/`` exercise real SQL against a
live Postgres. They **skip automatically** when ``AZURE_POSTGRES_URL`` points at an
unreachable database, so local dev (no DB) and CI (real service container) both work.

Two engines:
- ``admin_engine`` — the connection string's role (postgres superuser in CI/local docker).
  This is also exactly what the app's ``get_conn`` uses, so API routes run RLS-bypassed,
  mirroring the production app role (which must bypass RLS to REFRESH matviews). Leak tests
  therefore see real leaks.
- ``lowpriv_ro_engine`` — a created NOSUPERUSER/NOBYPASSRLS read-only role, so base-table
  RLS genuinely applies. Used only by the RLS-backstop test; skips if it can't be created.
"""

import os
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

sys.path.insert(0, str(Path(__file__).parent.parent))

# App tables that hang off users via ON DELETE CASCADE — TRUNCATE users CASCADE
# clears them all. Listed only for documentation/debugging.
_LOWPRIV_ROLE = "spendtrail_test_ro"
_LOWPRIV_PW = "testpw_t041"

# The real least-privilege runtime role created by migration 008. It ships
# NOLOGIN (secret-free); tests enable LOGIN with a throwaway password on the
# local/CI DB so we can connect AS the production role and exercise the genuine
# RLS backstop + SECURITY DEFINER refresh path.
_RUNTIME_ROLE = "spendtrail_app_rt"
_RUNTIME_PW = "testpw_rt_t041"


_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", ""}


def _is_local(url: str) -> bool:
    """Only localhost DBs are allowed for integration tests.

    SAFETY GUARD: the integration harness CREATEs roles, ALTERs role passwords,
    and TRUNCATEs tables. If `.env` points AZURE_POSTGRES_URL at the production
    database (and the firewall happens to allow this machine), running the suite
    would mutate/destroy prod. We hard-refuse any non-local host. Override only
    for a deliberately disposable remote DB via ALLOW_NONLOCAL_TEST_DB=1.
    """
    if os.getenv("ALLOW_NONLOCAL_TEST_DB", "").strip() in {"1", "true", "yes"}:
        return True
    try:
        host = (make_url(url).host or "").lower()
    except Exception:
        return False
    return host in _LOCAL_HOSTS


def _reachable(url: str) -> bool:
    # Short connect_timeout so the skip path is fast when no DB is reachable
    # (e.g. .env points at the firewalled live DB on a dev laptop).
    try:
        eng = create_engine(url, connect_args={"connect_timeout": 3})
        with eng.connect() as c:
            c.execute(text("SELECT 1"))
        eng.dispose()
        return True
    except Exception:
        return False


@pytest.fixture(scope="session")
def admin_engine():
    """Superuser/owner engine against the test DB. Skips integration tests if no DB."""
    url = os.environ.get("AZURE_POSTGRES_URL")
    if not url:
        pytest.skip("No AZURE_POSTGRES_URL — integration tests skipped")
    if not _is_local(url):
        pytest.skip(
            "AZURE_POSTGRES_URL points at a non-local host — integration tests "
            "skipped for safety (they CREATE roles + TRUNCATE tables). Use a local "
            "Postgres, or set ALLOW_NONLOCAL_TEST_DB=1 for a disposable remote DB."
        )
    if not _reachable(url):
        pytest.skip("AZURE_POSTGRES_URL not reachable — integration tests skipped")

    # Ensure schema is present (idempotent) before any integration test runs.
    from database.migrate import run_migrations
    run_migrations()

    eng = create_engine(url, pool_pre_ping=True)
    yield eng
    eng.dispose()


@pytest.fixture(scope="session")
def lowpriv_ro_engine(admin_engine):
    """
    A NOSUPERUSER/NOBYPASSRLS, SELECT-only role + engine, so RLS actually applies.
    Skips the dependent test if the role can't be created (insufficient privileges).
    """
    try:
        with admin_engine.begin() as conn:
            conn.execute(text(
                f"DO $$ BEGIN "
                f"  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{_LOWPRIV_ROLE}') THEN "
                f"    CREATE ROLE {_LOWPRIV_ROLE} LOGIN PASSWORD '{_LOWPRIV_PW}' "
                f"      NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE; "
                f"  END IF; "
                f"END $$;"
            ))
            conn.execute(text(f"GRANT USAGE ON SCHEMA public TO {_LOWPRIV_ROLE}"))
            conn.execute(text(f"GRANT SELECT ON ALL TABLES IN SCHEMA public TO {_LOWPRIV_ROLE}"))
    except Exception as exc:
        pytest.skip(f"Cannot create low-priv role for RLS test: {exc}")

    ro_url = make_url(os.environ["AZURE_POSTGRES_URL"]).set(
        username=_LOWPRIV_ROLE, password=_LOWPRIV_PW
    )
    eng = create_engine(ro_url, pool_pre_ping=True)
    yield eng
    eng.dispose()


@pytest.fixture(scope="session")
def runtime_engine(admin_engine):
    """
    Engine connected as the **production runtime role** ``spendtrail_app_rt``
    (created by migration 008): NOBYPASSRLS, owns nothing, RLS genuinely applies.

    Migration 008 creates it NOLOGIN; here we enable LOGIN with a throwaway
    password on the test DB so we can connect as it. Skips the dependent test if
    the role is absent (migration not applied) or login can't be enabled.
    """
    try:
        with admin_engine.begin() as conn:
            if not conn.execute(text(
                "SELECT 1 FROM pg_roles WHERE rolname = :r"
            ), {"r": _RUNTIME_ROLE}).fetchone():
                pytest.skip(f"{_RUNTIME_ROLE} role absent — migration 008 not applied")
            conn.execute(text(
                f"ALTER ROLE {_RUNTIME_ROLE} WITH LOGIN PASSWORD '{_RUNTIME_PW}'"
            ))
    except Exception as exc:
        pytest.skip(f"Cannot enable login on {_RUNTIME_ROLE}: {exc}")

    rt_url = make_url(os.environ["AZURE_POSTGRES_URL"]).set(
        username=_RUNTIME_ROLE, password=_RUNTIME_PW
    )
    eng = create_engine(rt_url, pool_pre_ping=True)
    yield eng
    eng.dispose()


@pytest.fixture
def clean_db(admin_engine):
    """Truncate all user-owned data before and after each test (CASCADE from users)."""
    def _truncate():
        with admin_engine.begin() as conn:
            conn.execute(text("TRUNCATE users CASCADE"))
            conn.execute(text("TRUNCATE login_attempts"))
    _truncate()
    yield admin_engine
    _truncate()


@pytest.fixture
def make_user(admin_engine):
    """Factory: insert a real users row and return its id."""
    created: list[str] = []

    def _make(email: str | None = None) -> str:
        uid = str(uuid.uuid4())
        email = email or f"{uid}@test.local"
        with admin_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO users (id, email, first_name, last_name, currency, supabase_id) "
                    "VALUES (:id, :email, 'Test', 'User', 'USD', :id)"
                ),
                {"id": uid, "email": email},
            )
        created.append(uid)
        return uid

    return _make


@contextmanager
def user_conn(engine, user_id: str):
    """Transactional connection with app.user_id set — mirrors database.connection.get_conn."""
    with engine.begin() as conn:
        conn.execute(text("SET LOCAL app.user_id = :uid"), {"uid": str(user_id)})
        yield conn


@pytest.fixture
def conn_for():
    """Expose user_conn as a fixture: conn_for(engine, user_id) -> context manager."""
    return user_conn

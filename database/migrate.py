"""
Migration runner — apply pending SQL migrations to the configured PostgreSQL database.

Usage:
    python -m database.migrate

Reads AZURE_POSTGRES_URL from .env.
Migrations live in database/migrations/*.sql, ordered by filename.
Applied versions are recorded in schema_migrations so re-runs are idempotent.
"""

import os
import sys
from pathlib import Path

from dotenv import load_dotenv
import sqlalchemy
from sqlalchemy import create_engine, text

load_dotenv()

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def _get_engine():
    # Migrations need DDL/owner privileges. After the role split (008), the app's
    # runtime connection (AZURE_POSTGRES_URL) is a low-priv RLS-bound role that
    # CANNOT run DDL, so prefer the owner/migrate URL when present and fall back
    # to AZURE_POSTGRES_URL for local/CI where a single privileged role is used.
    url = os.environ.get("AZURE_POSTGRES_MIGRATE_URL") or os.environ.get("AZURE_POSTGRES_URL")
    if not url:
        print("ERROR: neither AZURE_POSTGRES_MIGRATE_URL nor AZURE_POSTGRES_URL is set.")
        sys.exit(1)
    return create_engine(url, pool_pre_ping=True)


def run_migrations() -> None:
    engine = _get_engine()
    migration_files = sorted(MIGRATIONS_DIR.glob("*.sql"))

    if not migration_files:
        print("No migration files found in", MIGRATIONS_DIR)
        return

    with engine.begin() as conn:
        # Bootstrap the tracking table (idempotent)
        conn.execute(text(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "  version    TEXT        PRIMARY KEY, "
            "  applied_at TIMESTAMPTZ NOT NULL DEFAULT now()"
            ")"
        ))

        applied = {
            row[0]
            for row in conn.execute(
                text("SELECT version FROM schema_migrations")
            ).fetchall()
        }

    for mf in migration_files:
        version = mf.stem  # e.g. "001_initial"
        if version in applied:
            print(f"  [skip]  {mf.name}  (already applied)")
            continue

        print(f"  [apply] {mf.name} ...", end=" ", flush=True)
        sql = mf.read_text()
        with engine.begin() as conn:
            conn.execute(text(sql))
            conn.execute(
                text("INSERT INTO schema_migrations (version) VALUES (:v) ON CONFLICT DO NOTHING"),
                {"v": version},
            )
        print("done")

    print("\nAll migrations complete.")


if __name__ == "__main__":
    run_migrations()

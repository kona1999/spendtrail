"""
SpendTrail — One-shot migration script.
Reads all existing flat-file data (JSON, CSV, YAML) and loads it into PostgreSQL.

Run once with the migrate-role URL:
    AZURE_POSTGRES_MIGRATE_URL=... python migrate.py

All INSERTs use ON CONFLICT DO NOTHING — safe to re-run if it fails partway through.
"""

import hashlib
import json
import os
import sys
import uuid
from datetime import datetime
from pathlib import Path

import pandas as pd
import yaml
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()

# Project root
ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

from pipeline.crypto import read_json, read_df as _read_enc_df

# ------------------------------------------------------------------ #
#  ENGINE (migrate role = DDL privileges)                              #
# ------------------------------------------------------------------ #
MIGRATE_URL = os.environ.get("AZURE_POSTGRES_MIGRATE_URL") or os.environ.get("AZURE_POSTGRES_URL")
if not MIGRATE_URL:
    print("ERROR: Set AZURE_POSTGRES_MIGRATE_URL in .env")
    sys.exit(1)

engine = create_engine(MIGRATE_URL, pool_pre_ping=True)


def _run_sql_file(conn, path: Path) -> None:
    sql = path.read_text()
    for stmt in sql.split(";"):
        stmt = stmt.strip()
        if stmt and not stmt.startswith("--"):
            try:
                conn.execute(text(stmt))
            except Exception as e:
                print(f"  WARN: {e}")


def _dedup_hash(date, description: str, amount) -> str:
    raw = f"{date}|{str(description).upper().strip()}|{float(amount):.2f}"
    return hashlib.md5(raw.encode()).hexdigest()


# ------------------------------------------------------------------ #
#  STEP 1 — SCHEMA                                                    #
# ------------------------------------------------------------------ #
def step_schema(conn) -> None:
    print("Step 1: Applying schema …")
    _run_sql_file(conn, ROOT / "database" / "migrations" / "001_initial.sql")
    print("  Schema applied.")


# ------------------------------------------------------------------ #
#  STEP 2 — USERS                                                     #
# ------------------------------------------------------------------ #
def step_users(conn) -> int:
    print("Step 2: Migrating users …")
    users_file = ROOT / "data" / "users.json"
    if not users_file.exists():
        print("  No users.json found — skipping.")
        return 0
    data  = read_json(users_file, default={"users": []})
    users = data.get("users", [])
    count = 0
    for u in users:
        conn.execute(
            text(
                "INSERT INTO users (id, email, first_name, last_name, currency, "
                "password_hash, created_at) "
                "VALUES (:id, :email, :fn, :ln, :cur, :ph, :ca) "
                "ON CONFLICT DO NOTHING"
            ),
            {
                "id":    u.get("id", str(uuid.uuid4())),
                "email": u["email"].strip().lower(),
                "fn":    u.get("first_name", ""),
                "ln":    u.get("last_name", ""),
                "cur":   u.get("currency", "USD"),
                "ph":    u.get("password_hash"),
                "ca":    u.get("created_at", datetime.now().isoformat()),
            },
        )
        count += 1
    print(f"  {count} user(s) migrated.")
    return count


# ------------------------------------------------------------------ #
#  STEP 3 — LOGIN ATTEMPTS                                            #
# ------------------------------------------------------------------ #
def step_login_attempts(conn) -> int:
    print("Step 3: Migrating login attempts …")
    att_file = ROOT / "data" / "login_attempts.json"
    if not att_file.exists():
        print("  No login_attempts.json — skipping.")
        return 0
    try:
        data = json.loads(att_file.read_text())
    except Exception:
        data = {}
    count = 0
    for ident, rec in data.items():
        locked_until = rec.get("locked_until")
        if locked_until and datetime.fromisoformat(locked_until) < datetime.now():
            continue  # already expired
        conn.execute(
            text(
                "INSERT INTO login_attempts (identifier, attempt_count, last_attempt, locked_until) "
                "VALUES (:k, :ac, :la, :lu) "
                "ON CONFLICT DO NOTHING"
            ),
            {
                "k":  ident,
                "ac": rec.get("count", 0),
                "la": rec.get("last_attempt"),
                "lu": locked_until,
            },
        )
        count += 1
    print(f"  {count} attempt record(s) migrated.")
    return count


# ------------------------------------------------------------------ #
#  STEP 4 — SESSIONS                                                  #
# ------------------------------------------------------------------ #
def step_sessions(conn) -> int:
    print("Step 4: Migrating sessions …")
    sess_file = ROOT / "data" / "sessions.json"
    if not sess_file.exists():
        print("  No sessions.json — skipping.")
        return 0
    try:
        data = json.loads(sess_file.read_text())
    except Exception:
        data = {}
    count = 0
    now = datetime.now()
    for token, s in data.items():
        try:
            exp = datetime.fromisoformat(s["expires_at"])
        except Exception:
            continue
        if exp <= now:
            continue  # expired
        user = s.get("user", {})
        user_id = user.get("id")
        if not user_id:
            continue
        conn.execute(
            text(
                "INSERT INTO sessions (token, user_id, user_snapshot, expires_at, last_active) "
                "VALUES (:token, :uid, :snap::jsonb, :exp, :la) "
                "ON CONFLICT DO NOTHING"
            ),
            {
                "token": token,
                "uid":   user_id,
                "snap":  json.dumps(user),
                "exp":   exp.isoformat(),
                "la":    s.get("last_active", now.isoformat()),
            },
        )
        count += 1
    print(f"  {count} session(s) migrated.")
    return count


# ------------------------------------------------------------------ #
#  STEP 5 — UPLOADS (manifests)                                       #
# ------------------------------------------------------------------ #
def step_uploads(conn) -> dict:
    """Returns {(user_id, bank, month): upload_id} for use in Silver migration."""
    print("Step 5: Migrating upload manifests …")
    manifests_dir = ROOT / "data" / "manifests"
    upload_map    = {}
    if not manifests_dir.exists():
        print("  No manifests directory — skipping.")
        return upload_map
    count = 0
    for mf in manifests_dir.glob("*.json"):
        user_id = mf.stem
        try:
            data = read_json(mf, default={"statements": []})
            stmts = data.get("statements", [])
        except Exception:
            continue
        for s in stmts:
            uid = s.get("id", str(uuid.uuid4()))
            conn.execute(
                text(
                    "INSERT INTO uploads "
                    "(id, user_id, bank, statement_month, silver_filename, "
                    " azure_bronze_blob, azure_silver_blob, transaction_count, use_azure, uploaded_at) "
                    "VALUES (:id, :uid, :bank, :sm, :sf, :ab, :as_, :tc, :ua, :up) "
                    "ON CONFLICT DO NOTHING"
                ),
                {
                    "id":   uid,
                    "uid":  user_id,
                    "bank": s["bank"],
                    "sm":   s["statement_month"],
                    "sf":   s.get("silver_filename", ""),
                    "ab":   s.get("azure_bronze_blob", ""),
                    "as_":  s.get("azure_silver_blob", ""),
                    "tc":   s.get("transaction_count", 0),
                    "ua":   s.get("use_azure", False),
                    "up":   s.get("uploaded_at", datetime.now().isoformat()),
                },
            )
            upload_map[(user_id, s["bank"], s["statement_month"])] = uid
            count += 1
    print(f"  {count} upload record(s) migrated.")
    return upload_map


# ------------------------------------------------------------------ #
#  STEP 6 — SILVER TRANSACTIONS                                       #
# ------------------------------------------------------------------ #
def step_silver(conn, upload_map: dict) -> int:
    print("Step 6: Migrating Silver transactions …")
    silver_base = ROOT / "data" / "silver"
    total = 0
    if not silver_base.exists():
        print("  No silver directory — skipping.")
        return 0
    for user_dir in silver_base.iterdir():
        if not user_dir.is_dir():
            continue
        user_id = user_dir.name
        for csv_path in sorted(user_dir.glob("silver_*.csv")):
            try:
                df = _read_enc_df(csv_path)
            except Exception as e:
                print(f"  WARN: Could not read {csv_path}: {e}")
                continue
            if df.empty:
                continue
            # Derive bank and statement_month from filename
            parts = csv_path.stem.split("_", 2)
            bank  = parts[1] if len(parts) > 1 else "unknown"
            month = parts[2] if len(parts) > 2 else ""
            stmt_id = upload_map.get((user_id, bank, month))
            inserted = 0
            for _, r in df.iterrows():
                try:
                    dt = pd.Timestamp(r["date"])
                    dh = _dedup_hash(dt.date(), r.get("description", ""), r["amount"])
                    result = conn.execute(
                        text(
                            "INSERT INTO transactions "
                            "(id, user_id, statement_id, date, description, amount, "
                            " transaction_type, source, year, month, month_name, week, "
                            " year_month, category, sub_category, category_type, dedup_hash) "
                            "VALUES "
                            "(:id, :uid, :sid, :date, :desc, :amt, :tt, :src, "
                            " :yr, :mo, :mn, :wk, :ym, :cat, :sc, :ct, :dh) "
                            "ON CONFLICT (user_id, dedup_hash) DO NOTHING"
                        ),
                        {
                            "id":   str(uuid.uuid4()),
                            "uid":  user_id,
                            "sid":  stmt_id,
                            "date": dt.date(),
                            "desc": str(r.get("description", "")).strip(),
                            "amt":  float(r["amount"]),
                            "tt":   str(r.get("transaction_type", "debit")).lower(),
                            "src":  str(r.get("source", "bank")),
                            "yr":   int(r.get("year", dt.year)),
                            "mo":   int(r.get("month", dt.month)),
                            "mn":   str(r.get("month_name", dt.strftime("%B"))),
                            "wk":   int(r.get("week", dt.isocalendar().week)),
                            "ym":   str(r.get("year_month", dt.to_period("M").strftime("%Y-%m"))),
                            "cat":  r.get("category") or None,
                            "sc":   r.get("sub_category") or None,
                            "ct":   r.get("category_type") or None,
                            "dh":   dh,
                        },
                    )
                    inserted += result.rowcount
                except Exception as e:
                    print(f"  WARN: Row skipped in {csv_path.name}: {e}")
            total += inserted
            print(f"  {csv_path.name}: {inserted}/{len(df)} rows inserted")
    print(f"  Total Silver rows inserted: {total}")
    return total


# ------------------------------------------------------------------ #
#  STEP 7 — MANUAL TRANSACTIONS                                       #
# ------------------------------------------------------------------ #
def step_manual(conn) -> int:
    print("Step 7: Migrating manual transactions …")
    manual_dir = ROOT / "data" / "manual"
    if not manual_dir.exists():
        print("  No manual directory — skipping.")
        return 0
    total = 0
    for csv_path in manual_dir.glob("*_manual.csv"):
        user_id = csv_path.stem.replace("_manual", "")
        try:
            df = _read_enc_df(csv_path, parse_dates=["date"])
        except Exception as e:
            print(f"  WARN: Could not read {csv_path}: {e}")
            continue
        if df.empty:
            continue
        inserted = 0
        for _, r in df.iterrows():
            try:
                dt = pd.Timestamp(r["date"])
                dh = _dedup_hash(dt.date(), r.get("description", ""), r["amount"])
                txn_type = str(r.get("transaction_type", "expense")).lower()
                cat_type = "income" if txn_type == "income" else "expense"
                db_type  = "credit" if txn_type == "income" else "debit"
                result = conn.execute(
                    text(
                        "INSERT INTO transactions "
                        "(id, user_id, date, description, amount, transaction_type, source, "
                        " year, month, month_name, week, year_month, category, category_type, "
                        " payment_mode, dedup_hash, created_at) "
                        "VALUES "
                        "(:id, :uid, :date, :desc, :amt, :tt, 'manual', "
                        " :yr, :mo, :mn, :wk, :ym, :cat, :ct, :pm, :dh, :ca) "
                        "ON CONFLICT (user_id, dedup_hash) DO NOTHING"
                    ),
                    {
                        "id":   str(r.get("id", uuid.uuid4())),
                        "uid":  user_id,
                        "date": dt.date(),
                        "desc": str(r.get("description", "")).strip(),
                        "amt":  float(r["amount"]),
                        "tt":   db_type,
                        "yr":   dt.year,
                        "mo":   dt.month,
                        "mn":   dt.strftime("%B"),
                        "wk":   int(dt.isocalendar().week),
                        "ym":   dt.to_period("M").strftime("%Y-%m"),
                        "cat":  r.get("category") or None,
                        "ct":   cat_type,
                        "pm":   r.get("payment_mode") or None,
                        "dh":   dh,
                        "ca":   r.get("created_at", datetime.now().isoformat()),
                    },
                )
                inserted += result.rowcount
            except Exception as e:
                print(f"  WARN: Manual row skipped: {e}")
        total += inserted
        print(f"  {csv_path.name}: {inserted}/{len(df)} rows inserted")
    print(f"  Total manual rows inserted: {total}")
    return total


# ------------------------------------------------------------------ #
#  STEP 8 — GOALS                                                     #
# ------------------------------------------------------------------ #
def step_goals(conn) -> int:
    print("Step 8: Migrating savings goals …")
    goals_dir = ROOT / "data" / "goals"
    if not goals_dir.exists():
        print("  No goals directory — skipping.")
        return 0
    total = 0
    for gf in goals_dir.glob("*.json"):
        user_id = gf.stem
        try:
            data = json.loads(gf.read_text())
            goals = data.get("goals", [])
        except Exception:
            continue
        for g in goals:
            conn.execute(
                text(
                    "INSERT INTO savings_goals "
                    "(id, user_id, goal_type, name, category, amount, "
                    " timeframe_months, timeframe_label, start_date, created_at) "
                    "VALUES (:id, :uid, :gt, :name, :cat, :amt, :tm, :tl, :sd, :ca) "
                    "ON CONFLICT DO NOTHING"
                ),
                {
                    "id":   g.get("id", str(uuid.uuid4())),
                    "uid":  user_id,
                    "gt":   g.get("goal_type", "spending_cap"),
                    "name": g.get("name"),
                    "cat":  g.get("category", "Misc"),
                    "amt":  float(g.get("amount", 0)),
                    "tm":   int(g.get("timeframe_months", 1)),
                    "tl":   g.get("timeframe_label", "1 Month"),
                    "sd":   g.get("start_date", datetime.now().date().isoformat()),
                    "ca":   g.get("created_at", datetime.now().isoformat()),
                },
            )
            total += 1
    print(f"  {total} goal(s) migrated.")
    return total


# ------------------------------------------------------------------ #
#  STEP 9 — BUDGETS                                                   #
# ------------------------------------------------------------------ #
def step_budgets(conn) -> int:
    print("Step 9: Migrating budgets (inserting per-user rows) …")
    budgets_file = ROOT / "config" / "budgets.yaml"
    if not budgets_file.exists():
        print("  No budgets.yaml — skipping.")
        return 0
    with open(budgets_file) as f:
        data = yaml.safe_load(f) or {}
    budgets = data.get("budgets", {})

    # Get all user ids
    user_ids = [str(r[0]) for r in conn.execute(text("SELECT id FROM users")).fetchall()]
    count = 0
    for uid in user_ids:
        for cat, amt in budgets.items():
            conn.execute(
                text(
                    "INSERT INTO budgets (id, user_id, category, monthly_limit) "
                    "VALUES (:id, :uid, :cat, :amt) "
                    "ON CONFLICT (user_id, category) DO NOTHING"
                ),
                {"id": str(uuid.uuid4()), "uid": uid, "cat": cat, "amt": float(amt)},
            )
            count += 1
    print(f"  {count} budget row(s) inserted.")
    return count


# ------------------------------------------------------------------ #
#  STEP 10 — REFRESH VIEWS                                            #
# ------------------------------------------------------------------ #
def step_refresh_views(conn) -> None:
    print("Step 10: Refreshing materialized views …")
    for view in (
        "mv_monthly_summary",
        "mv_category_totals",
        "mv_top_merchants",
        "mv_monthly_totals",
        "mv_income_summary",
    ):
        try:
            conn.execute(text(f"REFRESH MATERIALIZED VIEW CONCURRENTLY {view}"))
            print(f"  Refreshed {view}")
        except Exception as e:
            print(f"  WARN: Could not refresh {view}: {e}")


# ------------------------------------------------------------------ #
#  STEP 11 — VERIFY ROW COUNTS                                        #
# ------------------------------------------------------------------ #
def step_verify(conn) -> None:
    print("Step 11: Verifying row counts …")
    db_txn_count = conn.execute(text("SELECT COUNT(*) FROM transactions")).scalar()
    db_user_count = conn.execute(text("SELECT COUNT(*) FROM users")).scalar()
    print(f"  DB users: {db_user_count}")
    print(f"  DB transactions: {db_txn_count}")

    # Count source file rows
    file_txn_count = 0
    for user_dir in (ROOT / "data" / "silver").glob("*/"):
        for csv_path in user_dir.glob("silver_*.csv"):
            try:
                file_txn_count += len(_read_enc_df(csv_path))
            except Exception:
                pass
    for csv_path in (ROOT / "data" / "manual").glob("*_manual.csv"):
        try:
            file_txn_count += len(_read_enc_df(csv_path))
        except Exception:
            pass
    print(f"  Source file transactions: {file_txn_count}")
    if file_txn_count > 0 and db_txn_count < file_txn_count:
        diff = file_txn_count - db_txn_count
        print(f"  WARN: {diff} row(s) in files not in DB (likely dedup'd or errored — check logs)")
    else:
        print("  Row count OK.")


# ------------------------------------------------------------------ #
#  MAIN                                                               #
# ------------------------------------------------------------------ #
if __name__ == "__main__":
    print("=" * 60)
    print("SpendTrail — PostgreSQL Migration")
    print("=" * 60)

    with engine.begin() as conn:
        step_schema(conn)
        step_users(conn)
        step_login_attempts(conn)
        step_sessions(conn)
        upload_map = step_uploads(conn)
        step_silver(conn, upload_map)
        step_manual(conn)
        step_goals(conn)
        step_budgets(conn)
        step_refresh_views(conn)
        step_verify(conn)

    print("=" * 60)
    print("Migration complete.")
    print("=" * 60)

"""
One-off: remove synthetic test users that leaked into a database.

Targets ONLY rows whose email ends in '@test.local' — the pattern produced by
tests/conftest.py make_user(). Your real account (e.g. @icloud.com) is never matched.
Deleting a user CASCADEs to their transactions/uploads (FK ON DELETE CASCADE).

Safe by design:
  * shows counts first,
  * requires you to type DELETE to confirm,
  * runs in one transaction and asserts your REAL users/transactions are unchanged.

Usage:
    source .venv/bin/activate
    python scripts/cleanup_test_users.py
"""
import os
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

PATTERN = "%@test.local"

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))
url = os.environ["AZURE_POSTGRES_URL"]
host = url.split("@")[-1].split("/")[0]
print(f"Target database host: {host}\n")

eng = create_engine(url)
with eng.connect() as c:
    synth = c.execute(text("SELECT count(*) FROM users WHERE email LIKE :p"), {"p": PATTERN}).scalar()
    synth_txns = c.execute(text(
        "SELECT count(*) FROM transactions WHERE user_id IN "
        "(SELECT id FROM users WHERE email LIKE :p)"), {"p": PATTERN}).scalar()
    real = c.execute(text("SELECT count(*) FROM users WHERE email NOT LIKE :p"), {"p": PATTERN}).scalar()
    real_txns = c.execute(text(
        "SELECT count(*) FROM transactions WHERE user_id IN "
        "(SELECT id FROM users WHERE email NOT LIKE :p)"), {"p": PATTERN}).scalar()

print(f"  Synthetic users (email LIKE '{PATTERN}'): {synth}  (their transactions: {synth_txns})")
print(f"  Real users (everything else):            {real}  (their transactions: {real_txns})")

if synth == 0:
    print("\nNothing to delete. Done.")
    raise SystemExit(0)

print(f"\nThis will DELETE {synth} synthetic user(s) and their {synth_txns} transaction(s).")
print("Your real users/transactions will be left untouched.")
ans = input("Type DELETE to proceed (anything else aborts): ").strip()
if ans != "DELETE":
    print("Aborted. No changes made.")
    raise SystemExit(0)

with eng.begin() as c:
    deleted = c.execute(text("DELETE FROM users WHERE email LIKE :p"), {"p": PATTERN}).rowcount
    real_after = c.execute(text("SELECT count(*) FROM users WHERE email NOT LIKE :p"), {"p": PATTERN}).scalar()
    real_txns_after = c.execute(text(
        "SELECT count(*) FROM transactions WHERE user_id IN "
        "(SELECT id FROM users WHERE email NOT LIKE :p)"), {"p": PATTERN}).scalar()
    assert real_after == real and real_txns_after == real_txns, (
        f"REAL DATA CHANGED (users {real}->{real_after}, txns {real_txns}->{real_txns_after}) "
        f"— transaction will roll back!")
    print(f"\nDeleted {deleted} synthetic user(s).")
    print(f"Real users unchanged: {real_after} | real transactions unchanged: {real_txns_after}")

print("Cleanup complete.")

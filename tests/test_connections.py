"""
Tests for the connections layer (TC02, ADR 0002):
  - pipeline.crypto string/JSON encryption helpers,
  - connection_repo credential encryption (creds encrypted at rest, never leaked),
  - transaction_repo.upsert_connector_batch row mapping + dedup-hash stability.

DB is mocked (matching the suite's get_conn convention) — no Postgres required.
"""

import sys
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from pipeline import crypto
from database.repos import connection_repo, transaction_repo


# ------------------------------------------------------------------ #
#  crypto helpers                                                     #
# ------------------------------------------------------------------ #
def test_encrypt_str_roundtrip():
    assert crypto.decrypt_str(crypto.encrypt_str("hello ünïçode")) == "hello ünïçode"


def test_encrypt_str_is_not_plaintext():
    token = crypto.encrypt_str("super-secret-token")
    assert "super-secret-token" not in token


def test_encrypt_json_roundtrip():
    obj = {"api_key": "ABC123", "scopes": ["read"], "n": 7}
    assert crypto.decrypt_json(crypto.encrypt_json(obj)) == obj


def test_encrypt_json_ciphertext_hides_values():
    token = crypto.encrypt_json({"api_key": "ABC123"})
    assert "ABC123" not in token


def test_get_fernet_refuses_ephemeral_key_in_prod(monkeypatch):
    """Prod must NOT silently generate an ephemeral key (would lose creds on restart)."""
    monkeypatch.setenv("RUN_MODE", "prod")
    monkeypatch.delenv("SPENDTRAIL_ENCRYPTION_KEY", raising=False)
    monkeypatch.delenv("APP_ENCRYPTION_KEY", raising=False)   # alias also cleared
    monkeypatch.delenv("AZURE_KEY_VAULT_URL", raising=False)
    monkeypatch.setattr(crypto, "_fernet", None)           # force re-init
    monkeypatch.setattr(crypto, "load_dotenv", lambda *a, **k: None)  # don't reload .env
    # Patch get_secret to return empty (simulates KV not configured)
    from unittest.mock import patch
    with patch("core.key_vault.get_secret", return_value=""):
        with pytest.raises(RuntimeError, match="Refusing to auto-generate"):
            crypto._get_fernet()


# ------------------------------------------------------------------ #
#  connection_repo — credential encryption                           #
# ------------------------------------------------------------------ #
class _RecordingConn:
    """Mock connection that records execute() calls and returns a queued row."""

    def __init__(self, fetch_rows=None):
        self.calls = []
        self._fetch = list(fetch_rows or [])

    def execute(self, statement, params=None):
        self.calls.append((str(statement), params or {}))
        result = MagicMock()
        result.fetchone.return_value = self._fetch.pop(0) if self._fetch else None
        result.rowcount = 1
        return result


def test_create_connection_encrypts_credentials():
    creds = {"access_token": "tok-xyz", "refresh_token": "ref-abc"}
    conn = _RecordingConn(fetch_rows=[None])  # get_connection lookup → None is fine

    connection_repo.create_connection(
        conn, user_id="u1", provider="splitwise",
        display_name="My Splitwise", credentials=creds,
    )

    insert_sql, params = conn.calls[0]
    assert "INSERT INTO connections" in insert_sql
    ce = params["ce"]
    # Stored value is ciphertext, not the raw secret…
    assert "tok-xyz" not in ce and "ref-abc" not in ce
    # …and it decrypts back to the original creds.
    assert crypto.decrypt_json(ce) == creds


def test_create_connection_without_credentials_stores_null():
    conn = _RecordingConn(fetch_rows=[None])
    connection_repo.create_connection(
        conn, user_id="u1", provider="crypto_wallet", credentials=None,
    )
    _, params = conn.calls[0]
    assert params["ce"] is None


def test_create_connection_rejects_bad_status():
    conn = _RecordingConn()
    with pytest.raises(ValueError, match="status"):
        connection_repo.create_connection(
            conn, user_id="u1", provider="splitwise", status="bogus",
        )


def test_create_connection_rejects_empty_provider():
    conn = _RecordingConn()
    with pytest.raises(ValueError, match="provider"):
        connection_repo.create_connection(conn, user_id="u1", provider="  ")


def _fake_row(**over):
    base = dict(
        id="conn-1", provider="splitwise", display_name="X", status="active",
        credentials_enc="cipher", sync_cursor=None, last_synced_at=None,
        last_error=None, sync_lookback_days=90,
        created_at=datetime(2026, 6, 1), updated_at=datetime(2026, 6, 1),
    )
    base.update(over)
    return SimpleNamespace(**base)


def test_row_to_dict_never_leaks_credentials():
    d = connection_repo._row_to_dict(_fake_row(credentials_enc="SECRET_CIPHER"))
    assert "credentials_enc" not in d
    assert "credentials" not in d
    assert d["has_credentials"] is True


def test_row_to_dict_has_credentials_false_when_null():
    d = connection_repo._row_to_dict(_fake_row(credentials_enc=None))
    assert d["has_credentials"] is False


def test_get_credentials_decrypts():
    creds = {"key": "v"}
    row = SimpleNamespace(credentials_enc=crypto.encrypt_json(creds))
    conn = _RecordingConn(fetch_rows=[row])
    assert connection_repo.get_credentials(conn, "u1", "conn-1") == creds


def test_get_credentials_none_for_secretless():
    conn = _RecordingConn(fetch_rows=[SimpleNamespace(credentials_enc=None)])
    assert connection_repo.get_credentials(conn, "u1", "conn-1") is None


def test_get_credentials_missing_raises():
    conn = _RecordingConn(fetch_rows=[None])
    with pytest.raises(KeyError):
        connection_repo.get_credentials(conn, "u1", "missing")


# ------------------------------------------------------------------ #
#  connection_repo — update_sync_state last_error semantics          #
# ------------------------------------------------------------------ #
def test_update_sync_state_success_clears_error():
    conn = _RecordingConn()
    connection_repo.update_sync_state(
        conn, "u1", "conn-1", cursor="c2", last_synced_at=datetime(2026, 6, 2),
    )
    sql, params = conn.calls[0]
    assert "last_error = NULL" in sql
    assert params["cur"] == "c2"


def test_update_sync_state_records_failure():
    conn = _RecordingConn()
    connection_repo.update_sync_state(conn, "u1", "conn-1", status="error", last_error="boom")
    sql, params = conn.calls[0]
    assert "last_error = :err" in sql
    assert params["err"] == "boom"
    assert params["st"] == "error"


def test_update_sync_state_none_leaves_error_untouched():
    conn = _RecordingConn()
    connection_repo.update_sync_state(conn, "u1", "conn-1", cursor="c3", last_error=None)
    sql, _ = conn.calls[0]
    assert "last_error" not in sql


# ------------------------------------------------------------------ #
#  transaction_repo — connector upsert                               #
# ------------------------------------------------------------------ #
def test_connector_dedup_hash_stable_and_distinct():
    h1 = transaction_repo._connector_dedup_hash("splitwise", "exp-1")
    h2 = transaction_repo._connector_dedup_hash("splitwise", "exp-1")
    h3 = transaction_repo._connector_dedup_hash("splitwise", "exp-2")
    assert h1 == h2 and h1 != h3


def _upsert_conn(inserted_flags):
    """Conn whose upsert RETURNING yields the given inserted/updated booleans."""
    conn = _RecordingConn(
        fetch_rows=[SimpleNamespace(inserted=flag) for flag in inserted_flags]
    )
    return conn


def test_upsert_connector_batch_counts_inserts_and_updates():
    conn = _upsert_conn([True, False, True])
    txns = [
        {"external_id": f"e{i}", "date": date(2026, 6, 1), "description": f"d{i}",
         "amount": 10.0 + i, "transaction_type": "debit"}
        for i in range(3)
    ]
    out = transaction_repo.upsert_connector_batch(conn, "u1", "conn-1", "splitwise", txns)
    assert out == {"inserted": 2, "updated": 1}


def test_upsert_uses_partial_conflict_target():
    conn = _upsert_conn([True])
    transaction_repo.upsert_connector_batch(
        conn, "u1", "conn-1", "crypto_exchange",
        [{"external_id": "trade-1", "date": date(2026, 6, 1),
          "description": "BTC buy", "amount": 500.0, "transaction_type": "debit"}],
    )
    sql, params = conn.calls[0]
    assert "ON CONFLICT (user_id, source, external_id) WHERE external_id IS NOT NULL" in sql
    assert "DO UPDATE SET" in sql
    assert params["ext"] == "trade-1"
    assert params["source"] == "crypto_exchange"
    assert params["dh"] == transaction_repo._connector_dedup_hash("crypto_exchange", "trade-1")


def test_upsert_derives_date_columns():
    conn = _upsert_conn([True])
    transaction_repo.upsert_connector_batch(
        conn, "u1", "conn-1", "splitwise",
        [{"external_id": "e1", "date": date(2026, 3, 15),
          "description": "x", "amount": 9.0, "transaction_type": "credit"}],
    )
    _, params = conn.calls[0]
    assert params["year"] == 2026 and params["month"] == 3
    assert params["ym"] == "2026-03"
    assert params["mname"] == "March"


def test_upsert_rejects_blank_external_id():
    conn = _upsert_conn([])
    with pytest.raises(ValueError, match="external_id"):
        transaction_repo.upsert_connector_batch(
            conn, "u1", "conn-1", "splitwise",
            [{"external_id": "  ", "date": date(2026, 6, 1),
              "description": "x", "amount": 1.0}],
        )

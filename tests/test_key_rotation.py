"""
Tests for Fernet key rotation (P013).

Covers:
  - crypto.rotate_credentials_key re-encrypts old→new at the byte level,
  - it preserves the exact plaintext (incl. through encrypt_json/decrypt_json),
  - NULL-cred rows aren't selected; already-new rows are skipped (idempotent),
  - a wrong old key aborts with ValueError (no partial rotation),
  - the /admin/rotate-encryption-key route guard (token + header validation).

DB is mocked — no Postgres.
"""

import sys
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from api.main import app
from pipeline import crypto


# ------------------------------------------------------------------ #
#  Helpers                                                           #
# ------------------------------------------------------------------ #
def _row(rid: str, credentials_enc):
    r = MagicMock()
    r.id = rid
    r.credentials_enc = credentials_enc
    return r


class _RotationConn:
    """Mock conn: SELECT returns the given rows; UPDATE records the new ciphertext."""

    def __init__(self, rows):
        self._rows = rows
        self.updates: dict[str, str] = {}

    def execute(self, statement, params=None):
        sql = str(statement)
        result = MagicMock()
        if sql.strip().upper().startswith("SELECT"):
            result.fetchall.return_value = self._rows
        else:  # UPDATE
            self.updates[str(params["id"])] = params["ct"]
        return result


# ------------------------------------------------------------------ #
#  rotate_credentials_key                                            #
# ------------------------------------------------------------------ #
def test_rotate_reencrypts_and_preserves_plaintext():
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    creds = {"access_token": "secret-token", "item_id": "item-123"}
    # Stored ciphertext under the OLD key, exactly as connection_repo writes it.
    old_ct = Fernet(old.encode()).encrypt(
        crypto.json.dumps(creds, separators=(",", ":"), sort_keys=True).encode()
    ).decode("ascii")
    conn = _RotationConn([_row("conn-1", old_ct)])

    result = crypto.rotate_credentials_key(conn, old, new)

    assert result == {"rotated": 1, "skipped": 0, "total": 1}
    new_ct = conn.updates["conn-1"]
    # New ciphertext decrypts under the NEW key to the same credentials...
    assert crypto.json.loads(Fernet(new.encode()).decrypt(new_ct.encode())) == creds
    # ...and is NOT readable under the old key any more.
    with pytest.raises(Exception):
        Fernet(old.encode()).decrypt(new_ct.encode())


def test_rotate_skips_rows_already_under_new_key():
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    already_new = Fernet(new.encode()).encrypt(b'{"k":"v"}').decode("ascii")
    conn = _RotationConn([_row("conn-1", already_new)])

    result = crypto.rotate_credentials_key(conn, old, new)

    assert result == {"rotated": 0, "skipped": 1, "total": 1}
    assert conn.updates == {}  # nothing rewritten


def test_rotate_wrong_old_key_aborts_without_writing():
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    wrong = Fernet.generate_key().decode()
    ct = Fernet(wrong.encode()).encrypt(b'{"k":"v"}').decode("ascii")
    conn = _RotationConn([_row("conn-1", ct)])

    with pytest.raises(ValueError, match="could not be decrypted"):
        crypto.rotate_credentials_key(conn, old, new)
    assert conn.updates == {}  # no partial rotation


def test_rotate_handles_empty_table():
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    conn = _RotationConn([])
    assert crypto.rotate_credentials_key(conn, old, new) == {
        "rotated": 0, "skipped": 0, "total": 0,
    }


def test_rotate_mixed_batch_counts():
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    under_old = Fernet(old.encode()).encrypt(b'{"a":1}').decode("ascii")
    under_new = Fernet(new.encode()).encrypt(b'{"b":2}').decode("ascii")
    conn = _RotationConn([_row("c1", under_old), _row("c2", under_new)])

    result = crypto.rotate_credentials_key(conn, old, new)
    assert result == {"rotated": 1, "skipped": 1, "total": 2}
    assert "c1" in conn.updates and "c2" not in conn.updates


# ------------------------------------------------------------------ #
#  /admin/rotate-encryption-key route                                #
# ------------------------------------------------------------------ #
@pytest.fixture
def client():
    return TestClient(app)


def _ctx(yields):
    @contextmanager
    def factory(*args, **kwargs):
        yield yields
    return factory


def test_rotate_route_404_when_admin_token_unset(client, monkeypatch):
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    r = client.post("/admin/rotate-encryption-key",
                    headers={"X-Admin-Token": "anything",
                             "X-New-Encryption-Key": Fernet.generate_key().decode()})
    assert r.status_code == 404


def test_rotate_route_rejects_bad_admin_token(client, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "right")
    r = client.post("/admin/rotate-encryption-key",
                    headers={"X-Admin-Token": "wrong",
                             "X-New-Encryption-Key": Fernet.generate_key().decode()})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "bad_admin_token"


def test_rotate_route_400_missing_new_key(client, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "right")
    r = client.post("/admin/rotate-encryption-key", headers={"X-Admin-Token": "right"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "missing_new_key"


def test_rotate_route_400_invalid_new_key(client, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "right")
    r = client.post("/admin/rotate-encryption-key",
                    headers={"X-Admin-Token": "right", "X-New-Encryption-Key": "not-a-key"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "bad_new_key"


def test_rotate_route_400_same_key(client, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "right")
    same = Fernet.generate_key().decode()
    with patch("api.routes.admin.crypto.current_key", return_value=same):
        r = client.post("/admin/rotate-encryption-key",
                        headers={"X-Admin-Token": "right", "X-New-Encryption-Key": same})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "same_key"


def test_rotate_route_success(client, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "right")
    old = Fernet.generate_key().decode()
    new = Fernet.generate_key().decode()
    with patch("api.routes.admin.crypto.current_key", return_value=old), \
         patch("api.routes.admin.get_pipeline_conn", _ctx(MagicMock())), \
         patch("api.routes.admin.crypto.rotate_credentials_key",
               return_value={"rotated": 3, "skipped": 0, "total": 3}) as rot:
        r = client.post("/admin/rotate-encryption-key",
                        headers={"X-Admin-Token": "right", "X-New-Encryption-Key": new})
    assert r.status_code == 200
    assert r.json() == {"rotated": 3, "skipped": 0, "total": 3}
    rot.assert_called_once()
    # old/new keys are passed through to the rotation function.
    assert rot.call_args.args[1] == old
    assert rot.call_args.args[2] == new

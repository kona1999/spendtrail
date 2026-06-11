"""
SpendTrail — Encryption at rest.

Uses Fernet symmetric encryption (AES-128-CBC + HMAC-SHA256).
The key is stored in .env as SPENDTRAIL_ENCRYPTION_KEY.
If the key does not exist on first run, one is auto-generated and appended to .env.

Usage:
    from pipeline.crypto import read_df, write_df, read_json, write_json
"""

import json
import os
from io import StringIO
from pathlib import Path

import pandas as pd
from cryptography.fernet import Fernet, InvalidToken
from dotenv import load_dotenv
from sqlalchemy import text

_ENV_FILE = Path(__file__).parent.parent / ".env"

# Fernet key for file/credential encryption — stored directly as a Fernet key.
# Separate from APP_ENCRYPTION_KEY (a plain password used by user_repo for
# SHA-256-derived field encryption — different secret, different KV entry).
_KEY_VAR        = "SPENDTRAIL_ENCRYPTION_KEY"
_KEY_VAR_LEGACY = "APP_ENCRYPTION_KEY"   # accepted as alias for migration
_KV_SECRET_NAME = "SPENDTRAIL-ENCRYPTION-KEY"

_fernet: Fernet | None = None   # module-level cache


def _resolve_key() -> str:
    """
    Resolve the active Fernet key string: Key Vault → env → (dev only) generate.

    Returns the key as a string (the same value Fernet was built from). Used by
    `_get_fernet()` and by `current_key()` (the rotation runbook seeds the OLD
    key from here).
    """
    load_dotenv(_ENV_FILE, override=False)

    # Prefer Key Vault when AZURE_KEY_VAULT_URL is configured.
    from core.key_vault import get_secret  # lazy to avoid circular imports
    key = get_secret(_KV_SECRET_NAME, env_fallback=_KEY_VAR)

    # Legacy alias — local .env files may still use SPENDTRAIL_ENCRYPTION_KEY.
    if not key:
        key = os.getenv(_KEY_VAR_LEGACY, "").strip()

    if not key:
        # In prod (containers), NEVER silently generate: an ephemeral key is lost
        # on every restart/redeploy, making all previously-encrypted data (e.g.
        # connector credentials) undecryptable. Fail loud so it's set explicitly.
        if os.getenv("RUN_MODE", "dev").strip().lower() == "prod":
            raise RuntimeError(
                f"{_KEY_VAR} is not set and Key Vault is not configured. "
                "Refusing to auto-generate an ephemeral encryption key in prod — "
                "it would silently destroy previously encrypted data on restart. "
                "Set AZURE_KEY_VAULT_URL (Key Vault secret SPENDTRAIL-ENCRYPTION-KEY) "
                f"+ grant Managed Identity access, or set {_KEY_VAR} in App Service "
                "configuration."
            )
        # Dev/local only — generate a key and persist it to .env.
        key = Fernet.generate_key().decode()
        with open(_ENV_FILE, "a") as f:
            f.write(f"\n# Data encryption key — DO NOT SHARE OR DELETE\n{_KEY_VAR}={key}\n")
        os.environ[_KEY_VAR] = key

    return key


def _get_fernet() -> Fernet:
    global _fernet
    if _fernet is not None:
        return _fernet
    _fernet = Fernet(_resolve_key().encode())
    return _fernet


def current_key() -> str:
    """
    The active Fernet key string. The rotation runbook (P013) uses this to seed
    the OLD key when re-encrypting credentials — see rotate_credentials_key().
    """
    return _resolve_key()


# ------------------------------------------------------------------ #
#  LOW-LEVEL                                                           #
# ------------------------------------------------------------------ #
def encrypt_bytes(data: bytes) -> bytes:
    return _get_fernet().encrypt(data)


def decrypt_bytes(data: bytes) -> bytes:
    return _get_fernet().decrypt(data)


def encrypt_str(text: str) -> str:
    """Encrypt a UTF-8 string → urlsafe-base64 ciphertext (safe to store as TEXT)."""
    return encrypt_bytes(text.encode("utf-8")).decode("ascii")


def decrypt_str(token: str) -> str:
    """Inverse of encrypt_str. Raises cryptography.fernet.InvalidToken on tamper/wrong key."""
    return decrypt_bytes(token.encode("ascii")).decode("utf-8")


def encrypt_json(obj) -> str:
    """Encrypt a JSON-serializable object (e.g. a credentials dict) → ciphertext string."""
    return encrypt_str(json.dumps(obj, separators=(",", ":"), sort_keys=True))


def decrypt_json(token: str):
    """Inverse of encrypt_json → the original object."""
    return json.loads(decrypt_str(token))


# ------------------------------------------------------------------ #
#  JSON FILES                                                          #
# ------------------------------------------------------------------ #
def read_json(path: Path, default=None) -> dict | list:
    """Read and decrypt a JSON file. Falls back to plaintext on legacy unencrypted files."""
    if default is None:
        default = {}
    if not path.exists():
        return default
    raw = path.read_bytes()
    try:
        return json.loads(decrypt_bytes(raw).decode())
    except (InvalidToken, Exception):
        # Legacy plaintext fallback — re-save encrypted on next write
        try:
            return json.loads(raw.decode())
        except Exception:
            return default


def write_json(data: dict | list, path: Path) -> None:
    """Encrypt and write a JSON file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encrypt_bytes(json.dumps(data, indent=2).encode()))


# ------------------------------------------------------------------ #
#  CSV / DATAFRAME FILES                                               #
# ------------------------------------------------------------------ #
def read_df(path: Path, **kwargs) -> pd.DataFrame:
    """Read and decrypt a CSV file into a DataFrame. Falls back to plaintext."""
    if not path.exists():
        return pd.DataFrame()
    raw = path.read_bytes()
    try:
        csv_str = decrypt_bytes(raw).decode()
        return pd.read_csv(StringIO(csv_str), **kwargs)
    except (InvalidToken, Exception):
        # Legacy plaintext fallback
        try:
            return pd.read_csv(StringIO(raw.decode()), **kwargs)
        except Exception:
            return pd.DataFrame()


def write_df(df: pd.DataFrame, path: Path) -> None:
    """Encrypt and write a DataFrame as CSV."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encrypt_bytes(df.to_csv(index=False).encode()))


# ------------------------------------------------------------------ #
#  KEY ROTATION (P013)                                                #
# ------------------------------------------------------------------ #
def rotate_credentials_key(conn, old_key: str, new_key: str) -> dict[str, int]:
    """
    Re-encrypt every ``connections.credentials_enc`` from *old_key* → *new_key*,
    inside the caller's transaction (all-or-nothing — if any row fails, the whole
    UPDATE set rolls back so we never half-rotate).

    Works at the byte level: decrypt the stored Fernet token with the old key and
    re-encrypt the raw bytes with the new key. No JSON round-trip, so the exact
    plaintext is preserved regardless of its shape. NULL-credential rows (e.g. a
    public crypto wallet) are skipped — there's nothing to rotate.

    Idempotent-safe: a row that is already readable under *new_key* (e.g. left
    over from an interrupted prior run) is counted as ``skipped`` rather than
    re-wrapped. A row that decrypts under NEITHER key aborts the rotation — that
    means *old_key* is wrong and continuing would silently lose data.

    Returns ``{"rotated", "skipped", "total"}``.
    """
    f_old = Fernet(old_key.encode())
    f_new = Fernet(new_key.encode())

    rows = conn.execute(
        text(
            "SELECT id, credentials_enc FROM connections "
            "WHERE credentials_enc IS NOT NULL"
        )
    ).fetchall()

    rotated = skipped = 0
    for row in rows:
        token = row.credentials_enc.encode("ascii")
        try:
            plaintext = f_old.decrypt(token)
        except InvalidToken:
            # Not readable under the old key. If it's already under the new key,
            # a previous (interrupted) rotation got here first — leave it. If not,
            # the supplied old key is wrong: abort rather than corrupt the table.
            try:
                f_new.decrypt(token)
                skipped += 1
                continue
            except InvalidToken:
                raise ValueError(
                    f"connection {row.id} could not be decrypted with the provided "
                    "old key — refusing to partially rotate. No rows were changed."
                )
        new_token = f_new.encrypt(plaintext).decode("ascii")
        conn.execute(
            text(
                "UPDATE connections SET credentials_enc = :ct, updated_at = now() "
                "WHERE id = :id"
            ),
            {"ct": new_token, "id": str(row.id)},
        )
        rotated += 1

    return {"rotated": rotated, "skipped": skipped, "total": len(rows)}

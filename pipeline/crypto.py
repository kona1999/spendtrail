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

_ENV_FILE = Path(__file__).parent.parent / ".env"

# Fernet key for file/credential encryption — stored directly as a Fernet key.
# Separate from APP_ENCRYPTION_KEY (a plain password used by user_repo for
# SHA-256-derived field encryption — different secret, different KV entry).
_KEY_VAR        = "SPENDTRAIL_ENCRYPTION_KEY"
_KEY_VAR_LEGACY = "APP_ENCRYPTION_KEY"   # accepted as alias for migration
_KV_SECRET_NAME = "SPENDTRAIL-ENCRYPTION-KEY"

_fernet: Fernet | None = None   # module-level cache


def _get_fernet() -> Fernet:
    global _fernet
    if _fernet is not None:
        return _fernet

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

    _fernet = Fernet(key.encode())
    return _fernet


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

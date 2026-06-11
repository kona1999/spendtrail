"""
Azure Key Vault secret loader (P005).

Usage:
    from core.key_vault import get_secret

    key = get_secret("APP-ENCRYPTION-KEY", env_fallback="APP_ENCRYPTION_KEY")

If AZURE_KEY_VAULT_URL is set, secrets are fetched from Key Vault using
DefaultAzureCredential (Managed Identity in App Service, az login locally).
Results are cached in-process — Key Vault is only called once per secret per
process lifetime.

If AZURE_KEY_VAULT_URL is not set, get_secret() falls through to the
env_fallback variable, keeping local dev unchanged.
"""

from __future__ import annotations

import logging
import os
from functools import lru_cache

logger = logging.getLogger(__name__)

_KV_URL_VAR = "AZURE_KEY_VAULT_URL"

# Lazily imported so the SDK is only required when Key Vault is configured.
_client = None
_client_tried = False


def _get_client():
    """Return a SecretClient, or None if Key Vault is not configured."""
    global _client, _client_tried
    if _client_tried:
        return _client
    _client_tried = True

    url = os.getenv(_KV_URL_VAR, "").strip()
    if not url:
        return None

    try:
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.secrets import SecretClient

        _client = SecretClient(vault_url=url, credential=DefaultAzureCredential())
        logger.info("key_vault: connected to %s", url)
    except ImportError:
        logger.warning(
            "key_vault: AZURE_KEY_VAULT_URL is set but azure-keyvault-secrets / "
            "azure-identity are not installed — falling back to env vars."
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("key_vault: could not create SecretClient: %s", exc)

    return _client


@lru_cache(maxsize=64)
def _fetch_from_kv(secret_name: str) -> str | None:
    """Fetch *secret_name* from Key Vault (cached after first call)."""
    client = _get_client()
    if client is None:
        return None
    try:
        return client.get_secret(secret_name).value
    except Exception as exc:  # noqa: BLE001
        logger.warning("key_vault: could not fetch secret %r: %s", secret_name, exc)
        return None


def get_secret(kv_name: str, env_fallback: str | None = None) -> str:
    """
    Return a secret value, preferring Key Vault over env vars.

    Args:
        kv_name:      Secret name in Azure Key Vault (e.g. "APP-ENCRYPTION-KEY").
        env_fallback: Env var name to try when KV is not configured or the
                      secret is absent (e.g. "APP_ENCRYPTION_KEY").

    Returns:
        The secret value (possibly empty string — callers must validate).
    """
    # 1. Try Key Vault
    value = _fetch_from_kv(kv_name)
    if value:
        return value

    # 2. Fall back to environment variable
    if env_fallback:
        return os.getenv(env_fallback, "").strip()

    return ""

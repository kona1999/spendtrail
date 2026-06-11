"""
Tests for core/key_vault.py (P005).

All tests run without an Azure connection — they patch the SDK at import time
so the module under test never needs real credentials.
"""
import importlib
import os
import sys
from unittest.mock import MagicMock, patch


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _reload_kv():
    """Force-reimport core.key_vault so module-level state is reset."""
    for mod in list(sys.modules):
        if "core.key_vault" in mod:
            del sys.modules[mod]
    import core.key_vault  # noqa: F401
    return importlib.import_module("core.key_vault")


# ---------------------------------------------------------------------------
# Tests: get_secret() fallback behaviour (no KV URL set)
# ---------------------------------------------------------------------------

def test_get_secret_falls_back_to_env_when_no_kv_url(monkeypatch):
    monkeypatch.delenv("AZURE_KEY_VAULT_URL", raising=False)
    monkeypatch.setenv("APP_ENCRYPTION_KEY", "env-value-xyz")

    kv = _reload_kv()
    assert kv.get_secret("APP-ENCRYPTION-KEY", env_fallback="APP_ENCRYPTION_KEY") == "env-value-xyz"


def test_get_secret_returns_empty_when_no_kv_and_no_env(monkeypatch):
    monkeypatch.delenv("AZURE_KEY_VAULT_URL", raising=False)
    monkeypatch.delenv("APP_ENCRYPTION_KEY", raising=False)

    kv = _reload_kv()
    assert kv.get_secret("APP-ENCRYPTION-KEY", env_fallback="APP_ENCRYPTION_KEY") == ""


def test_get_secret_no_fallback_arg_returns_empty(monkeypatch):
    monkeypatch.delenv("AZURE_KEY_VAULT_URL", raising=False)

    kv = _reload_kv()
    assert kv.get_secret("SOME-SECRET") == ""


# ---------------------------------------------------------------------------
# Tests: Key Vault client is used when URL is set
# ---------------------------------------------------------------------------

def test_get_secret_from_key_vault(monkeypatch):
    monkeypatch.setenv("AZURE_KEY_VAULT_URL", "https://spendtrail-kv.vault.azure.net/")

    mock_secret = MagicMock()
    mock_secret.value = "kv-secret-value"

    mock_client = MagicMock()
    mock_client.get_secret.return_value = mock_secret

    mock_SecretClient = MagicMock(return_value=mock_client)
    mock_DefaultAzureCredential = MagicMock()

    with patch.dict("sys.modules", {
        "azure.identity": MagicMock(DefaultAzureCredential=mock_DefaultAzureCredential),
        "azure.keyvault.secrets": MagicMock(SecretClient=mock_SecretClient),
    }):
        kv = _reload_kv()
        result = kv.get_secret("APP-ENCRYPTION-KEY", env_fallback="APP_ENCRYPTION_KEY")

    assert result == "kv-secret-value"
    mock_client.get_secret.assert_called_once_with("APP-ENCRYPTION-KEY")


def test_get_secret_falls_back_to_env_when_kv_fetch_fails(monkeypatch):
    monkeypatch.setenv("AZURE_KEY_VAULT_URL", "https://spendtrail-kv.vault.azure.net/")
    monkeypatch.setenv("APP_ENCRYPTION_KEY", "fallback-env-value")

    mock_client = MagicMock()
    mock_client.get_secret.side_effect = Exception("KV unavailable")

    mock_SecretClient = MagicMock(return_value=mock_client)

    with patch.dict("sys.modules", {
        "azure.identity": MagicMock(DefaultAzureCredential=MagicMock()),
        "azure.keyvault.secrets": MagicMock(SecretClient=mock_SecretClient),
    }):
        kv = _reload_kv()
        result = kv.get_secret("APP-ENCRYPTION-KEY", env_fallback="APP_ENCRYPTION_KEY")

    assert result == "fallback-env-value"


def test_get_secret_falls_back_to_env_when_sdk_not_installed(monkeypatch):
    monkeypatch.setenv("AZURE_KEY_VAULT_URL", "https://spendtrail-kv.vault.azure.net/")
    monkeypatch.setenv("APP_ENCRYPTION_KEY", "env-when-no-sdk")

    # Simulate SDK not installed
    with patch.dict("sys.modules", {
        "azure.identity": None,
        "azure.keyvault.secrets": None,
    }):
        kv = _reload_kv()
        result = kv.get_secret("APP-ENCRYPTION-KEY", env_fallback="APP_ENCRYPTION_KEY")

    assert result == "env-when-no-sdk"


# ---------------------------------------------------------------------------
# Tests: crypto.py uses Key Vault path
# ---------------------------------------------------------------------------

def test_crypto_get_fernet_uses_key_vault(monkeypatch, tmp_path):
    from cryptography.fernet import Fernet

    real_key = Fernet.generate_key().decode()

    monkeypatch.setenv("AZURE_KEY_VAULT_URL", "https://spendtrail-kv.vault.azure.net/")
    monkeypatch.delenv("APP_ENCRYPTION_KEY", raising=False)
    monkeypatch.delenv("SPENDTRAIL_ENCRYPTION_KEY", raising=False)

    # Patch get_secret to return the real key
    with patch("core.key_vault.get_secret", return_value=real_key):
        # Force reimport so module-level _fernet cache is cleared
        for mod in list(sys.modules):
            if "pipeline.crypto" in mod:
                del sys.modules[mod]
        import pipeline.crypto as crypto

        # reset the module-level cache
        crypto._fernet = None
        f = crypto._get_fernet()
        assert f is not None
        # Verify encrypt/decrypt round-trip
        ciphertext = crypto.encrypt_str("hello-kv")
        assert crypto.decrypt_str(ciphertext) == "hello-kv"

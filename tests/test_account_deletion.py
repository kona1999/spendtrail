"""
Tests for GDPR account deletion (T011).

Covers: the deletion orchestrator's step ordering and partial-failure
handling, plus the DELETE /account endpoint's email-confirmation guard —
all with the DB, Azure, and Supabase layers mocked.
"""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

from api.deps.auth import current_user_id
from api.main import app


FAKE_USER = "user-del"
ACCOUNT_EMAIL = "person@example.com"


@pytest.fixture
def client():
    app.dependency_overrides[current_user_id] = lambda: FAKE_USER
    yield TestClient(app)
    app.dependency_overrides.clear()


# ──────────────────────────────────────────────────────────────────────────
#  delete_account orchestrator
# ──────────────────────────────────────────────────────────────────────────
@patch("pipeline.account_deletion.connection_repo")
@patch("dashboard.supabase_client.get_supabase_admin")
@patch("pipeline.account_deletion.AzureStorageClient")
@patch("pipeline.account_deletion.user_repo")
@patch("pipeline.account_deletion.upload_repo")
@patch("pipeline.account_deletion.get_conn")
def test_delete_account_happy_path(
    mock_conn, mock_uploads, mock_user_repo, mock_az_cls, mock_admin, mock_crepo,
):
    from pipeline import account_deletion

    mock_conn.return_value.__enter__.return_value = object()
    mock_crepo.list_connections.return_value = []   # no linked connectors
    mock_user_repo.get_auth_info.return_value = {"email": ACCOUNT_EMAIL, "supabase_id": "sb-123"}
    mock_uploads.list_uploads.return_value = [
        {"azure_bronze_blob": "bronze/2026-05/amex/x.pdf", "azure_silver_blob": "silver/user-del/s.csv"},
    ]
    mock_user_repo.delete_user.return_value = True

    az = mock_az_cls.return_value
    az.list_blobs.return_value = ["silver/user-del/s.csv", "silver/user-del/extra.csv"]

    summary = account_deletion.delete_account(FAKE_USER)

    assert summary["user_found"] is True
    assert summary["db_deleted"] is True
    assert summary["supabase_deleted"] is True
    # 3 unique blobs: bronze pdf + 2 swept silver (one dedups with upload row)
    assert summary["blobs_deleted"] == 3
    assert summary["errors"] == []
    mock_user_repo.delete_user.assert_called_once_with(
        mock_conn.return_value.__enter__.return_value, FAKE_USER, ACCOUNT_EMAIL
    )
    mock_admin.return_value.auth.admin.delete_user.assert_called_once_with("sb-123")


@patch("pipeline.account_deletion.user_repo")
@patch("pipeline.account_deletion.get_conn")
def test_delete_account_user_not_found(mock_conn, mock_user_repo):
    from pipeline import account_deletion

    mock_conn.return_value.__enter__.return_value = object()
    mock_user_repo.get_auth_info.return_value = None

    summary = account_deletion.delete_account("ghost")
    assert summary["user_found"] is False
    assert summary["db_deleted"] is False
    mock_user_repo.delete_user.assert_not_called()


@patch("pipeline.account_deletion.AzureStorageClient")
@patch("pipeline.account_deletion.user_repo")
@patch("pipeline.account_deletion.upload_repo")
@patch("pipeline.account_deletion.get_conn")
def test_delete_account_azure_failure_still_deletes_db(
    mock_conn, mock_uploads, mock_user_repo, mock_az_cls,
):
    """Azure being down must NOT block erasure of the financial data in Postgres."""
    from pipeline import account_deletion

    mock_conn.return_value.__enter__.return_value = object()
    mock_user_repo.get_auth_info.return_value = {"email": ACCOUNT_EMAIL, "supabase_id": None}
    mock_uploads.list_uploads.return_value = []
    mock_user_repo.delete_user.return_value = True
    mock_az_cls.side_effect = RuntimeError("Azure unreachable")

    summary = account_deletion.delete_account(FAKE_USER)

    assert summary["db_deleted"] is True
    assert any("azure_unavailable" in e for e in summary["errors"])
    # No supabase_id → treated as nothing to delete there.
    assert summary["supabase_deleted"] is True


@patch("dashboard.supabase_client.get_supabase_admin")
@patch("pipeline.account_deletion.AzureStorageClient")
@patch("pipeline.account_deletion.user_repo")
@patch("pipeline.account_deletion.upload_repo")
@patch("pipeline.account_deletion.get_conn")
def test_delete_account_supabase_failure_recorded(
    mock_conn, mock_uploads, mock_user_repo, mock_az_cls, mock_admin,
):
    from pipeline import account_deletion

    mock_conn.return_value.__enter__.return_value = object()
    mock_user_repo.get_auth_info.return_value = {"email": ACCOUNT_EMAIL, "supabase_id": "sb-9"}
    mock_uploads.list_uploads.return_value = []
    mock_user_repo.delete_user.return_value = True
    mock_az_cls.return_value.list_blobs.return_value = []
    mock_admin.return_value.auth.admin.delete_user.side_effect = RuntimeError("no service key")

    summary = account_deletion.delete_account(FAKE_USER)
    assert summary["db_deleted"] is True          # financial PII still erased
    assert summary["supabase_deleted"] is False
    assert any("supabase_delete" in e for e in summary["errors"])


# ──────────────────────────────────────────────────────────────────────────
#  DELETE /account endpoint
# ──────────────────────────────────────────────────────────────────────────
@patch("api.routes.account.delete_account")
@patch("api.routes.account.user_repo")
@patch("api.routes.account.get_conn")
def test_delete_endpoint_success(mock_conn, mock_user_repo, mock_del, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_user_repo.get_auth_info.return_value = {"email": ACCOUNT_EMAIL, "supabase_id": "sb-1"}
    mock_del.return_value = {
        "user_found": True, "db_deleted": True, "supabase_deleted": True,
        "blobs_deleted": 4, "errors": [],
    }
    r = client.request("DELETE", "/account", json={"confirm_email": ACCOUNT_EMAIL})
    assert r.status_code == 200
    body = r.json()
    assert body["deleted"] is True
    assert body["blobs_deleted"] == 4


@patch("api.routes.account.user_repo")
@patch("api.routes.account.get_conn")
def test_delete_endpoint_email_mismatch_blocks(mock_conn, mock_user_repo, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_user_repo.get_auth_info.return_value = {"email": ACCOUNT_EMAIL, "supabase_id": "sb-1"}
    r = client.request("DELETE", "/account", json={"confirm_email": "wrong@example.com"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "email_mismatch"


@patch("api.routes.account.user_repo")
@patch("api.routes.account.get_conn")
def test_delete_endpoint_email_case_insensitive(mock_conn, mock_user_repo, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_user_repo.get_auth_info.return_value = {"email": ACCOUNT_EMAIL, "supabase_id": None}
    with patch("api.routes.account.delete_account") as mock_del:
        mock_del.return_value = {
            "user_found": True, "db_deleted": True, "supabase_deleted": True,
            "blobs_deleted": 0, "errors": [],
        }
        r = client.request("DELETE", "/account", json={"confirm_email": "PERSON@EXAMPLE.COM"})
    assert r.status_code == 200


@patch("api.routes.account.delete_account")
@patch("api.routes.account.user_repo")
@patch("api.routes.account.get_conn")
def test_delete_endpoint_db_failure_returns_500(mock_conn, mock_user_repo, mock_del, client):
    mock_conn.return_value.__enter__.return_value = object()
    mock_user_repo.get_auth_info.return_value = {"email": ACCOUNT_EMAIL, "supabase_id": "sb-1"}
    mock_del.return_value = {
        "user_found": True, "db_deleted": False, "supabase_deleted": False,
        "blobs_deleted": 0, "errors": ["db_delete: boom"],
    }
    r = client.request("DELETE", "/account", json={"confirm_email": ACCOUNT_EMAIL})
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "deletion_failed"


def test_delete_endpoint_requires_auth():
    plain = TestClient(app)
    r = plain.request("DELETE", "/account", json={"confirm_email": "x@y.com"})
    assert r.status_code == 401

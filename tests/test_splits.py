"""
Tests for transaction split repo and API routes (I008).
"""

import uuid
from collections import namedtuple
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest


# ── helpers ───────────────────────────────────────────────────────────────── #

def _make_split_row(**kwargs) -> MagicMock:
    """MagicMock that looks like a split DB row."""
    row = MagicMock()
    row.id = kwargs.get("id", str(uuid.uuid4()))
    row.transaction_id = kwargs.get("transaction_id", str(uuid.uuid4()))
    row.amount = kwargs.get("amount", 10.0)
    row.category = kwargs.get("category", "Misc")
    row.sub_category = kwargs.get("sub_category", "")
    row.note = kwargs.get("note", "")
    row.created_at = None  # _to_dict checks truthiness; None → None branch
    return row


def _make_txn_tuple(is_split=False, **kwargs):
    """Namedtuple matching the 15-column get_all_transactions output so pandas can build a DF."""
    TxnRow = namedtuple(
        "TxnRow",
        "id date description amount transaction_type source "
        "year month month_name week year_month "
        "category sub_category category_type is_split",
    )
    return TxnRow(
        id=kwargs.get("id", str(uuid.uuid4())),
        date=kwargs.get("date", "2026-01-15"),
        description=kwargs.get("description", "Amazon"),
        amount=kwargs.get("amount", 50.0),
        transaction_type=kwargs.get("transaction_type", "debit"),
        source=kwargs.get("source", "bank"),
        year=2026, month=1, month_name="January", week=3, year_month="2026-01",
        category=kwargs.get("category", "Shopping"),
        sub_category=kwargs.get("sub_category", ""),
        category_type="expense",
        is_split=is_split,
    )


# ── split_repo unit tests ─────────────────────────────────────────────────── #

class TestSplitRepo:
    def test_list_splits_empty(self):
        from database.repos import split_repo

        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = []
        result = split_repo.list_splits(conn, str(uuid.uuid4()))
        assert result == []

    def test_list_splits_returns_rows(self):
        from database.repos import split_repo

        conn = MagicMock()
        tid = str(uuid.uuid4())
        row = _make_split_row(transaction_id=tid, amount=25.0, category="Food")
        conn.execute.return_value.fetchall.return_value = [row]

        result = split_repo.list_splits(conn, tid)
        assert len(result) == 1
        assert result[0]["category"] == "Food"
        assert result[0]["amount"] == 25.0
        assert result[0]["created_at"] is None

    def test_has_splits_false(self):
        from database.repos import split_repo

        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = None
        assert split_repo.has_splits(conn, str(uuid.uuid4())) is False

    def test_has_splits_true(self):
        from database.repos import split_repo

        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = MagicMock()
        assert split_repo.has_splits(conn, str(uuid.uuid4())) is True

    def test_replace_splits_empty_deletes_only(self):
        from database.repos import split_repo

        conn = MagicMock()
        result = split_repo.replace_splits(conn, str(uuid.uuid4()), str(uuid.uuid4()), [])
        # DELETE was executed, no inserts
        conn.execute.assert_called_once()
        assert result == []

    def test_replace_splits_inserts_rows(self):
        from database.repos import split_repo

        conn = MagicMock()
        tid = str(uuid.uuid4())
        uid = str(uuid.uuid4())

        # replace_splits calls conn.execute twice:
        #   1) DELETE (no fetchone needed)
        #   2) INSERT RETURNING → fetchone()
        returned_row = _make_split_row(transaction_id=tid, amount=30.0, category="Travel", note="uber")
        conn.execute.return_value.fetchone.return_value = returned_row

        splits_in = [{"amount": 30.0, "category": "Travel", "sub_category": "", "note": "uber"}]
        result = split_repo.replace_splits(conn, uid, tid, splits_in)

        assert len(result) == 1
        assert result[0]["category"] == "Travel"
        assert result[0]["amount"] == 30.0


# ── API route tests ───────────────────────────────────────────────────────── #

def _test_app():
    from fastapi import FastAPI
    from api.routes.splits import router
    from api.errors import register_exception_handlers
    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(router)
    return app


class TestSplitsAPI:
    def test_get_splits_returns_empty(self):
        from fastapi.testclient import TestClient
        from api.deps.auth import current_user_id

        uid = str(uuid.uuid4())
        tid = str(uuid.uuid4())
        app = _test_app()
        app.dependency_overrides[current_user_id] = lambda: uid

        with patch("api.routes.splits.get_conn") as mock_conn, \
             patch("api.routes.splits.split_repo.list_splits", return_value=[]):
            ctx = MagicMock()
            ctx.__enter__ = MagicMock(return_value=MagicMock())
            ctx.__exit__ = MagicMock(return_value=False)
            mock_conn.return_value = ctx

            client = TestClient(app)
            resp = client.get(f"/transactions/{tid}/splits")

        assert resp.status_code == 200
        assert resp.json()["splits"] == []
        assert resp.json()["transaction_id"] == tid

    def test_put_splits_transaction_not_found_404(self):
        from fastapi.testclient import TestClient
        from api.deps.auth import current_user_id

        uid = str(uuid.uuid4())
        tid = str(uuid.uuid4())
        app = _test_app()
        app.dependency_overrides[current_user_id] = lambda: uid

        mock_db = MagicMock()
        mock_db.execute.return_value.fetchone.return_value = None  # txn not owned

        with patch("api.routes.splits.get_conn") as mock_conn:
            ctx = MagicMock()
            ctx.__enter__ = MagicMock(return_value=mock_db)
            ctx.__exit__ = MagicMock(return_value=False)
            mock_conn.return_value = ctx

            client = TestClient(app, raise_server_exceptions=False)
            resp = client.put(
                f"/transactions/{tid}/splits",
                json=[{"amount": 50.0, "category": "Food"}],
            )

        assert resp.status_code == 404

    def test_put_splits_amount_mismatch_422(self):
        from fastapi.testclient import TestClient
        from api.deps.auth import current_user_id

        uid = str(uuid.uuid4())
        tid = str(uuid.uuid4())
        app = _test_app()
        app.dependency_overrides[current_user_id] = lambda: uid

        mock_db = MagicMock()
        txn_row = MagicMock()
        txn_row.amount = 100.0
        mock_db.execute.return_value.fetchone.return_value = txn_row

        with patch("api.routes.splits.get_conn") as mock_conn:
            ctx = MagicMock()
            ctx.__enter__ = MagicMock(return_value=mock_db)
            ctx.__exit__ = MagicMock(return_value=False)
            mock_conn.return_value = ctx

            client = TestClient(app, raise_server_exceptions=False)
            resp = client.put(
                f"/transactions/{tid}/splits",
                # 40 + 40 = 80 ≠ 100
                json=[{"amount": 40.0, "category": "Food"}, {"amount": 40.0, "category": "Travel"}],
            )

        assert resp.status_code == 422

    def test_put_splits_success_200(self):
        from fastapi.testclient import TestClient
        from api.deps.auth import current_user_id

        uid = str(uuid.uuid4())
        tid = str(uuid.uuid4())
        app = _test_app()
        app.dependency_overrides[current_user_id] = lambda: uid

        mock_db = MagicMock()
        txn_row = MagicMock()
        txn_row.amount = 100.0
        mock_db.execute.return_value.fetchone.return_value = txn_row

        returned = [
            {"id": str(uuid.uuid4()), "transaction_id": tid, "amount": 60.0,
             "category": "Food", "sub_category": "", "note": "", "created_at": None},
            {"id": str(uuid.uuid4()), "transaction_id": tid, "amount": 40.0,
             "category": "Travel", "sub_category": "", "note": "", "created_at": None},
        ]

        with patch("api.routes.splits.get_conn") as mock_conn, \
             patch("api.routes.splits.split_repo.replace_splits", return_value=returned):
            ctx = MagicMock()
            ctx.__enter__ = MagicMock(return_value=mock_db)
            ctx.__exit__ = MagicMock(return_value=False)
            mock_conn.return_value = ctx

            client = TestClient(app)
            resp = client.put(
                f"/transactions/{tid}/splits",
                json=[
                    {"amount": 60.0, "category": "Food"},
                    {"amount": 40.0, "category": "Travel"},
                ],
            )

        assert resp.status_code == 200
        assert len(resp.json()["splits"]) == 2

    def test_put_splits_empty_removes_all(self):
        from fastapi.testclient import TestClient
        from api.deps.auth import current_user_id

        uid = str(uuid.uuid4())
        tid = str(uuid.uuid4())
        app = _test_app()
        app.dependency_overrides[current_user_id] = lambda: uid

        mock_db = MagicMock()
        txn_row = MagicMock()
        txn_row.amount = 100.0
        mock_db.execute.return_value.fetchone.return_value = txn_row

        with patch("api.routes.splits.get_conn") as mock_conn, \
             patch("api.routes.splits.split_repo.replace_splits", return_value=[]):
            ctx = MagicMock()
            ctx.__enter__ = MagicMock(return_value=mock_db)
            ctx.__exit__ = MagicMock(return_value=False)
            mock_conn.return_value = ctx

            client = TestClient(app)
            resp = client.put(f"/transactions/{tid}/splits", json=[])

        assert resp.status_code == 200
        assert resp.json()["splits"] == []


# ── get_all_transactions UNION logic (repo unit test) ─────────────────────── #

class TestGetAllTransactionsUnion:
    def _run(self, rows):
        from database.repos import transaction_repo
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = rows
        with patch.object(transaction_repo, "_USER_FILTER", "1=1"):
            return transaction_repo.get_all_transactions(conn)

    def test_split_rows_have_flag_true(self):
        df = self._run([_make_txn_tuple(is_split=True)])
        assert "is_split" in df.columns
        assert df.iloc[0]["is_split"] == True  # noqa: E712 — numpy.bool_ not identity-equal

    def test_unsplit_rows_have_flag_false(self):
        df = self._run([_make_txn_tuple(is_split=False, description="Starbucks", amount=8.0)])
        assert df.iloc[0]["is_split"] == False  # noqa: E712

    def test_id_column_present(self):
        tid = str(uuid.uuid4())
        df = self._run([_make_txn_tuple(id=tid)])
        assert "id" in df.columns
        assert df.iloc[0]["id"] == tid

    def test_empty_returns_empty_df(self):
        df = self._run([])
        assert df.empty
        assert list(df.columns) == [
            "id", "date", "description", "amount", "transaction_type", "source",
            "year", "month", "month_name", "week", "year_month",
            "category", "sub_category", "category_type", "is_split",
        ]

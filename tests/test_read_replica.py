"""
Tests for the read-replica routing (Phase 3).

Cover the engine selection (replica vs primary fallback), RLS context on the read
connection, and that the Gold read path goes through get_read_conn.
"""

import uuid
from unittest.mock import MagicMock, patch

import pandas as pd

import database.connection as dbc


class TestReadEngineSelection:
    def test_falls_back_to_primary_when_unset(self, monkeypatch):
        monkeypatch.delenv("AZURE_POSTGRES_REPLICA_URL", raising=False)
        monkeypatch.setattr(dbc, "_read_engine", None)
        sentinel = object()
        monkeypatch.setattr(dbc, "_get_engine", lambda: sentinel)
        assert dbc._get_read_engine() is sentinel  # primary, not a new engine

    def test_builds_distinct_replica_engine_when_set(self, monkeypatch):
        monkeypatch.setattr(dbc, "_read_engine", None)
        monkeypatch.setenv(
            "AZURE_POSTGRES_REPLICA_URL", "postgresql://u:p@localhost:5432/replica"
        )
        primary = object()
        monkeypatch.setattr(dbc, "_get_engine", lambda: primary)

        eng = dbc._get_read_engine()
        try:
            assert eng is not primary
            assert eng.url.host == "localhost"
            assert eng.url.database == "replica"
            assert dbc._get_read_engine() is eng  # cached
        finally:
            eng.dispose()


class TestGetReadConn:
    def test_sets_rls_user_context(self, monkeypatch):
        captured = {}

        class FakeConn:
            def execute(self, stmt, params=None):
                captured["sql"] = str(stmt)
                captured["params"] = params

        class _Ctx:
            def __enter__(self):
                return FakeConn()

            def __exit__(self, *a):
                return False

        class FakeEngine:
            def begin(self):
                return _Ctx()

        monkeypatch.setattr(dbc, "_get_read_engine", lambda: FakeEngine())
        with dbc.get_read_conn("user-123"):
            pass

        assert "app.user_id" in captured["sql"]
        assert captured["params"] == {"uid": "user-123"}


class TestGoldUsesReadConn:
    def test_get_view_reads_via_read_conn(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from api.deps.auth import current_user_id
        from api.errors import register_exception_handlers
        from api.routes.gold import router

        uid = str(uuid.uuid4())
        app = FastAPI()
        register_exception_handlers(app)
        app.include_router(router)
        app.dependency_overrides[current_user_id] = lambda: uid

        df = pd.DataFrame([{"year_month": "2026-01", "category": "Food", "total": 10.0}])
        ctx = MagicMock()
        ctx.__enter__ = MagicMock(return_value=MagicMock())
        ctx.__exit__ = MagicMock(return_value=False)

        with patch("api.routes.gold.get_read_conn", return_value=ctx) as grc, \
             patch("api.routes.gold.gold_cache.get_gold", return_value=None), \
             patch("api.routes.gold.gold_cache.set_gold"), \
             patch.dict("api.routes.gold._VIEWS", {"monthly_summary": lambda conn: df}):
            client = TestClient(app)
            resp = client.get("/gold/monthly_summary")

        assert resp.status_code == 200
        grc.assert_called_once_with(uid)  # read path used the replica connection
        assert resp.json()["count"] == 1

"""
Inline (synchronous) ingestion path — the default and the async-disabled fallback.

Confirms POST /ingest still returns 200 with the full IngestResponse and that
cache-bust + audit fire on new data but not on a detected duplicate.
"""

import uuid
from unittest.mock import patch


def _test_app():
    from fastapi import FastAPI
    from api.routes.ingest import router
    from api.errors import register_exception_handlers
    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(router)
    return app


class TestIngestInline:
    def test_inline_200_on_new_data(self):
        from fastapi.testclient import TestClient
        from api.deps.auth import current_user_id

        uid = str(uuid.uuid4())
        app = _test_app()
        app.dependency_overrides[current_user_id] = lambda: uid

        result = {
            "bank": "amex", "statement_month": "2026-01",
            "transactions_count": 5, "gold_files": ["mv_monthly_summary"],
        }
        with patch("api.routes.ingest._enforce_upload_cap"), \
             patch("api.routes.ingest.ingest_queue.is_async_enabled", return_value=False), \
             patch("api.routes.ingest.orchestrator.run_pipeline", return_value=result) as rp, \
             patch("api.routes.ingest.gold_cache.invalidate_user") as inv, \
             patch("api.routes.ingest.audit.record") as aud:
            client = TestClient(app)
            resp = client.post(
                "/ingest",
                files={"file": ("statement.pdf", b"%PDF-1.4 fake", "application/pdf")},
            )

        assert resp.status_code == 200
        body = resp.json()
        assert body["bank"] == "amex"
        assert body["transactions_count"] == 5
        assert body["gold_views"] == ["mv_monthly_summary"]
        rp.assert_called_once()
        inv.assert_called_once_with(uid)
        aud.assert_called_once()

    def test_inline_duplicate_skips_cache_and_audit(self):
        from fastapi.testclient import TestClient
        from api.deps.auth import current_user_id

        uid = str(uuid.uuid4())
        app = _test_app()
        app.dependency_overrides[current_user_id] = lambda: uid

        dup = {"id": "u1", "bank": "amex", "statement_month": "2026-01"}
        result = {
            "bank": "amex", "statement_month": "2026-01",
            "transactions_count": 0, "gold_files": [], "duplicate": dup,
        }
        with patch("api.routes.ingest._enforce_upload_cap"), \
             patch("api.routes.ingest.ingest_queue.is_async_enabled", return_value=False), \
             patch("api.routes.ingest.orchestrator.run_pipeline", return_value=result), \
             patch("api.routes.ingest.gold_cache.invalidate_user") as inv, \
             patch("api.routes.ingest.audit.record") as aud:
            client = TestClient(app)
            resp = client.post(
                "/ingest",
                files={"file": ("statement.pdf", b"%PDF-1.4 fake", "application/pdf")},
            )

        assert resp.status_code == 200
        assert resp.json()["duplicate"]["id"] == "u1"
        inv.assert_not_called()
        aud.assert_not_called()

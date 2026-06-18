"""
Route tests for the async ingestion path + job endpoints (Phase 1).

TestClient with current_user_id overridden, get_conn + repo + queue patched —
same style as tests/test_splits.py.
"""

import uuid
from unittest.mock import MagicMock, patch


def _test_app():
    from fastapi import FastAPI
    from api.routes.ingest import router
    from api.errors import register_exception_handlers
    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(router)
    return app


def _conn_ctx():
    ctx = MagicMock()
    ctx.__enter__ = MagicMock(return_value=MagicMock())
    ctx.__exit__ = MagicMock(return_value=False)
    return ctx


class TestIngestAsyncRoutePost:
    def test_post_returns_202_and_enqueues(self):
        from fastapi.testclient import TestClient
        from api.deps.auth import current_user_id

        uid = str(uuid.uuid4())
        app = _test_app()
        app.dependency_overrides[current_user_id] = lambda: uid

        with patch("api.routes.ingest._enforce_upload_cap"), \
             patch("api.routes.ingest.ingest_queue.is_async_enabled", return_value=True), \
             patch("api.routes.ingest._stage_upload", return_value=("local", "data/inbox/x.pdf")), \
             patch("api.routes.ingest.get_conn", return_value=_conn_ctx()), \
             patch("api.routes.ingest.ingest_job_repo.create_job", return_value="job-123"), \
             patch("api.routes.ingest.ingest_queue.enqueue_ingest", return_value="rq-1") as enq:
            client = TestClient(app)
            resp = client.post(
                "/ingest",
                files={"file": ("statement.pdf", b"%PDF-1.4 fake", "application/pdf")},
            )

        assert resp.status_code == 202
        body = resp.json()
        assert body["job_id"] == "job-123"
        assert body["status"] == "queued"
        enq.assert_called_once_with("job-123", uid)

    def test_post_falls_back_to_inline_when_enqueue_fails(self):
        from fastapi.testclient import TestClient
        from api.deps.auth import current_user_id

        uid = str(uuid.uuid4())
        app = _test_app()
        app.dependency_overrides[current_user_id] = lambda: uid

        inline_result = {
            "bank": "amex", "statement_month": "2026-01",
            "transactions_count": 4, "gold_files": [],
        }
        with patch("api.routes.ingest._enforce_upload_cap"), \
             patch("api.routes.ingest.ingest_queue.is_async_enabled", return_value=True), \
             patch("api.routes.ingest._stage_upload", return_value=("local", "data/inbox/x.pdf")), \
             patch("api.routes.ingest.get_conn", return_value=_conn_ctx()), \
             patch("api.routes.ingest.ingest_job_repo.create_job", return_value="job-1"), \
             patch("api.routes.ingest.ingest_job_repo.set_result"), \
             patch("api.routes.ingest.ingest_queue.enqueue_ingest", return_value=None), \
             patch("api.routes.ingest.orchestrator.run_pipeline", return_value=inline_result), \
             patch("api.routes.ingest.gold_cache.invalidate_user"), \
             patch("api.routes.ingest.audit.record"):
            client = TestClient(app)
            resp = client.post(
                "/ingest",
                files={"file": ("statement.pdf", b"%PDF-1.4 fake", "application/pdf")},
            )

        assert resp.status_code == 200
        assert resp.json()["bank"] == "amex"

    def test_post_rejects_bad_extension(self):
        from fastapi.testclient import TestClient
        from api.deps.auth import current_user_id

        uid = str(uuid.uuid4())
        app = _test_app()
        app.dependency_overrides[current_user_id] = lambda: uid

        client = TestClient(app, raise_server_exceptions=False)
        resp = client.post(
            "/ingest", files={"file": ("note.txt", b"hello", "text/plain")}
        )
        assert resp.status_code == 400


class TestIngestJobEndpoints:
    def test_get_job_status(self):
        from fastapi.testclient import TestClient
        from api.deps.auth import current_user_id

        uid = str(uuid.uuid4())
        jid = str(uuid.uuid4())
        app = _test_app()
        app.dependency_overrides[current_user_id] = lambda: uid

        job = {
            "id": jid, "status": "done", "bank": "amex",
            "statement_month": "2026-01", "transactions_count": 12,
            "duplicate": None, "error": None,
        }
        with patch("api.routes.ingest.get_conn", return_value=_conn_ctx()), \
             patch("api.routes.ingest.ingest_job_repo.get_job", return_value=job):
            client = TestClient(app)
            resp = client.get(f"/ingest/jobs/{jid}")

        assert resp.status_code == 200
        assert resp.json()["status"] == "done"
        assert resp.json()["bank"] == "amex"
        # internal fields must not leak
        assert "source_path" not in resp.json()
        assert "storage" not in resp.json()

    def test_get_job_404_when_missing(self):
        from fastapi.testclient import TestClient
        from api.deps.auth import current_user_id

        uid = str(uuid.uuid4())
        app = _test_app()
        app.dependency_overrides[current_user_id] = lambda: uid

        with patch("api.routes.ingest.get_conn", return_value=_conn_ctx()), \
             patch("api.routes.ingest.ingest_job_repo.get_job", return_value=None):
            client = TestClient(app, raise_server_exceptions=False)
            resp = client.get(f"/ingest/jobs/{uuid.uuid4()}")
        assert resp.status_code == 404

    def test_list_jobs(self):
        from fastapi.testclient import TestClient
        from api.deps.auth import current_user_id

        uid = str(uuid.uuid4())
        app = _test_app()
        app.dependency_overrides[current_user_id] = lambda: uid

        jobs = [{
            "id": str(uuid.uuid4()), "status": "queued", "bank": None,
            "statement_month": None, "transactions_count": None,
            "duplicate": None, "error": None,
        }]
        with patch("api.routes.ingest.get_conn", return_value=_conn_ctx()), \
             patch("api.routes.ingest.ingest_job_repo.list_jobs", return_value=jobs):
            client = TestClient(app)
            resp = client.get("/ingest/jobs")
        assert resp.status_code == 200
        assert len(resp.json()) == 1
        assert resp.json()[0]["status"] == "queued"

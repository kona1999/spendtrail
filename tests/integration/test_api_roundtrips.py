"""
T041 — API ↔ DB round trips through the real stack.

TestClient drives FastAPI; current_user_id is overridden to a real users row; the
app's get_conn hits the test Postgres (AZURE_POSTGRES_URL). No mocking of the DB.
Includes the /gold two-user isolation check (the security-critical path).
"""

import pytest
from fastapi.testclient import TestClient

from api.deps.auth import current_user_id
from api.main import app
from database.repos import budget_repo, transaction_repo
from tests.conftest import user_conn
from tests.integration._helpers import build_silver

pytestmark = pytest.mark.integration


@pytest.fixture
def api(clean_db):
    client = TestClient(app)

    def as_user(uid: str):
        app.dependency_overrides[current_user_id] = lambda: uid

    yield client, as_user
    app.dependency_overrides.clear()


def test_manual_post_then_get(api, make_user):
    client, as_user = api
    as_user(make_user())
    cat = client.get("/manual/meta").json()["expense_categories"][0]
    r = client.post("/manual", json={
        "date": "2026-05-10", "description": "Lunch", "amount": 12.5,
        "category": cat, "transaction_type": "expense", "payment_mode": "Cash",
    })
    assert r.status_code == 201
    listing = client.get("/manual").json()
    assert any(t["description"] == "Lunch" for t in listing["transactions"])
    assert listing["total_expense"] == 12.5


def test_budget_put_then_get(api, make_user):
    client, as_user = api
    as_user(make_user())
    cat = budget_repo.ALL_CATEGORIES[0]
    assert client.put("/budget", json={"budgets": {cat: 500}}).status_code == 200
    got = client.get("/budget").json()
    assert got["budgets"][cat] == 500


def test_accounts_crud(api, make_user):
    client, as_user = api
    as_user(make_user())
    r = client.post("/accounts", json={
        "bank": "Chase", "account_type": "checking", "current_balance": 1000,
    })
    assert r.status_code == 201
    aid = r.json()["id"]
    assert any(a["id"] == aid for a in client.get("/accounts").json()["accounts"])
    patched = client.patch(f"/accounts/{aid}", json={"current_balance": 1500})
    assert patched.status_code == 200
    assert patched.json()["current_balance"] == 1500
    assert client.delete(f"/accounts/{aid}").status_code == 204
    assert client.get(f"/accounts/{aid}").status_code == 404


def test_gold_view_two_user_isolation(api, make_user, admin_engine):
    client, as_user = api
    a, b = make_user(), make_user()
    with user_conn(admin_engine, a) as conn:
        transaction_repo.insert_silver_batch(conn, a, None, build_silver([
            {"date": "2026-05-01", "description": "FOODMART", "amount": 100,
             "kind": "expense", "category": "Food"},
        ]))
    with user_conn(admin_engine, b) as conn:
        transaction_repo.insert_silver_batch(conn, b, None, build_silver([
            {"date": "2026-05-01", "description": "TRAVELCO", "amount": 200,
             "kind": "expense", "category": "Travel"},
        ]))
    with user_conn(admin_engine, a) as conn:
        transaction_repo.refresh_views(conn)

    as_user(a)
    cats_a = {row["category"] for row in client.get("/gold/category_totals").json()["rows"]}
    assert "Food" in cats_a and "Travel" not in cats_a

    as_user(b)
    cats_b = {row["category"] for row in client.get("/gold/category_totals").json()["rows"]}
    assert "Travel" in cats_b and "Food" not in cats_b

"""
Tax-deductible tagging routes (T021).

PATCH /tax/transactions/{id}   — tag/untag a transaction as tax-deductible
GET   /tax/report              — year-end summary (totals by category)
GET   /tax/transactions        — list all deductible transactions (optional ?year=)
GET   /tax/report/export       — Excel export of deductible transactions (Pro gate)
GET   /tax/categories          — static list of valid tax categories
"""

from datetime import datetime
from io import BytesIO

import openpyxl
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from api.deps.auth import current_user_id
from api.routes.exports import require_pro
from database.connection import get_conn
from database.repos import tax_repo
from pipeline.tax_classifier import suggest_for_transactions

router = APIRouter(prefix="/tax", tags=["tax"])

_CURRENT_YEAR = datetime.now().year


# ── Schema ────────────────────────────────────────────────────────────────────

class TaxTagRequest(BaseModel):
    tax_deductible: bool
    tax_category: str | None = None


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("/categories")
def list_categories() -> dict:
    """Static list of valid tax categories + display labels."""
    return {
        "categories": [
            {"id": k, "label": tax_repo.CATEGORY_LABELS[k]}
            for k in tax_repo.TAX_CATEGORIES
        ]
    }


@router.patch("/transactions/{transaction_id}")
def tag_transaction(
    transaction_id: str,
    body: TaxTagRequest,
    user_id: str = Depends(current_user_id),
) -> dict:
    """Toggle the tax-deductible flag on a transaction."""
    if body.tax_deductible and body.tax_category not in (tax_repo.TAX_CATEGORIES + [None]):
        raise HTTPException(status_code=422, detail=f"Unknown tax_category '{body.tax_category}'.")

    effective_category = body.tax_category if body.tax_deductible else None
    with get_conn(user_id) as conn:
        found = tax_repo.set_tax_tag(
            conn, user_id, transaction_id, body.tax_deductible, effective_category
        )

    if not found:
        raise HTTPException(status_code=404, detail="Transaction not found.")
    return {"ok": True}


@router.get("/report")
def get_report(
    year: int = _CURRENT_YEAR,
    user_id: str = Depends(current_user_id),
) -> dict:
    """Year-end tax summary: grand total + breakdown by category."""
    with get_conn(user_id) as conn:
        return tax_repo.get_tax_report(conn, user_id, year)


@router.get("/transactions")
def list_transactions(
    year: int | None = None,
    user_id: str = Depends(current_user_id),
) -> dict:
    """All tax-deductible transactions, optionally filtered by year."""
    with get_conn(user_id) as conn:
        rows = tax_repo.list_tax_transactions(conn, user_id, year)
    return {"transactions": rows, "count": len(rows)}


@router.get("/suggestions")
def get_suggestions(
    year: int | None = None,
    user_id: str = Depends(current_user_id),
) -> dict:
    """
    AI-generated tax deduction suggestions for untagged transactions.
    Runs the rule-based classifier on untagged debits; returns medium-to-high
    confidence matches for user review. Accepting a suggestion calls the
    existing PATCH /tax/transactions/{id} endpoint.
    """
    with get_conn(user_id) as conn:
        rows = tax_repo.list_untagged_transactions(conn, user_id, year)
    suggestions = suggest_for_transactions(rows)
    # Cap at 50 to keep the UI manageable
    return {"suggestions": suggestions[:50], "total": len(suggestions)}


@router.get("/report/export")
def export_report(
    year: int = _CURRENT_YEAR,
    user_id: str = Depends(require_pro),
) -> StreamingResponse:
    """Excel export of tax-deductible transactions for the year. Pro plan only."""

    with get_conn(user_id) as conn:
        transactions = tax_repo.list_tax_transactions(conn, user_id, year)
        report = tax_repo.get_tax_report(conn, user_id, year)

    wb = openpyxl.Workbook()

    # ── Summary sheet ──
    ws_sum = wb.active
    ws_sum.title = "Summary"
    ws_sum.append([f"Tax-Deductible Expenses — {year}"])
    ws_sum.append([])
    ws_sum.append(["Category", "Transactions", "Total ($)"])
    for row in report["breakdown"]:
        ws_sum.append([row["label"], row["count"], round(row["total"], 2)])
    ws_sum.append([])
    ws_sum.append(["GRAND TOTAL", "", round(report["grand_total"], 2)])

    # ── Transactions sheet ──
    ws_tx = wb.create_sheet("Transactions")
    ws_tx.append(["Date", "Description", "Amount ($)", "Category", "Tax Category"])
    for t in transactions:
        ws_tx.append([
            t["date"],
            t["description"],
            round(t["amount"], 2),
            t["category"] or "",
            tax_repo.CATEGORY_LABELS.get(t["tax_category"] or "", t["tax_category"] or ""),
        ])

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)

    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="tax_report_{year}.xlsx"'},
    )

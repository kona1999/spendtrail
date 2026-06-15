"""
Tax-deductible tagging repository (T021).

Writes/reads transactions.tax_deductible + transactions.tax_category.
The year-end report aggregates totals so the frontend can render summaries
and the export route can build an Excel sheet.
"""

from sqlalchemy import text

# Published list of deductible categories (kept here so API + frontend stay in sync).
TAX_CATEGORIES = [
    "medical",
    "charity",
    "business",
    "home_office",
    "education",
    "investment",
    "other",
]

CATEGORY_LABELS = {
    "medical":    "Medical & Health",
    "charity":    "Charitable Donations",
    "business":   "Business Expenses",
    "home_office":"Home Office",
    "education":  "Education",
    "investment": "Investment Fees",
    "other":      "Other Deductible",
}


def set_tax_tag(
    conn,
    user_id: str,
    transaction_id: str,
    tax_deductible: bool,
    tax_category: str | None,
) -> bool:
    """
    Update the tax flag on a single transaction.
    Returns True if a row was found and updated (False = not found or not owned).
    """
    result = conn.execute(
        text(
            "UPDATE transactions "
            "SET tax_deductible = :td, tax_category = :tc "
            "WHERE id = :tid "
            "AND user_id = NULLIF(current_setting('app.user_id', true), '')::uuid"
        ),
        {
            "td":  tax_deductible,
            "tc":  tax_category if tax_deductible else None,
            "tid": transaction_id,
        },
    )
    return result.rowcount > 0


def list_tax_transactions(conn, user_id: str, year: int | None = None) -> list[dict]:
    """
    Return all tax-deductible transactions for the user, optionally filtered by year.
    Ordered by date desc.
    """
    where = (
        "WHERE tax_deductible = TRUE "
        "AND user_id = NULLIF(current_setting('app.user_id', true), '')::uuid"
    )
    params: dict = {}
    if year:
        where += " AND year = :year"
        params["year"] = year

    rows = conn.execute(
        text(
            f"SELECT id, date, description, amount, category, tax_category "
            f"FROM transactions {where} ORDER BY date DESC"
        ),
        params,
    ).fetchall()

    return [
        {
            "id":            str(r.id),
            "date":          str(r.date),
            "description":   r.description,
            "amount":        float(r.amount),
            "category":      r.category,
            "tax_category":  r.tax_category,
        }
        for r in rows
    ]


def list_untagged_transactions(conn, user_id: str, year: int | None = None,
                               limit: int = 500) -> list[dict]:
    """
    Return untagged transactions (tax_deductible = FALSE) for the classifier
    to score as potential suggestions. Ordered by date DESC.
    """
    where = (
        "WHERE tax_deductible = FALSE "
        "AND transaction_type = 'debit' "
        "AND user_id = NULLIF(current_setting('app.user_id', true), '')::uuid"
    )
    params: dict = {"limit": limit}
    if year:
        where += " AND year = :year"
        params["year"] = year

    rows = conn.execute(
        text(
            f"SELECT id, date, description, amount, category, tax_category "
            f"FROM transactions {where} "
            f"ORDER BY date DESC LIMIT :limit"
        ),
        params,
    ).fetchall()

    return [
        {
            "id":           str(r.id),
            "date":         str(r.date),
            "description":  r.description,
            "amount":       float(r.amount),
            "category":     r.category,
            "tax_deductible": False,
            "tax_category": r.tax_category,
        }
        for r in rows
    ]


def get_tax_report(conn, user_id: str, year: int) -> dict:
    """
    Year-end summary: total deductible amount + breakdown by tax_category.
    """
    rows = conn.execute(
        text(
            "SELECT tax_category, COUNT(*) AS count, SUM(amount) AS total "
            "FROM transactions "
            "WHERE tax_deductible = TRUE "
            "AND year = :year "
            "AND user_id = NULLIF(current_setting('app.user_id', true), '')::uuid "
            "GROUP BY tax_category "
            "ORDER BY total DESC"
        ),
        {"year": year},
    ).fetchall()

    breakdown = [
        {
            "tax_category": r.tax_category or "other",
            "label":        CATEGORY_LABELS.get(r.tax_category or "other", "Other Deductible"),
            "count":        int(r.count),
            "total":        float(r.total),
        }
        for r in rows
    ]
    grand_total = sum(b["total"] for b in breakdown)
    return {
        "year":        year,
        "grand_total": grand_total,
        "breakdown":   breakdown,
    }

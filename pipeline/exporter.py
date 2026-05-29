"""
Export builders — Excel (.xlsx) and PDF (.pdf) for transactions + summaries.

T020. Both builders return raw bytes so the caller (FastAPI streaming
response or Streamlit download button) can ship them directly without
touching disk.

Excel: multi-sheet workbook using pandas → openpyxl (already a dep).
PDF:   one-page report using reportlab.platypus (pure-Python, no system libs).
"""

from datetime import datetime
from io import BytesIO

import pandas as pd

from database.connection import get_conn
from database.repos import transaction_repo
from pipeline.budget_manager import compute_budget_vs_actual


# ─────────────────────────────────────────────────────────────────────────────
#  Data loaders — all queries already-RLS-scoped via get_conn(user_id)
# ─────────────────────────────────────────────────────────────────────────────
def _load_export_data(
    user_id: str,
    months: list[str] | None = None,
) -> dict[str, pd.DataFrame]:
    """Load everything an export needs. Pass months=None for "all time"."""
    with get_conn(user_id) as conn:
        txns       = transaction_repo.get_all_transactions(conn)
        monthly    = transaction_repo.get_monthly_summary(conn)
        cat_totals = transaction_repo.get_category_totals(conn)
        totals     = transaction_repo.get_monthly_totals(conn)

    if months:
        if "year_month" in txns.columns:
            txns = txns[txns["year_month"].isin(months)].copy()
        if "year_month" in monthly.columns:
            monthly = monthly[monthly["year_month"].isin(months)].copy()
        if "year_month" in totals.columns:
            totals = totals[totals["year_month"].isin(months)].copy()
        # cat_totals is all-time by definition; recompute from filtered monthly
        if not monthly.empty:
            cat_totals = (
                monthly.groupby("category")["total_spend"]
                .sum()
                .reset_index()
                .sort_values("total_spend", ascending=False)
                .reset_index(drop=True)
            )
        else:
            cat_totals = pd.DataFrame(columns=["category", "total_spend"])

    budget_actual = compute_budget_vs_actual(
        monthly_summary=monthly,
        selected_months=months or [],
        user_id=user_id,
    )

    return {
        "transactions":      txns,
        "monthly_summary":   monthly,
        "category_totals":   cat_totals,
        "monthly_totals":    totals,
        "budget_vs_actual":  budget_actual,
    }


def _period_label(months: list[str] | None) -> str:
    if not months:
        return "All time"
    if len(months) == 1:
        return months[0]
    return f"{months[0]} → {months[-1]}"


# ─────────────────────────────────────────────────────────────────────────────
#  Excel
# ─────────────────────────────────────────────────────────────────────────────
def build_excel_workbook(
    user_id: str,
    months: list[str] | None = None,
) -> bytes:
    """
    Return bytes of an .xlsx workbook with four sheets:
      Transactions, Monthly Summary, Category Totals, Budget vs Actual.
    """
    data = _load_export_data(user_id, months)

    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        # Always write all four sheets (even if empty) so consumers can
        # rely on sheet names being present.
        data["transactions"].to_excel(writer, sheet_name="Transactions", index=False)
        data["monthly_summary"].to_excel(writer, sheet_name="Monthly Summary", index=False)
        data["category_totals"].to_excel(writer, sheet_name="Category Totals", index=False)
        data["budget_vs_actual"].to_excel(writer, sheet_name="Budget vs Actual", index=False)

        # Lightweight cosmetic: auto-fit-ish column widths on the first sheet
        wb = writer.book
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            for col in ws.columns:
                max_len = max((len(str(c.value or "")) for c in col), default=10)
                ws.column_dimensions[col[0].column_letter].width = min(max_len + 2, 40)

    return buf.getvalue()


def excel_filename(user_id: str, months: list[str] | None = None) -> str:
    """Suggested filename: spendtrail_<period>_<YYYYMMDD>.xlsx."""
    period = (_period_label(months) or "all").replace(" ", "_").replace("→", "to")
    stamp  = datetime.now().strftime("%Y%m%d")
    return f"spendtrail_{period}_{stamp}.xlsx"


# ─────────────────────────────────────────────────────────────────────────────
#  PDF
# ─────────────────────────────────────────────────────────────────────────────
def build_pdf_report(
    user_id: str,
    months: list[str] | None = None,
    currency_symbol: str = "$",
) -> bytes:
    """
    Return bytes of a one-page PDF report:
      title block, period, headline KPIs (total spend / transactions / months),
      top-10 categories table, full budget-vs-actual table.

    No charts — kept dependency-light by using reportlab tables only.
    """
    # Import inside the function so the module loads cheaply when only Excel is needed
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import LETTER
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    )

    data = _load_export_data(user_id, months)
    txns          = data["transactions"]
    cat_totals    = data["category_totals"]
    budget_actual = data["budget_vs_actual"]

    total_spend = float(txns[txns["transaction_type"] == "debit"]["amount"].sum()) \
        if not txns.empty and "transaction_type" in txns.columns else 0.0
    n_txns       = int(len(txns))
    period_label = _period_label(months)

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=LETTER,
        leftMargin=0.6 * inch, rightMargin=0.6 * inch,
        topMargin=0.6 * inch, bottomMargin=0.6 * inch,
        title="SpendTrail — Spending Report",
    )

    styles = getSampleStyleSheet()
    h_title = ParagraphStyle(
        "title", parent=styles["Heading1"], fontSize=20, leading=24, spaceAfter=4,
    )
    h_meta = ParagraphStyle(
        "meta", parent=styles["Normal"], fontSize=10,
        textColor=colors.grey, spaceAfter=14,
    )
    h_section = ParagraphStyle(
        "section", parent=styles["Heading2"], fontSize=13,
        leading=16, spaceBefore=14, spaceAfter=8,
    )

    flow: list = []
    flow.append(Paragraph("SpendTrail — Spending Report", h_title))
    flow.append(Paragraph(
        f"Period: <b>{period_label}</b> · Generated "
        f"{datetime.now().strftime('%Y-%m-%d %H:%M')}",
        h_meta,
    ))

    # ── KPI strip (3-column table) ──────────────────────────────────────────
    kpi_data = [
        ["Total Spend", "Transactions", "Months Covered"],
        [
            f"{currency_symbol}{total_spend:,.2f}",
            f"{n_txns:,}",
            str(len(months)) if months else "All",
        ],
    ]
    kpi_tbl = Table(kpi_data, colWidths=[2.2 * inch] * 3)
    kpi_tbl.setStyle(TableStyle([
        ("BACKGROUND",   (0, 0), (-1, 0), colors.HexColor("#1f2330")),
        ("TEXTCOLOR",    (0, 0), (-1, 0), colors.whitesmoke),
        ("FONTNAME",     (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE",     (0, 0), (-1, 0), 9),
        ("FONTSIZE",     (0, 1), (-1, 1), 16),
        ("FONTNAME",     (0, 1), (-1, 1), "Helvetica-Bold"),
        ("TEXTCOLOR",    (0, 1), (-1, 1), colors.HexColor("#1f2330")),
        ("ALIGN",        (0, 0), (-1, -1), "CENTER"),
        ("VALIGN",       (0, 0), (-1, -1), "MIDDLE"),
        ("BOTTOMPADDING",(0, 0), (-1, 0), 6),
        ("TOPPADDING",   (0, 0), (-1, 0), 6),
        ("TOPPADDING",   (0, 1), (-1, 1), 14),
        ("BOTTOMPADDING",(0, 1), (-1, 1), 14),
        ("GRID",         (0, 0), (-1, -1), 0.5, colors.HexColor("#cccccc")),
    ]))
    flow.append(kpi_tbl)

    # ── Top categories ──────────────────────────────────────────────────────
    flow.append(Paragraph("Top categories", h_section))
    if cat_totals.empty:
        flow.append(Paragraph("No category data for this period.", styles["Normal"]))
    else:
        top = cat_totals.head(10).copy()
        rows = [["Category", "Total Spend"]]
        for _, r in top.iterrows():
            rows.append([str(r["category"]), f"{currency_symbol}{float(r['total_spend']):,.2f}"])
        tbl = Table(rows, colWidths=[4.0 * inch, 2.0 * inch])
        tbl.setStyle(_table_style())
        flow.append(tbl)

    # ── Budget vs Actual ────────────────────────────────────────────────────
    flow.append(Paragraph("Budget vs actual", h_section))
    if budget_actual.empty:
        flow.append(Paragraph("No budgets configured.", styles["Normal"]))
    else:
        rows = [["Category", "Budget", "Actual", "% Used", "Status"]]
        for _, r in budget_actual.iterrows():
            rows.append([
                str(r["category"]),
                f"{currency_symbol}{float(r['budget']):,.2f}",
                f"{currency_symbol}{float(r['actual']):,.2f}",
                f"{float(r['pct_used']):.0f}%",
                str(r["status"]),
            ])
        tbl = Table(rows, colWidths=[1.6 * inch, 1.3 * inch, 1.3 * inch, 1.0 * inch, 1.3 * inch])
        tbl.setStyle(_table_style())
        flow.append(tbl)

    flow.append(Spacer(1, 12))
    flow.append(Paragraph(
        "<i>Generated by SpendTrail. Figures masked / aggregated per privacy rules.</i>",
        ParagraphStyle("foot", parent=styles["Normal"], fontSize=8, textColor=colors.grey),
    ))

    doc.build(flow)
    return buf.getvalue()


def pdf_filename(user_id: str, months: list[str] | None = None) -> str:
    period = (_period_label(months) or "all").replace(" ", "_").replace("→", "to")
    stamp  = datetime.now().strftime("%Y%m%d")
    return f"spendtrail_report_{period}_{stamp}.pdf"


# ─────────────────────────────────────────────────────────────────────────────
#  Internal
# ─────────────────────────────────────────────────────────────────────────────
def _table_style():
    """Shared table style for the PDF data tables."""
    from reportlab.lib import colors
    from reportlab.platypus import TableStyle

    return TableStyle([
        ("BACKGROUND",   (0, 0), (-1, 0), colors.HexColor("#1f2330")),
        ("TEXTCOLOR",    (0, 0), (-1, 0), colors.whitesmoke),
        ("FONTNAME",     (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE",     (0, 0), (-1, -1), 9),
        ("ALIGN",        (1, 1), (-1, -1), "RIGHT"),
        ("ALIGN",        (-1, 1), (-1, -1), "CENTER"),   # status column centered
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.whitesmoke, colors.HexColor("#f4f4f6")]),
        ("GRID",         (0, 0), (-1, -1), 0.4, colors.HexColor("#cccccc")),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 5),
        ("TOPPADDING",   (0, 0), (-1, -1), 5),
    ])

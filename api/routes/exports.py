"""
/exports — streaming Excel and PDF downloads (T020).
"""

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import Response

from api.deps.auth import current_user_id
from api.errors import APIError
from core import plans
from database.connection import get_conn
from database.repos import user_repo
from pipeline import exporter as exporter_lib


router = APIRouter(prefix="/exports", tags=["exports"])


def require_pro(user_id: str = Depends(current_user_id)) -> str:
    """Gate Pro-only features (T037). Returns user_id, or 403 for Free users."""
    with get_conn(user_id) as conn:
        plan = user_repo.get_plan(conn, user_id)
    if not plans.exports_enabled(plan):
        raise APIError(
            status.HTTP_403_FORBIDDEN,
            "Exports are a Pro feature. Upgrade to download Excel & PDF reports.",
            code="upgrade_required",
        )
    return user_id


@router.get(
    "/transactions.xlsx",
    responses={200: {"content": {
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {}
    }}},
)
def export_excel(
    months: list[str] | None = Query(
        default=None,
        description="Optional year_month list (e.g. months=2026-04&months=2026-05). "
                    "Omit for all-time.",
    ),
    user_id: str = Depends(require_pro),
) -> Response:
    payload = exporter_lib.build_excel_workbook(user_id, months=months)
    filename = exporter_lib.excel_filename(user_id, months=months)
    return Response(
        content=payload,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/summary.pdf",
    responses={200: {"content": {"application/pdf": {}}}},
)
def export_pdf(
    months: list[str] | None = Query(
        default=None,
        description="Optional year_month list. Omit for all-time.",
    ),
    currency: str = Query(default="$", description="Currency symbol to render in the PDF."),
    user_id: str = Depends(require_pro),
) -> Response:
    payload = exporter_lib.build_pdf_report(user_id, months=months, currency_symbol=currency)
    filename = exporter_lib.pdf_filename(user_id, months=months)
    return Response(
        content=payload,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

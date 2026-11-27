"""Employee endpoints: company list, paginated list and metric cards.

All endpoints are thin: they resolve the enforced company scope, then delegate
the work to the services. They reuse the shared bearer-token dependency and two
read-only sessions (gac instance and management database).
"""
from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from management.app.api.deps import require_account
from management.app.core.database import get_db
from management.app.services.errors import ServiceError

from employee.core.gac_database import get_gac_db
from employee.schemas.employee import (
    CompanyListOut,
    EmployeeListOut,
    EmployeeMetricsOut,
)
from employee.services import (
    company_service,
    employee_query_service,
    export_service,
    metrics_service,
    mom_service,
    scope_service,
    time_windows,
)

# Month query must be a valid YYYY-MM; invalid values are rejected with 422.
MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"

router = APIRouter(prefix="/employees", tags=["employees"])


@router.get("/companies", response_model=CompanyListOut)
def list_companies(
    gac_db: Session = Depends(get_gac_db),
    mgmt_db: Session = Depends(get_db),
    account: str = Depends(require_account),
):
    """List companies for the admin filter. Tenants are rejected with 403."""
    company_scope = scope_service.resolve_company_scope(mgmt_db, account)
    if company_scope is not None:
        raise ServiceError("仅管理员可访问公司列表", 403)
    return {"items": company_service.list_companies(gac_db)}


@router.get("/list", response_model=EmployeeListOut)
def list_employees(
    keyword: str = Query(""),
    company_id: int | None = Query(None),
    month: str | None = Query(None, pattern=MONTH_PATTERN),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=200),
    gac_db: Session = Depends(get_gac_db),
    mgmt_db: Session = Depends(get_db),
    account: str = Depends(require_account),
):
    """Paginated employees; admin may pass company_id, all accounts pass month."""
    company_scope = scope_service.resolve_company_scope(mgmt_db, account)
    effective_scope = scope_service.resolve_effective_scope(
        company_scope, company_id
    )
    month_begin, month_end = time_windows.month_window(month)
    return employee_query_service.list_employees(
        gac_db,
        mgmt_db,
        effective_scope,
        keyword,
        page,
        page_size,
        month_begin,
        month_end,
    )


@router.get("/metrics", response_model=EmployeeMetricsOut)
def employee_metrics(
    company_id: int | None = Query(None),
    month: str | None = Query(None, pattern=MONTH_PATTERN),
    gac_db: Session = Depends(get_gac_db),
    mgmt_db: Session = Depends(get_db),
    account: str = Depends(require_account),
):
    """Metric cards over the same effective company scope and selected month."""
    company_scope = scope_service.resolve_company_scope(mgmt_db, account)
    effective_scope = scope_service.resolve_effective_scope(
        company_scope, company_id
    )
    (cur_begin, cur_end), (prev_begin, prev_end) = (
        time_windows.comparison_windows(month)
    )
    current = metrics_service.compute_metrics(
        gac_db, effective_scope, cur_begin, cur_end
    )
    previous = metrics_service.compute_metrics(
        gac_db, effective_scope, prev_begin, prev_end
    )
    mom = mom_service.percentages(current, previous)
    return {**current, **mom}


@router.get("/export")
def export_employees(
    keyword: str = Query(""),
    company_id: int | None = Query(None),
    month: str | None = Query(None, pattern=MONTH_PATTERN),
    columns: str = Query(""),
    lang: str = Query("zh"),
    include_summary: bool = Query(True),
    include_detail: bool = Query(True),
    gac_db: Session = Depends(get_gac_db),
    mgmt_db: Session = Depends(get_db),
    account: str = Depends(require_account),
):
    """Build and download an .xlsx over the current filtered scope.

    Same keyword/month filters and company isolation as list/metrics.
    ``columns`` is a comma-separated ordered list of column keys; empty means
    every column. The response is a binary spreadsheet, so it has no model.
    """
    company_scope = scope_service.resolve_company_scope(mgmt_db, account)
    effective_scope = scope_service.resolve_effective_scope(
        company_scope, company_id
    )
    language = lang if lang in ("zh", "en") else "zh"
    column_keys = [item.strip() for item in columns.split(",") if item.strip()]
    file_bytes = export_service.build_workbook(
        gac_db,
        mgmt_db,
        effective_scope,
        keyword,
        month,
        column_keys,
        language,
        include_summary,
        include_detail,
    )
    filename = export_service.build_filename(language)
    return Response(
        content=file_bytes,
        media_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
        headers={
            "Content-Disposition": export_service.encode_content_disposition(
                filename
            )
        },
    )

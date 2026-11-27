"""Order detail endpoints: companies, list, metrics, options and sync status.

Mounted under the shared /api/v1 prefix; reuse the bearer-token dependency,
the management database session and the read-only gac source session.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from management.app.api.deps import require_account
from management.app.core.database import get_db
from management.app.services.errors import ServiceError
from order.core.order_database import get_order_source_db
from order.schemas.order import (
    OrderCompanyListOut,
    OrderListOut,
    OrderMetricsOut,
    OrderStatusOptionsOut,
    OrderSyncStatusOut,
)
from order.services import company_service, export_service, query_service

router = APIRouter(prefix="/order", tags=["order"])


@router.get("/companies", response_model=OrderCompanyListOut)
def list_companies(
    mgmt_db: Session = Depends(get_db),
    source_db: Session = Depends(get_order_source_db),
    account: str = Depends(require_account),
):
    """List companies for the admin filter. Tenants are rejected with 403."""
    company_scope = query_service.resolve_company_scope(mgmt_db, account)
    if company_scope is not None:
        raise ServiceError("仅管理员可访问公司列表", 403)
    return {
        "items": company_service.list_order_companies(mgmt_db, source_db)
    }


@router.get("/list", response_model=OrderListOut)
def get_list(
    preset: str = Query("all"),
    mode: str = Query("quick"),
    start_date: datetime | None = Query(None),
    end_date: datetime | None = Query(None),
    approval: str = Query(""),
    compliance: str = Query(""),
    process: str = Query(""),
    keyword: str = Query(""),
    company_id: int | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=200),
    db: Session = Depends(get_db),
    account: str = Depends(require_account),
):
    """Paginated, company-isolated enterprise orders for the current filters."""
    return query_service.list_records(
        db,
        account,
        preset=preset,
        mode=mode,
        start_date=start_date,
        end_date=end_date,
        approval=approval,
        compliance=compliance,
        process=process,
        keyword=keyword,
        company_id=company_id,
        page=page,
        page_size=page_size,
    )


@router.get("/metrics", response_model=OrderMetricsOut)
def get_metrics(
    preset: str = Query("all"),
    mode: str = Query("quick"),
    start_date: datetime | None = Query(None),
    end_date: datetime | None = Query(None),
    approval: str = Query(""),
    compliance: str = Query(""),
    process: str = Query(""),
    keyword: str = Query(""),
    company_id: int | None = Query(None),
    db: Session = Depends(get_db),
    account: str = Depends(require_account),
):
    """Order count and total amount over the exact same filtered scope."""
    return query_service.compute_metrics(
        db,
        account,
        preset=preset,
        mode=mode,
        start_date=start_date,
        end_date=end_date,
        approval=approval,
        compliance=compliance,
        process=process,
        keyword=keyword,
        company_id=company_id,
    )


@router.get("/status-options", response_model=OrderStatusOptionsOut)
def get_status_options(
    db: Session = Depends(get_db),
    account: str = Depends(require_account),
):
    """Distinct status codes actually present (drives the three filter selects)."""
    return query_service.list_status_options(db, account)


@router.get("/export")
def export_orders(
    preset: str = Query("all"),
    mode: str = Query("quick"),
    start_date: datetime | None = Query(None),
    end_date: datetime | None = Query(None),
    approval: str = Query(""),
    compliance: str = Query(""),
    process: str = Query(""),
    keyword: str = Query(""),
    company_id: int | None = Query(None),
    columns: str = Query(""),
    lang: str = Query("zh"),
    include_summary: bool = Query(True),
    include_detail: bool = Query(True),
    db: Session = Depends(get_db),
    account: str = Depends(require_account),
):
    """Build and download an .xlsx over the current filtered scope.

    Same filters and company isolation as list/metrics. ``columns`` is a
    comma-separated ordered list of column keys; empty means every column.
    The response is a binary spreadsheet, so it has no Pydantic model.
    """
    language = lang if lang in ("zh", "en") else "zh"
    column_keys = [item.strip() for item in columns.split(",") if item.strip()]
    file_bytes = export_service.build_workbook(
        db,
        account,
        preset=preset,
        mode=mode,
        start_date=start_date,
        end_date=end_date,
        approval=approval,
        compliance=compliance,
        process=process,
        keyword=keyword,
        company_id=company_id,
        columns=column_keys,
        lang=language,
        include_summary=include_summary,
        include_detail=include_detail,
    )
    filename = export_service.build_filename(lang=language, include_detail=include_detail)
    return Response(
        content=file_bytes,
        media_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
        headers={
            "Content-Disposition": export_service.encode_content_disposition(filename)
        },
    )


@router.get("/sync-status", response_model=OrderSyncStatusOut)
def get_sync_status(
    db: Session = Depends(get_db),
    account: str = Depends(require_account),
):
    """Most recent sync time, used by the top bar instead of a static label."""
    return {"last_synced_at": query_service.get_last_sync_time(db, account)}

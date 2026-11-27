"""Recharge detail endpoints: records, metric cards and status options.

They are mounted under the management app's shared /api/v1 prefix and reuse its
bearer-token dependency and management database session.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from management.app.api.deps import require_account
from management.app.core.database import get_db
from recharge.schemas.recharge import (
    RechargeListOut,
    RechargeMetricsOut,
    RechargeStatusOptionOut,
    RechargeSyncStatusOut,
)
from recharge.services import export_service, query_service

router = APIRouter(prefix="/recharge", tags=["recharge"])


@router.get("/records", response_model=RechargeListOut)
def get_records(
    preset: str = Query("today"),
    mode: str = Query("quick"),
    start_date: datetime | None = Query(None),
    end_date: datetime | None = Query(None),
    status: str = Query("all"),
    keyword: str = Query(""),
    company_id: int | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=200),
    db: Session = Depends(get_db),
    account: str = Depends(require_account),
):
    """Paginated, company-isolated recharge rows for the current filters."""
    return query_service.list_records(
        db,
        account,
        preset=preset,
        mode=mode,
        start_date=start_date,
        end_date=end_date,
        status=status,
        keyword=keyword,
        company_id=company_id,
        page=page,
        page_size=page_size,
    )


@router.get("/metrics", response_model=RechargeMetricsOut)
def get_metrics(
    preset: str = Query("today"),
    mode: str = Query("quick"),
    start_date: datetime | None = Query(None),
    end_date: datetime | None = Query(None),
    status: str = Query("all"),
    keyword: str = Query(""),
    company_id: int | None = Query(None),
    db: Session = Depends(get_db),
    account: str = Depends(require_account),
):
    """Metric cards computed over the exact same filtered scope."""
    return query_service.compute_metrics(
        db,
        account,
        preset=preset,
        mode=mode,
        start_date=start_date,
        end_date=end_date,
        status=status,
        keyword=keyword,
        company_id=company_id,
    )


@router.get("/status-options", response_model=list[RechargeStatusOptionOut])
def get_status_options(
    db: Session = Depends(get_db),
    account: str = Depends(require_account),
):
    """Distinct rpa_status values that actually exist (drives the filter select)."""
    return query_service.list_status_options(db, account)


@router.get("/sync-status", response_model=RechargeSyncStatusOut)
def get_sync_status(
    db: Session = Depends(get_db),
    account: str = Depends(require_account),
):
    """Most recent successful sync time, used by the top bar instead of a static label."""
    return {"last_synced_at": query_service.get_last_sync_time(db, account)}


@router.get("/export")
def export_recharges(
    preset: str = Query("today"),
    mode: str = Query("quick"),
    start_date: datetime | None = Query(None),
    end_date: datetime | None = Query(None),
    status: str = Query("all"),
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

    Same filters and company isolation as records/metrics. ``columns`` is a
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
        status=status,
        keyword=keyword,
        company_id=company_id,
        columns=column_keys,
        lang=language,
        include_summary=include_summary,
        include_detail=include_detail,
    )
    filename = export_service.build_filename(lang=language)
    return Response(
        content=file_bytes,
        media_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
        headers={
            "Content-Disposition": export_service.encode_content_disposition(filename)
        },
    )

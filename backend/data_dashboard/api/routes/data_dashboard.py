"""Data dashboard endpoints: company options and daily snapshot reads.

Mounted under the shared /api/v1 prefix. The endpoints stay thin: they take
the query parameters and delegate to a service. The company dropdown is read
live; every metric and chart is served from the latest daily snapshot rather
than aggregated on the request.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from management.app.api.deps import require_account
from management.app.core.database import get_db
from employee.core.gac_database import get_gac_db
from data_dashboard.schemas.data_dashboard import (
    DashboardCompanyListOut,
    DailyTrendOut,
    DataDashboardMetricsOut,
    DataDashboardSnapshotOut,
    OrderCompositionOut,
)
from data_dashboard.services import (
    metrics_service,
    snapshot_query_service,
)

# Month query must be a valid YYYY-MM; invalid values are rejected with 422.
MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"

router = APIRouter(prefix="/data-dashboard", tags=["data-dashboard"])


def resolve_month(month: str | None) -> str:
    """Default an omitted month to the current calendar month."""
    return month or datetime.now().strftime("%Y-%m")


@router.get("/companies", response_model=DashboardCompanyListOut)
def list_companies(
    gac_db: Session = Depends(get_gac_db),
    mgmt_db: Session = Depends(get_db),
    account: str = Depends(require_account),
):
    """List companies for the admin filter. Tenants are rejected with 403."""
    return {"items": metrics_service.list_companies(gac_db, mgmt_db, account)}


@router.get("/snapshot", response_model=DataDashboardSnapshotOut)
def get_snapshot(
    company_id: int | None = Query(None),
    db: Session = Depends(get_db),
    gac_db: Session = Depends(get_gac_db),
    account: str = Depends(require_account),
):
    """Fixed top cards: live gac_pay allocation balance + snapshot headcount."""
    return snapshot_query_service.get_snapshot(
        db, gac_db, account, company_id
    )


@router.get("/metrics", response_model=DataDashboardMetricsOut)
def get_metrics(
    month: str | None = Query(None, pattern=MONTH_PATTERN),
    company_id: int | None = Query(None),
    db: Session = Depends(get_db),
    account: str = Depends(require_account),
):
    """Monthly recharge, ride amount and order count for the selected month."""
    return snapshot_query_service.get_metrics(
        db, account, resolve_month(month), company_id
    )


@router.get("/daily-trend", response_model=DailyTrendOut)
def get_daily_trend(
    month: str | None = Query(None, pattern=MONTH_PATTERN),
    company_id: int | None = Query(None),
    db: Session = Depends(get_db),
    account: str = Depends(require_account),
):
    """Daily amount/count points for the spend and combination charts."""
    return snapshot_query_service.get_daily_trend(
        db, account, resolve_month(month), company_id
    )


@router.get("/order-composition", response_model=OrderCompositionOut)
def get_order_composition(
    month: str | None = Query(None, pattern=MONTH_PATTERN),
    company_id: int | None = Query(None),
    db: Session = Depends(get_db),
    account: str = Depends(require_account),
):
    """Approved/pending/open-violation segments for the approval donut."""
    return snapshot_query_service.get_order_composition(
        db, account, resolve_month(month), company_id
    )

"""Read-side queries over the latest daily snapshot.

The dashboard no longer aggregates on each request; it reads the most recent
snapshot. Tenant isolation is enforced here: a tenant is always pinned to its
own company row, while the admin may read the all-companies aggregate (stored
as company_id=0) or a single company.
"""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from employee.services import scope_service
from management.app.services.errors import ServiceError
from data_dashboard.models import snapshot as models

# Snapshot row used for the all-companies aggregate.
ALL_COMPANY_ID = 0


def resolve_row_company_id(
    db: Session, account: str, requested_company_id: int | None
) -> int:
    """Return the snapshot company_id this account is allowed to read."""
    company_scope = scope_service.resolve_company_scope(db, account)
    effective = scope_service.resolve_effective_scope(
        company_scope, requested_company_id
    )
    return ALL_COMPANY_ID if effective is None else effective


def _latest_date(db: Session, model) -> object:
    """Return the most recent snapshot_date present for a table."""
    return db.execute(
        select(func.max(model.snapshot_date))
    ).scalar_one()


def _require_row(row):
    if row is None:
        raise ServiceError("数据尚未同步，请稍后重试", 503)
    return row


def get_snapshot(db: Session, account: str, requested_company_id) -> dict:
    """Fixed top cards (allocation balance + headcount) from the latest snapshot."""
    company_id = resolve_row_company_id(db, account, requested_company_id)
    latest = _latest_date(db, models.CompanySnapshot)
    row = db.execute(
        select(models.CompanySnapshot).where(
            models.CompanySnapshot.snapshot_date == latest,
            models.CompanySnapshot.company_id == company_id,
        )
    ).scalar_one_or_none()
    _require_row(row)
    return {
        "company_id": requested_company_id,
        "available_balance": row.available_balance,
        "employee_count": row.employee_count,
    }


def get_metrics(db: Session, account: str, month: str, requested_company_id) -> dict:
    """Three monthly cards for one company x month from the latest snapshot."""
    company_id = resolve_row_company_id(db, account, requested_company_id)
    latest = _latest_date(db, models.MonthlyMetricSnapshot)
    row = db.execute(
        select(models.MonthlyMetricSnapshot).where(
            models.MonthlyMetricSnapshot.snapshot_date == latest,
            models.MonthlyMetricSnapshot.company_id == company_id,
            models.MonthlyMetricSnapshot.month == month,
        )
    ).scalar_one_or_none()
    _require_row(row)
    return {
        "month": row.month,
        "company_id": requested_company_id,
        "recharge_total_amount": row.recharge_total_amount,
        "ride_amount": row.ride_amount,
        "order_count": row.order_count,
    }


def get_daily_trend(db, account, month: str, requested_company_id) -> dict:
    """Daily points for one company x month from the latest snapshot.

    A missing row is normal: the trend table only holds days that had orders,
    so a company with no orders in the month legitimately has zero rows. Only
    a completely absent snapshot (never synced) is treated as a 503. Empty
    items lets the charts render a valid "no orders this month" state instead
    of failing the whole monthly load.
    """
    company_id = resolve_row_company_id(db, account, requested_company_id)
    latest = _latest_date(db, models.DailyTrendSnapshot)
    if latest is None:  # no snapshot at all -> genuinely not synced
        raise ServiceError("数据尚未同步，请稍后重试", 503)
    rows = db.execute(
        select(models.DailyTrendSnapshot)
        .where(
            models.DailyTrendSnapshot.snapshot_date == latest,
            models.DailyTrendSnapshot.company_id == company_id,
            models.DailyTrendSnapshot.month == month,
        )
        .order_by(models.DailyTrendSnapshot.stat_date)
    ).scalars().all()
    return {
        "month": month,
        "company_id": requested_company_id,
        "items": [
            {
                "date": str(row.stat_date),
                "amount": row.amount,
                "order_count": row.order_count,
            }
            for row in rows
        ],
    }


def get_order_composition(db, account, month: str, requested_company_id) -> dict:
    """Audited order segments for one company x month from the latest snapshot."""
    company_id = resolve_row_company_id(db, account, requested_company_id)
    latest = _latest_date(db, models.OrderCompositionSnapshot)
    row = db.execute(
        select(models.OrderCompositionSnapshot).where(
            models.OrderCompositionSnapshot.snapshot_date == latest,
            models.OrderCompositionSnapshot.company_id == company_id,
            models.OrderCompositionSnapshot.month == month,
        )
    ).scalar_one_or_none()
    _require_row(row)
    return {
        "month": row.month,
        "company_id": requested_company_id,
        "violations": row.violations,
        "approved": row.approved,
        "pending": row.pending,
    }

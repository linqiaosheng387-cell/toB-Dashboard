"""Read-side queries over the latest daily snapshot.

The dashboard no longer aggregates on each request; it reads the most recent
snapshot. Tenant isolation is enforced here: a tenant is always pinned to its
own company row, while the admin may read the all-companies aggregate (stored
as company_id=0) or a single company.
"""
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from employee.services import scope_service
from management.app.services.errors import ServiceError
from data_dashboard.models import snapshot as models
from data_dashboard.services import balance_service, metrics_service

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


def get_snapshot(
    db: Session, gac_db: Session, account: str, requested_company_id
) -> dict:
    """Fixed top cards: live allocation balance + snapshot headcount.

    The balance is read live from gac_pay on every request; the headcount is
    still taken from the latest company snapshot because it changes only once
    a day.
    """
    company_scope = scope_service.resolve_company_scope(db, account)
    effective_scope = scope_service.resolve_effective_scope(
        company_scope, requested_company_id
    )
    row_company_id = (
        ALL_COMPANY_ID if effective_scope is None else effective_scope
    )

    # The two lookups hit different remote hosts. Run them concurrently so the
    # gac balance latency overlaps the headcount query instead of adding to it;
    # the newest snapshot row is read directly in one round trip.
    with ThreadPoolExecutor(max_workers=2) as pool:
        balance_future = pool.submit(
            balance_service.get_available_balance, gac_db, effective_scope
        )
        row = db.execute(
            select(models.CompanySnapshot)
            .where(models.CompanySnapshot.company_id == row_company_id)
            .order_by(models.CompanySnapshot.snapshot_date.desc())
            .limit(1)
        ).scalar_one_or_none()
        available_balance = balance_future.result()

    _require_row(row)
    return {
        "company_id": requested_company_id,
        "available_balance": available_balance,
        "employee_count": row.employee_count,
    }


def get_metrics(db: Session, account: str, month: str, requested_company_id) -> dict:
    """Three monthly cards (snapshot values) with like-for-like period-over-period.

    The displayed totals come from the latest daily snapshot. The three
    ``_mom`` percentages are computed on read over time-aligned windows (the
    running month cut at today versus the previous month cut to the same number
    of days), reusing the same real-time logic as the employee module.
    """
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
    comparison = metrics_service.aggregate_metrics(
        db, account, month, requested_company_id
    )
    return {
        "month": row.month,
        "company_id": requested_company_id,
        "recharge_total_amount": row.recharge_total_amount,
        "ride_amount": row.ride_amount,
        "order_count": row.order_count,
        "recharge_total_amount_mom": comparison["recharge_total_amount_mom"],
        "ride_amount_mom": comparison["ride_amount_mom"],
        "order_count_mom": comparison["order_count_mom"],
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

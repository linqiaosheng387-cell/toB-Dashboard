"""Aggregation service for the data dashboard.

The module owns no business table. Each metric card is delegated to the service
that owns its definition, so the overview numbers always match the detail
modules:

- snapshot (fixed, month-independent)
  - employee_count      -> employee metrics service, cut at the current point
- monthly metrics (driven by the month filter)
  - recharge_total      -> recharge query service
  - ride_amount/orders  -> order query service

Company isolation stays enforced inside every delegated service. The admin
company filter is passed through as ``company_id``; tenant-requested ids are
ignored inside those services.
"""
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from management.app.services.errors import ServiceError
from employee.services import (
    company_service as employee_company_service,
    metrics_service as employee_metrics_service,
    mom_service as employee_mom_service,
    scope_service as employee_scope_service,
    time_windows as employee_time_windows,
)
from order.services import query_service as order_query_service
from recharge.services import query_service as recharge_query_service


def list_companies(gac_db: Session, mgmt_db: Session, account: str) -> list[dict]:
    """Return the admin company dropdown options.

    Reuses the employee module's company catalog (companies that actually have
    employees). Tenants are rejected with 403.
    """
    company_scope = employee_scope_service.resolve_company_scope(mgmt_db, account)
    if company_scope is not None:
        raise ServiceError("仅管理员可访问公司列表", 403)
    return employee_company_service.list_companies(gac_db)


def get_snapshot(
    gac_db: Session,
    db: Session,
    account: str,
    company_id: int | None,
) -> dict:
    """Return the fixed top cards at the current point.

    The result never depends on the month filter. The headcount window is cut
    at now, so it always reflects the current number of employees.
    """
    company_scope = employee_scope_service.resolve_company_scope(db, account)
    effective_scope = employee_scope_service.resolve_effective_scope(
        company_scope, company_id
    )
    (current_begin, current_end), _ = employee_time_windows.comparison_windows(
        None
    )
    employee_metrics = employee_metrics_service.compute_metrics(
        gac_db, effective_scope, current_begin, current_end
    )
    return {
        "company_id": company_id,
        "employee_count": employee_metrics["employee_count"],
    }


def _inclusive_end(end: datetime) -> datetime:
    """Turn a half-open upper bound into an inclusive end for detailed mode.

    A whole-day boundary at 00:00 (e.g. the next month's first day) steps back
    one day; a cut carrying a time component (the running month's ``now``)
    keeps its own calendar day, so the current day is never dropped.
    """
    if (end.hour, end.minute, end.second, end.microsecond) == (0, 0, 0, 0):
        return end - timedelta(days=1)
    return end


def _metrics_over_window(
    db: Session,
    account: str,
    begin: datetime,
    end: datetime,
    company_id: int | None,
) -> dict:
    """Compute the three flow metrics over a half-open ``[begin, end)`` window."""
    inclusive_end = _inclusive_end(end)
    order_metrics = order_query_service.compute_metrics(
        db,
        account,
        preset="all",
        mode="detailed",
        start_date=begin,
        end_date=inclusive_end,
        approval="",
        compliance="",
        process="",
        keyword="",
        company_id=company_id,
    )
    recharge_metrics = recharge_query_service.compute_metrics(
        db,
        account,
        preset="today",
        mode="detailed",
        start_date=begin,
        end_date=inclusive_end,
        status="all",
        keyword="",
        company_id=company_id,
    )
    return {
        "recharge_total_amount": recharge_metrics["total_amount"],
        "ride_amount": order_metrics["total_amount"],
        "order_count": order_metrics["order_count"],
    }


def aggregate_metrics(
    db: Session,
    account: str,
    month: str | None,
    company_id: int | None,
) -> dict:
    """Compute the three monthly cards with like-for-like period-over-period.

    ``comparison_windows`` aligns both sides to the same elapsed length: the
    running month is cut at today and the previous month is cut to the same
    number of days; a finished month is compared against the whole previous
    month. Each ``_mom`` value is the percent change versus that aligned
    window, and is ``None`` when the previous value is zero.
    """
    (current_begin, current_end), (previous_begin, previous_end) = (
        employee_time_windows.comparison_windows(month)
    )
    current = _metrics_over_window(
        db, account, current_begin, current_end, company_id
    )
    previous = _metrics_over_window(
        db, account, previous_begin, previous_end, company_id
    )

    return {
        "month": current_begin.strftime("%Y-%m"),
        "company_id": company_id,
        "recharge_total_amount": current["recharge_total_amount"],
        "ride_amount": current["ride_amount"],
        "order_count": current["order_count"],
        "recharge_total_amount_mom": employee_mom_service._mom_pct(
            current["recharge_total_amount"],
            previous["recharge_total_amount"],
        ),
        "ride_amount_mom": employee_mom_service._mom_pct(
            current["ride_amount"], previous["ride_amount"]
        ),
        "order_count_mom": employee_mom_service._mom_pct(
            current["order_count"], previous["order_count"]
        ),
    }

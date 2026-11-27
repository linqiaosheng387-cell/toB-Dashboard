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
from datetime import timedelta

from sqlalchemy.orm import Session

from management.app.services.errors import ServiceError
from employee.services import (
    company_service as employee_company_service,
    metrics_service as employee_metrics_service,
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


def aggregate_metrics(
    db: Session,
    account: str,
    month: str | None,
    company_id: int | None,
) -> dict:
    """Compute the three monthly cards over one shared month/company scope."""
    month_begin, month_end = employee_time_windows.month_window(month)
    resolved_month = month_begin.strftime("%Y-%m")
    # Detailed-mode end date is inclusive; the delegated services add one day
    # to build the half-open [month_begin, month_end) window.
    last_day = month_end - timedelta(days=1)

    order_metrics = order_query_service.compute_metrics(
        db,
        account,
        preset="all",
        mode="detailed",
        start_date=month_begin,
        end_date=last_day,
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
        start_date=month_begin,
        end_date=last_day,
        status="all",
        keyword="",
        company_id=company_id,
    )

    return {
        "month": resolved_month,
        "company_id": company_id,
        "recharge_total_amount": recharge_metrics["total_amount"],
        "ride_amount": order_metrics["total_amount"],
        "order_count": order_metrics["order_count"],
    }

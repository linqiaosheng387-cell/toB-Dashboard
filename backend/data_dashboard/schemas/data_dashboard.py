"""Request/response schemas for the data dashboard module.

The data dashboard owns no business table: it only aggregates metric cards
owned by the employee, order and recharge modules.
"""
from decimal import Decimal

from pydantic import BaseModel


class DashboardCompanyOut(BaseModel):
    """One selectable company for the admin company filter."""

    company_id: int
    company_name: str


class DashboardCompanyListOut(BaseModel):
    """Companies available in the admin company dropdown."""

    items: list[DashboardCompanyOut]


class DataDashboardSnapshotOut(BaseModel):
    """Current-point fixed cards, independent of the month filter.

    The allocation balance is read live from gac_pay.company_balance on every
    request; the headcount is taken from the latest daily snapshot (it changes
    only once a day).
    """

    # Echo of the admin company filter; None means every company. The filter
    # is admin-only: a tenant's requested id is ignored on the backend.
    company_id: int | None
    # gac_pay amount_to_allocate: corporate balance waiting to be allocated.
    available_balance: Decimal
    # Headcount at the current point, delegated to the employee module.
    employee_count: int


class DataDashboardMetricsOut(BaseModel):
    """Monthly metric cards for the selected month and company scope.

    These three cards are the only ones affected by the month filter.
    """

    # Echo of the effective calendar month (YYYY-MM) used by every card.
    month: str
    # Echo of the admin company filter; None means every company. The filter
    # is admin-only: a tenant's requested id is ignored on the backend.
    company_id: int | None
    # Delegated to the recharge module's total recharge amount metric.
    recharge_total_amount: Decimal
    # Delegated to the order module's total order amount metric.
    ride_amount: Decimal
    # Delegated to the order module's order count metric.
    order_count: int
    # Percent change vs the time-aligned previous period (same elapsed days for
    # the running month; None when the previous value is zero or missing).
    recharge_total_amount_mom: Decimal | None = None
    ride_amount_mom: Decimal | None = None
    order_count_mom: Decimal | None = None


class DailyTrendPointOut(BaseModel):
    """One calendar day's aggregated orders (only days with orders appear)."""

    # Calendar day, YYYY-MM-DD.
    date: str
    # Sum of order amounts on that day.
    amount: Decimal
    # Number of orders on that day.
    order_count: int


class DailyTrendOut(BaseModel):
    """Daily points driving the spend trend and cumulative trend charts."""

    month: str
    company_id: int | None
    items: list[DailyTrendPointOut]


class OrderCompositionOut(BaseModel):
    """Mutually exclusive order segments driving the approval donut."""

    month: str
    company_id: int | None
    # Audited and approved, excluding open violations.
    approved: int
    # Audited and not approved, excluding open violations.
    pending: int
    # Audited, violation and not yet solved.
    violations: int

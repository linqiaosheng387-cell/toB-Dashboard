"""Request/response schemas and module constants for the employee module."""
from decimal import Decimal

from pydantic import BaseModel

# HUAWEI is the only company with a recharge-threshold rule (gac_user.company_id).
HUAWEI_COMPANY_ID = 14
# HUAWEI employees absent from recharge_list default to this threshold.
DEFAULT_RECHARGE_THRESHOLD = Decimal("30000")


class EmployeeRowOut(BaseModel):
    """One employee detail row."""

    user_id: str
    user_name: str | None
    phone: str | None
    wallet_balance: Decimal | None
    recharge_threshold: Decimal | None
    month_spend: Decimal
    month_recharge: Decimal


class EmployeeListOut(BaseModel):
    """Paginated employee rows plus the total matching count."""

    items: list[EmployeeRowOut]
    total: int
    page: int
    page_size: int


class EmployeeMetricsOut(BaseModel):
    """Metric cards for the employee module."""

    employee_count: int
    wallet_total: Decimal
    taxi_employee_count: int
    ride_amount: Decimal
    recharge_amount: Decimal
    # Month-over-month percentage change vs the previous calendar month.
    # Only the three flow metrics keep a comparison; None means it cannot be
    # computed (previous value is zero).
    taxi_employee_count_mom: Decimal | None = None
    ride_amount_mom: Decimal | None = None
    recharge_amount_mom: Decimal | None = None


class CompanyOut(BaseModel):
    """One selectable company for the admin filter."""

    company_id: int
    company_name: str


class CompanyListOut(BaseModel):
    """Companies that actually have employees, for the admin dropdown."""

    items: list[CompanyOut]

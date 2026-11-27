"""Request/response schemas for the order module."""
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel


class OrderRecordOut(BaseModel):
    """One enterprise order row with derived, i18n-ready status codes.

    The department id (dept_id) and the internal company_id are deliberately
    excluded: company isolation is enforced on the backend and the department
    is not displayed yet.

    order_id is a 19-digit bigint beyond JavaScript's safe integer range, so
    it is serialized as a string to keep every digit (a JSON number would be
    rounded by the browser).
    """

    order_id: str
    user_id: int
    driver_id: int | None
    phone: str
    start_city: str
    end_city: str
    total_amount: Decimal
    distance: Decimal
    create_time: datetime
    # Derived codes. Unmatched (not yet audited) orders return not_applicable
    # for all three, which the page renders as a dash.
    approval_status: str
    compliance_status: str
    process_status: str


class OrderListOut(BaseModel):
    """Paginated order rows plus the total matching count."""

    items: list[OrderRecordOut]
    total: int
    page: int
    page_size: int


class OrderMetricsOut(BaseModel):
    """Metric cards computed over the same filtered scope as the detail table."""

    order_count: int
    total_amount: Decimal


class OrderStatusOptionsOut(BaseModel):
    """Distinct status codes actually present, one list per filter group."""

    approval: list[str]
    compliance: list[str]
    process: list[str]


class OrderCompanyOut(BaseModel):
    """One company option for the admin company filter."""

    company_id: int
    company_name: str


class OrderCompanyListOut(BaseModel):
    """Companies that have at least one synced order."""

    items: list[OrderCompanyOut]


class OrderSyncStatusOut(BaseModel):
    """Most recent sync time (MAX(synced_at)) for this account."""

    last_synced_at: datetime | None

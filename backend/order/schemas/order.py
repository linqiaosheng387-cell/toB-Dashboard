"""Request/response schemas for the order module.

The grain is one ride-fare payment (journal_desc = '支付车费'). order_id is a
19-digit bigint beyond JavaScript's safe integer range, so it is serialized as
a string to keep every digit. The amount is a positive display magnitude; the
signed negative value stays backend-only. Refunds and top-ups are not stored.
"""
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel


class OrderRecordOut(BaseModel):
    """One fare payment tied to an enterprise order, with derived status codes.

    The department id (dept_id) and internal company_id are excluded: company
    isolation is enforced on the backend and the department is not displayed.
    """

    order_id: str
    # Journal id, used by the frontend as a stable row key (not displayed).
    journal_id: str
    user_id: int
    driver_id: int | None
    phone: str
    start_city: str
    end_city: str
    start_address: str
    end_address: str
    car_type_name: str
    car_number: str
    car_model: str
    # Positive display magnitude (the signed journal value is backend-only).
    amount: Decimal
    distance: Decimal
    order_create_time: datetime
    pay_time: datetime
    # Derived codes. Unmatched (not yet audited) entries return not_applicable
    # for all three, which the page renders as a dash.
    approval_status: str
    compliance_status: str
    process_status: str


class OrderListOut(BaseModel):
    """Paginated fare-payment rows plus the total matching row count."""

    items: list[OrderRecordOut]
    total: int
    page: int
    page_size: int


class OrderMetricsOut(BaseModel):
    """Distinct order count and total fare deductions over the scope."""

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

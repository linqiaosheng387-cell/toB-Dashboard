"""Request/response schemas for the recharge module."""
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class RechargeRecordOut(BaseModel):
    """One recharge detail row (user name is deliberately not included)."""

    model_config = ConfigDict(from_attributes=True)

    recharge_id: int
    employee_id: str | None
    phone: str
    actual_amount: Decimal
    balance_after: Decimal
    create_time: datetime
    rpa_status: str
    result_label: str


class RechargeListOut(BaseModel):
    """Paginated detail rows plus the total matching count."""

    items: list[RechargeRecordOut]
    total: int
    page: int
    page_size: int


class RechargeMetricsOut(BaseModel):
    """Metric cards computed over the same filtered scope as the detail table."""

    total_amount: Decimal
    queue_count: int
    employee_count: int


class RechargeStatusOptionOut(BaseModel):
    """One rpa_status value that actually exists in the local table."""

    value: str
    label: str


class RechargeSyncStatusOut(BaseModel):
    """Most recent successful sync time (MAX(synced_at)) for this account."""

    last_synced_at: datetime | None

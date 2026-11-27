"""ORM model for the local synced order table (tob_order_records).

It uses the management app's shared declarative Base and engine, because the
synced table lives in the management database (emobility_data_structure).

The main source is gac_order.order_info (only status = 9, enterprise orders
with user_company_id > 0, created in/after May 2026). The three audit flags
come from emobility_data_structure.corporate_daily_audit_0610, joined on
order_id. ``audit_matched`` records whether such an audit row exists: orders
without one are not yet audited (the audit table refreshes daily), so the read
side shows a dash rather than "not approved". Field mapping:
    order_id     <- order_info.order_id      (idempotent upsert key)
    company_id   <- order_info.user_company_id
    dept_id      <- order_info.user_company_dept_id (retained, not displayed)
    user_id      <- order_info.user_id
    driver_id    <- order_info.driver_id
    phone        <- order_info.user_phone
    start_city / end_city <- order_info
    total_amount <- order_info.charge_total_amount
    distance     <- order_info.charge_distance
    audit_matched <- 1 if an audit row exists, else 0
    is_approved / is_violation / violation_solved <- audit table (default 0)
    create_time  <- order_info.create_time
"""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    DateTime,
    Integer,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from management.app.core.database import Base


class OrderRecord(Base):
    """Processed copy of an enterprise order, refreshed every hour."""

    __tablename__ = "tob_order_records"
    __table_args__ = (
        UniqueConstraint("order_id", name="uk_order_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    # gac_order.order_info.order_id; used for the idempotent upsert.
    order_id: Mapped[int] = mapped_column(BigInteger, index=True)
    # order_info.user_company_id; drives enforced row-level company isolation.
    company_id: Mapped[str] = mapped_column(String(32), index=True)
    # order_info.user_company_dept_id; retained for later use, never sent to UI.
    dept_id: Mapped[int] = mapped_column(BigInteger)
    user_id: Mapped[int] = mapped_column(BigInteger, index=True)
    driver_id: Mapped[int | None] = mapped_column(Integer)
    phone: Mapped[str] = mapped_column(String(20))
    start_city: Mapped[str] = mapped_column(String(64))
    end_city: Mapped[str] = mapped_column(String(64))
    total_amount: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    distance: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    # 1 when an audit row exists for this order; 0 = not audited yet (dash).
    audit_matched: Mapped[int] = mapped_column(SmallInteger, index=True)
    # Raw audit flags (0/1); display codes are derived in the status service.
    is_approved: Mapped[int] = mapped_column(SmallInteger, index=True)
    is_violation: Mapped[int] = mapped_column(SmallInteger, index=True)
    violation_solved: Mapped[int] = mapped_column(SmallInteger, index=True)
    create_time: Mapped[datetime] = mapped_column(DateTime, index=True)
    synced_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now()
    )

"""ORM model for the local synced order table (tob_order_records).

The grain is one ride-fare payment journal entry (journal_desc = '支付车费'),
not one order. Only taxi fare deductions are kept; refunds, wallet top-ups and
other wallet movements are deliberately excluded. The two sources live on the
same GAC MySQL instance, so the sync merges them in the application and writes
one row per fare payment:

- gac_pay.pay_sub_account_journal drives the grain. Each fare payment has a
  globally unique ``id`` (stored as journal_id), a signed negative ``amount``
  (the read side flips it to positive) and the actual payment time
  (journal.create_time).
- gac_order.order_info supplies the order-level fields, repeated on every fare
  payment of the same order: order_id, company/dept, user/driver, phone,
  cities, detailed addresses, car type/plate/model, distance and the original
  order creation time.
- The three audit flags come from emobility_data_structure.corporate_daily_audit_0610
  (management database, different host), keyed by order_id. ``audit_matched``
  records whether an audit row exists; orders without one are not yet audited
  and the read side shows a dash rather than "not approved".

Because the same order_id can be deducted in more than one fare payment
(wallet balance split across a few charges), order_id is intentionally not
unique; journal_id is the unique, idempotent upsert key so no payment is ever
overwritten.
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
    """One ride-fare payment tied to an enterprise order."""

    __tablename__ = "tob_order_records"
    __table_args__ = (
        UniqueConstraint("journal_id", name="uk_journal_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    # pay_sub_account_journal.id; globally unique idempotent upsert key.
    journal_id: Mapped[int] = mapped_column(BigInteger, index=True)
    # gac_order.order_info.order_id; NOT unique (split payments per order).
    order_id: Mapped[int] = mapped_column(BigInteger, index=True)
    # order_info.user_company_id; drives enforced row-level company isolation.
    company_id: Mapped[str] = mapped_column(String(32), index=True)
    # order_info.user_company_dept_id; retained, never sent to the UI.
    dept_id: Mapped[int] = mapped_column(BigInteger)
    user_id: Mapped[int] = mapped_column(BigInteger, index=True)
    driver_id: Mapped[int | None] = mapped_column(Integer)
    phone: Mapped[str] = mapped_column(String(20))
    start_city: Mapped[str] = mapped_column(String(64))
    end_city: Mapped[str] = mapped_column(String(64))
    start_address: Mapped[str] = mapped_column(String(255))
    end_address: Mapped[str] = mapped_column(String(255))
    # Service tier (e.g. 经济型/豪华型); license plate; car_model used as 品牌名称.
    car_type_name: Mapped[str] = mapped_column(String(64))
    car_number: Mapped[str] = mapped_column(String(32))
    car_model: Mapped[str] = mapped_column(String(64))
    # Signed fare-payment amount (negative or zero), wide precision.
    amount: Mapped[Decimal] = mapped_column(Numeric(20, 2))
    distance: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    # 1 when an audit row exists for this order; 0 = not audited yet (dash).
    audit_matched: Mapped[int] = mapped_column(SmallInteger, index=True)
    # Raw audit flags (0/1); display codes are derived in the status service.
    is_approved: Mapped[int] = mapped_column(SmallInteger, index=True)
    is_violation: Mapped[int] = mapped_column(SmallInteger, index=True)
    violation_solved: Mapped[int] = mapped_column(SmallInteger, index=True)
    # Original order creation time (order_info.create_time).
    order_create_time: Mapped[datetime] = mapped_column(DateTime, index=True)
    # Actual payment time (journal.create_time); drives filtering and metrics.
    pay_time: Mapped[datetime] = mapped_column(DateTime, index=True)
    synced_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now()
    )

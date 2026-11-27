"""ORM model for the local synced recharge table (tob_recharge_records).

It uses the management app's shared declarative Base and engine, because the
synced table lives in the same management database as the accounts.

The data source is gac_pay.pay_sub_account_journal (enterprise wallet sub-account
journals). Local field names are kept stable for the read side; the mapping from
the source columns happens in sync_service:
    recharge_id  <- journal.id            (primary key of the source row)
    employee_id  <- journal.user_id       (displayed as 用户ID / User ID)
    actual_amount <- journal.amount
    balance_after <- journal.sum_amount
    phone        <- gac_user.user.phone
    company_id   <- gac_user.user_company.company_id
"""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    DateTime,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from management.app.core.database import Base


class RechargeRecord(Base):
    """Processed copy of gac_pay.pay_sub_account_journal, refreshed every two hours."""

    __tablename__ = "tob_recharge_records"
    __table_args__ = (
        UniqueConstraint("recharge_id", name="uk_recharge_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    # pay_sub_account_journal.id; used for idempotent upsert.
    recharge_id: Mapped[int] = mapped_column(BigInteger, index=True)
    # Source user_id; kept under the stable local name employee_id.
    employee_id: Mapped[str | None] = mapped_column(String(32), index=True)
    company_id: Mapped[str] = mapped_column(String(32), index=True)
    phone: Mapped[str] = mapped_column(String(32))
    actual_amount: Mapped[Decimal] = mapped_column(Numeric(20, 2))
    balance_after: Mapped[Decimal] = mapped_column(Numeric(20, 2))
    rpa_status: Mapped[str] = mapped_column(String(16), index=True)
    # Safe result code; raw upstream errors are never stored here.
    result_label: Mapped[str] = mapped_column(String(64))
    create_time: Mapped[datetime] = mapped_column(DateTime, index=True)
    synced_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now()
    )

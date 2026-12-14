"""ORM model for the frozen wallet-to-company registry (tob_wallet_registry).

A row binds one enterprise sub-account (``pay_sub_account_journal.sub_account_id``)
to the company that owned the wallet at payment time. The mapping is
insert-only: once a wallet is registered, its company is never updated even if
the employee later transfers, so historical fare payments stay on the original
company's ledger. When an employee transfers, the source system creates a new
sub-account, which is registered separately to the new company.
"""
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from management.app.core.database import Base


class WalletRegistry(Base):
    """One immutable sub-account -> company binding."""

    __tablename__ = "tob_wallet_registry"
    __table_args__ = (
        UniqueConstraint("sub_account_id", name="uk_wallet_sub_account"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    # pay_sub_account_journal.sub_account_id; the paying enterprise wallet.
    sub_account_id: Mapped[int] = mapped_column(BigInteger, index=True)
    # Frozen owning company id, stored as string to match tob_order_records.
    company_id: Mapped[str] = mapped_column(String(32), index=True)
    # How the binding was derived: dominant order company / current membership.
    source: Mapped[str] = mapped_column(String(20))
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now()
    )

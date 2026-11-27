"""ORM models for the daily data-dashboard snapshot tables.

The dashboard is refreshed once a day (Beijing time 17:00). Each run writes a
full, idempotent snapshot keyed by ``snapshot_date``; the read side always
serves the latest snapshot. All four tables live in the management database and
use the shared declarative Base.

``company_id = 0`` represents the all-companies aggregate; real companies use
their Lagride company id. The unique constraints make re-runs safe (the sync
upserts on these keys).
"""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Date,
    DateTime,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from management.app.core.database import Base


class CompanySnapshot(Base):
    """Fixed top cards per company (allocation balance + headcount)."""

    __tablename__ = "tob_dashboard_company_snapshot"
    __table_args__ = (
        UniqueConstraint(
            "snapshot_date", "company_id", name="uk_company_snapshot"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    # Calendar day this snapshot belongs to (Beijing time).
    snapshot_date: Mapped[date] = mapped_column(Date, index=True)
    # 0 = all companies; otherwise the Lagride company id.
    company_id: Mapped[int] = mapped_column(Integer, index=True)
    # Display name; "all companies" uses a localized aggregate label.
    company_name: Mapped[str] = mapped_column(String(128))
    # Lagride amountToAllocate: corporate balance waiting to be allocated.
    available_balance: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    # Current headcount, delegated to the employee module.
    employee_count: Mapped[int] = mapped_column(Integer)
    synced_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now()
    )


class MonthlyMetricSnapshot(Base):
    """Three monthly metric cards for one company x month."""

    __tablename__ = "tob_dashboard_monthly_metrics"
    __table_args__ = (
        UniqueConstraint(
            "snapshot_date", "company_id", "month", name="uk_monthly_metric"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    snapshot_date: Mapped[date] = mapped_column(Date, index=True)
    company_id: Mapped[int] = mapped_column(Integer, index=True)
    # Calendar month, YYYY-MM.
    month: Mapped[str] = mapped_column(String(7), index=True)
    # Recharge module total recharge amount.
    recharge_total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    # Order module total ride amount.
    ride_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    # Order module order count.
    order_count: Mapped[int] = mapped_column(Integer)
    synced_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now()
    )


class DailyTrendSnapshot(Base):
    """One calendar day's aggregated orders (drives both line charts)."""

    __tablename__ = "tob_dashboard_daily_trend"
    __table_args__ = (
        UniqueConstraint(
            "snapshot_date",
            "company_id",
            "stat_date",
            name="uk_daily_trend",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    snapshot_date: Mapped[date] = mapped_column(Date, index=True)
    company_id: Mapped[int] = mapped_column(Integer, index=True)
    month: Mapped[str] = mapped_column(String(7), index=True)
    # Calendar day, YYYY-MM-DD.
    stat_date: Mapped[date] = mapped_column(Date, index=True)
    # Sum of order amounts on that day.
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    # Number of orders on that day.
    order_count: Mapped[int] = mapped_column(Integer)
    synced_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now()
    )


class OrderCompositionSnapshot(Base):
    """Mutually exclusive audited order segments for one company x month."""

    __tablename__ = "tob_dashboard_order_composition"
    __table_args__ = (
        UniqueConstraint(
            "snapshot_date",
            "company_id",
            "month",
            name="uk_composition",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    snapshot_date: Mapped[date] = mapped_column(Date, index=True)
    company_id: Mapped[int] = mapped_column(Integer, index=True)
    month: Mapped[str] = mapped_column(String(7), index=True)
    # Audited and approved, excluding open violations.
    approved: Mapped[int] = mapped_column(Integer)
    # Audited and not approved, excluding open violations.
    pending: Mapped[int] = mapped_column(Integer)
    # Audited, violation and not yet solved.
    violations: Mapped[int] = mapped_column(Integer)
    synced_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now()
    )

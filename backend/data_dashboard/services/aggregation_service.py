"""Local-table aggregation used to build the daily snapshot.

Each scope (None = all companies, otherwise a company id) is aggregated with a
few queries that cover the whole history window; the sync service then groups
the per-day rows into months in Python. This keeps the number of database
round-trips small instead of looping one query per company x month.

The source tables store company ids as strings, so an integer scope is
converted there. The metric definitions mirror the order/recharge read side.
"""
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from order.models.order import OrderRecord
from recharge.models.recharge import RechargeRecord
from employee.models.gac_tables import user_company


def headcount(gac_db, scope: int | None, cutoff) -> int:
    """Distinct employees linked before the cutoff (mirrors employee headcount)."""
    stmt = select(func.count(func.distinct(user_company.c.user_id))).where(
        user_company.c.create_time < cutoff
    )
    if scope is not None:
        stmt = stmt.where(user_company.c.company_id == scope)
    return gac_db.execute(stmt).scalar_one()


def _scope_where(scope: int | None, column):
    return [] if scope is None else [column == str(scope)]


def daily_orders_full(
    db: Session, scope: int | None, begin, end
) -> list:
    """Per-day order aggregation over the whole window.

    Rows: (stat_date, total_amount, order_count), only days with fare payments.
    Time uses pay_time; amount flips the signed fare deductions to positive;
    order count is distinct (split payments must not double-count).
    """
    day = func.date(OrderRecord.pay_time)
    stmt = (
        select(
            day,
            func.coalesce(-func.sum(OrderRecord.amount), Decimal("0")),
            func.count(func.distinct(OrderRecord.order_id)),
        )
        .where(
            OrderRecord.pay_time >= begin,
            OrderRecord.pay_time < end,
            *_scope_where(scope, OrderRecord.company_id),
        )
        .group_by(day)
        .order_by(day)
    )
    return db.execute(stmt).all()


def daily_recharge_full(
    db: Session, scope: int | None, begin, end
) -> list:
    """Per-day recharge aggregation over the whole window.

    Rows: (stat_date, total_amount).
    """
    day = func.date(RechargeRecord.create_time)
    stmt = (
        select(
            day,
            func.coalesce(func.sum(RechargeRecord.actual_amount), Decimal("0")),
        )
        .where(
            RechargeRecord.create_time >= begin,
            RechargeRecord.create_time < end,
            *_scope_where(scope, RechargeRecord.company_id),
        )
        .group_by(day)
        .order_by(day)
    )
    return db.execute(stmt).all()


def composition_full(
    db: Session, scope: int | None, begin, end
) -> list:
    """Per-day audited flag combinations with their counts.

    Rows: (stat_date, audit_matched, is_approved, is_violation,
    violation_solved, count). The sync service applies the mutually exclusive
    classification in Python.
    """
    day = func.date(OrderRecord.pay_time)
    stmt = (
        select(
            day,
            OrderRecord.audit_matched,
            OrderRecord.is_approved,
            OrderRecord.is_violation,
            OrderRecord.violation_solved,
            func.count(func.distinct(OrderRecord.order_id)),
        )
        .where(
            OrderRecord.pay_time >= begin,
            OrderRecord.pay_time < end,
            *_scope_where(scope, OrderRecord.company_id),
        )
        .group_by(
            day,
            OrderRecord.audit_matched,
            OrderRecord.is_approved,
            OrderRecord.is_violation,
            OrderRecord.violation_solved,
        )
        .order_by(day)
    )
    return db.execute(stmt).all()

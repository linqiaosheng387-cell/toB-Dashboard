"""Chart queries for the data dashboard.

Both charts read the local synced order table and reuse the order module's
company scope resolution, so the charts stay consistent with the order detail
page. Company isolation is enforced through the same effective scope.

- daily_order_trend: one aggregated point per calendar day that has orders;
  days without orders are omitted so the frontend can break the line.
- order_composition: mutually exclusive audited segments (open violations,
  approved, pending) for the approval donut.
"""
from decimal import Decimal

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from employee.services import time_windows
from order.models.order import OrderRecord
from order.services import query_service as order_query_service


def _resolve_scope(
    db: Session, account: str, company_id: int | None
) -> str | None:
    """Resolve the enforced/effective order company scope."""
    company_scope = order_query_service.resolve_company_scope(db, account)
    return order_query_service.resolve_effective_scope(
        company_scope, company_id
    )


def daily_order_trend(
    db: Session,
    account: str,
    month: str | None,
    company_id: int | None,
) -> dict:
    """Return daily amount/count points for the selected month."""
    effective_scope = _resolve_scope(db, account, company_id)
    month_begin, month_end = time_windows.month_window(month)
    resolved_month = month_begin.strftime("%Y-%m")

    day = func.date(OrderRecord.pay_time)
    stmt = (
        select(
            day.label("day"),
            func.coalesce(-func.sum(OrderRecord.amount), Decimal("0")),
            func.count(func.distinct(OrderRecord.order_id)),
        )
        .where(
            OrderRecord.pay_time >= month_begin,
            OrderRecord.pay_time < month_end,
        )
        .group_by(day)
        .order_by(day)
    )
    if effective_scope is not None:
        stmt = stmt.where(OrderRecord.company_id == effective_scope)

    rows = db.execute(stmt).all()
    return {
        "month": resolved_month,
        "company_id": company_id,
        "items": [
            {
                "date": str(row[0]),
                "amount": row[1],
                "order_count": row[2],
            }
            for row in rows
        ],
    }


def order_composition(
    db: Session,
    account: str,
    month: str | None,
    company_id: int | None,
) -> dict:
    """Return the three mutually exclusive audited order segments."""
    effective_scope = _resolve_scope(db, account, company_id)
    month_begin, month_end = time_windows.month_window(month)
    resolved_month = month_begin.strftime("%Y-%m")

    # Only audited orders carry approval/compliance information. Collapse to
    # one row per order first so split payments never double-count.
    base = select(
        OrderRecord.order_id.label("order_id"),
        func.max(OrderRecord.is_violation).label("is_violation"),
        func.max(OrderRecord.violation_solved).label("violation_solved"),
        func.max(OrderRecord.is_approved).label("is_approved"),
    ).where(
        OrderRecord.audit_matched == 1,
        OrderRecord.pay_time >= month_begin,
        OrderRecord.pay_time < month_end,
    )
    if effective_scope is not None:
        base = base.where(OrderRecord.company_id == effective_scope)
    sub = base.group_by(OrderRecord.order_id).subquery()

    # Open violations are counted first; every other audited order falls into
    # an approval segment, keeping the three groups mutually exclusive.
    open_violation = (sub.c.is_violation == 1) & (
        sub.c.violation_solved == 0
    )
    row = db.execute(
        select(
            func.coalesce(
                func.sum(case((open_violation, 1), else_=0)), 0
            ),
            func.coalesce(
                func.sum(
                    case(
                        (open_violation, 0),
                        (sub.c.is_approved == 1, 1),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case(
                        (open_violation, 0),
                        (sub.c.is_approved == 0, 1),
                        else_=0,
                    )
                ),
                0,
            ),
        )
    ).one()

    return {
        "month": resolved_month,
        "company_id": company_id,
        "violations": int(row[0]),
        "approved": int(row[1]),
        "pending": int(row[2]),
    }

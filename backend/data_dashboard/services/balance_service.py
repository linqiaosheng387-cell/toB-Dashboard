"""Real-time corporate allocation balance read from gac_pay.company_balance.

Unlike the daily snapshot, this value is queried on every request so it is
always current rather than a day-old stored number. The remote gac connection
is pooled and kept alive by the startup keepalive task, so a single indexed
aggregate returns in roughly 200ms instead of paying the ~3.3s connect cost.
"""
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from employee.models.gac_tables import company_balance


def get_available_balance(gac_db: Session, company_scope: int | None) -> Decimal:
    """Return amount_to_allocate for one company or the sum across all.

    ``company_scope`` None means every company. The table has no aggregate
    row (no company_id=0), so the all-companies value is a SUM; a company
    with no row is treated as a zero balance instead of failing the request.
    """
    if company_scope is None:
        return gac_db.execute(
            select(
                func.coalesce(
                    func.sum(company_balance.c.amount_to_allocate), 0
                )
            )
        ).scalar_one()

    value = gac_db.execute(
        select(company_balance.c.amount_to_allocate).where(
            company_balance.c.company_id == company_scope
        )
    ).scalar_one_or_none()
    return Decimal("0") if value is None else value

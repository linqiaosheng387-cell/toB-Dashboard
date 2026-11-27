"""HUAWEI-only recharge threshold rules, backed by management.recharge_list."""
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from employee.models.gac_tables import recharge_list
from employee.schemas.employee import DEFAULT_RECHARGE_THRESHOLD, HUAWEI_COMPANY_ID


def load_threshold_map(db: Session, user_ids: list[int]) -> dict[int, Decimal]:
    """Return user_id -> recharge_amount for users present in recharge_list."""
    if not user_ids:
        return {}
    rows = db.execute(
        select(recharge_list.c.user_id, recharge_list.c.recharge_amount).where(
            recharge_list.c.user_id.in_(user_ids)
        )
    ).all()
    return {int(uid): Decimal(str(amount)) for uid, amount in rows}


def resolve_threshold(
    row_company_id: int, user_id: int, stored: Decimal | None
) -> Decimal | None:
    """Return the threshold for one employee row.

    Non-HUAWEI companies always show None. HUAWEI employees use the stored
    recharge_amount when present, otherwise the default 30000. The row's own
    company_id (not the login scope) drives the rule, so a super admin viewing
    every company still gets correct per-row values.
    """
    if row_company_id != HUAWEI_COMPANY_ID:
        return None
    if stored is None:
        return DEFAULT_RECHARGE_THRESHOLD
    return stored

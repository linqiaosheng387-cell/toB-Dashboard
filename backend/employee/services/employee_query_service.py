"""Employee list assembly: base info, wallet and monthly journal aggregates."""
from datetime import datetime

from sqlalchemy import Select, and_, case, func, or_, select, String
from sqlalchemy.orm import Session

from employee.models.gac_tables import (
    journal,
    pay_sub_account,
    user,
    user_company,
)
from employee.services import threshold_service, time_windows

WALLET_TYPE = 7
SPEND_DESCS = ("支付车费", "车费退款")
RECHARGE_DESCS = ("绑定如祺通", "绑定企业钱包", "Recharge the balance")


def _spend_subquery(month_begin: datetime, month_end: datetime) -> Select:
    """Per-user net monthly spend (positive) over type-7 wallet journals."""
    pay_sum = func.sum(
        case((journal.c.journal_desc == "支付车费", journal.c.amount), else_=0)
    )
    refund_sum = func.sum(
        case((journal.c.journal_desc == "车费退款", journal.c.amount), else_=0)
    )
    return (
        select(
            journal.c.user_id.label("j_user_id"),
            (-pay_sum - refund_sum).label("spend"),
        )
        .where(
            journal.c.sub_account_type == WALLET_TYPE,
            journal.c.journal_desc.in_(SPEND_DESCS),
            journal.c.create_time >= month_begin,
            journal.c.create_time < month_end,
        )
        .group_by(journal.c.user_id)
        .subquery()
    )


def _recharge_subquery(month_begin: datetime, month_end: datetime) -> Select:
    """Per-user total monthly recharge into the type-7 wallet."""
    return (
        select(
            journal.c.user_id.label("j_user_id"),
            func.sum(journal.c.amount).label("recharged"),
        )
        .where(
            journal.c.sub_account_type == WALLET_TYPE,
            journal.c.journal_desc.in_(RECHARGE_DESCS),
            journal.c.create_time >= month_begin,
            journal.c.create_time < month_end,
        )
        .group_by(journal.c.user_id)
        .subquery()
    )


def _build_base(
    company_scope: int | None,
    keyword: str,
    month_begin: datetime,
    month_end: datetime,
) -> Select:
    spend_sq = _spend_subquery(month_begin, month_end)
    recharge_sq = _recharge_subquery(month_begin, month_end)
    wallet = pay_sub_account.alias("wallet")

    stmt = (
        select(
            user_company.c.company_id.label("company_id"),
            user_company.c.user_id.label("user_id"),
            user.c.user_name.label("user_name"),
            user.c.phone.label("phone"),
            (wallet.c.account_amount + wallet.c.frozen_amount).label(
                "wallet_balance"
            ),
            func.coalesce(spend_sq.c.spend, 0).label("month_spend"),
            func.coalesce(recharge_sq.c.recharged, 0).label("month_recharge"),
        )
        .select_from(user_company)
        .outerjoin(user, user.c.user_id == user_company.c.user_id)
        .outerjoin(
            wallet,
            and_(
                wallet.c.user_id == user_company.c.user_id,
                wallet.c.sub_account_type == WALLET_TYPE,
            ),
        )
        .outerjoin(spend_sq, spend_sq.c.j_user_id == user_company.c.user_id)
        .outerjoin(recharge_sq, recharge_sq.c.j_user_id == user_company.c.user_id)
    )

    if company_scope is not None:
        stmt = stmt.where(user_company.c.company_id == company_scope)
    if keyword:
        like = f"%{keyword.strip()}%"
        stmt = stmt.where(
            or_(
                func.cast(user_company.c.user_id, String).like(like),
                user.c.user_name.like(like),
                user.c.phone.like(like),
            )
        )
    return stmt


def list_employees(
    gac_db: Session,
    mgmt_db: Session,
    company_scope: int | None,
    keyword: str,
    page: int,
    page_size: int,
    month_begin: datetime,
    month_end: datetime,
) -> dict:
    """Return one page of company-isolated employees plus the total count."""
    base = _build_base(company_scope, keyword, month_begin, month_end)

    total = gac_db.execute(
        select(func.count()).select_from(base.subquery())
    ).scalar_one()
    rows = gac_db.execute(
        base.order_by(user_company.c.user_id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).mappings().all()

    user_ids = [int(r["user_id"]) for r in rows]
    threshold_map = threshold_service.load_threshold_map(mgmt_db, user_ids)

    items = []
    for r in rows:
        uid = int(r["user_id"])
        items.append(
            {
                "user_id": str(uid),
                "user_name": r["user_name"],
                "phone": r["phone"],
                "wallet_balance": r["wallet_balance"],
                "recharge_threshold": threshold_service.resolve_threshold(
                    int(r["company_id"]), uid, threshold_map.get(uid)
                ),
                "month_spend": r["month_spend"],
                "month_recharge": r["month_recharge"],
            }
        )

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
    }

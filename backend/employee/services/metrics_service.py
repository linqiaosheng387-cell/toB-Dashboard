"""Employee metric cards; every value is scoped to the authenticated company."""
from sqlalchemy import Select, and_, case, func, select
from sqlalchemy.orm import Session

from employee.models.gac_tables import journal, pay_sub_account, user_company
from employee.services import time_windows

WALLET_TYPE = 7
RECHARGE_DESCS = ("绑定如祺通", "绑定企业钱包", "Recharge the balance")


def _company_user_ids(company_scope: int | None) -> Select:
    """Sub-select of user_ids belonging to the enforced company scope."""
    stmt = select(user_company.c.user_id)
    if company_scope is not None:
        stmt = stmt.where(user_company.c.company_id == company_scope)
    return stmt


def _current_wallet_total(gac_db: Session, company_scope: int | None):
    """Current sum of every in-company employee's type-7 wallet balance."""
    wallet = pay_sub_account.alias("m_wallet")
    stmt = (
        select(
            func.coalesce(
                func.sum(
                    case(
                        (wallet.c.sub_account_id.is_(None), 0),
                        else_=wallet.c.account_amount + wallet.c.frozen_amount,
                    )
                ),
                0,
            )
        )
        .select_from(user_company)
        .outerjoin(
            wallet,
            and_(
                wallet.c.user_id == user_company.c.user_id,
                wallet.c.sub_account_type == WALLET_TYPE,
            ),
        )
    )
    if company_scope is not None:
        stmt = stmt.where(user_company.c.company_id == company_scope)
    return gac_db.execute(stmt).scalar_one()


def _headcount(gac_db: Session, company_scope: int | None, month_end) -> int:
    """Month-end headcount: employees linked before the month ended."""
    stmt = select(func.count(func.distinct(user_company.c.user_id))).where(
        user_company.c.create_time < month_end
    )
    if company_scope is not None:
        stmt = stmt.where(user_company.c.company_id == company_scope)
    return gac_db.execute(stmt).scalar_one()


def _wallet_total(gac_db: Session, company_scope: int | None, month_end):
    """Month-end wallet total = current balance minus net flow after month_end."""
    current = _current_wallet_total(gac_db, company_scope)
    future_net = gac_db.execute(
        select(func.coalesce(func.sum(journal.c.amount), 0)).where(
            journal.c.sub_account_type == WALLET_TYPE,
            journal.c.create_time >= month_end,
            journal.c.user_id.in_(_company_user_ids(company_scope)),
        )
    ).scalar_one()
    return current - future_net


def _monthly_journal_totals(
    gac_db: Session,
    company_scope: int | None,
    month_begin,
    month_end,
) -> tuple:
    """Conditional sums over type-7 journals for in-company users in a month."""
    company_users = _company_user_ids(company_scope)
    stmt = select(
        func.coalesce(
            func.sum(
                case(
                    (journal.c.journal_desc == "支付车费", journal.c.amount),
                    else_=0,
                )
            ),
            0,
        ),
        func.coalesce(
            func.sum(
                case(
                    (journal.c.journal_desc == "车费退款", journal.c.amount),
                    else_=0,
                )
            ),
            0,
        ),
        func.coalesce(
            func.sum(
                case(
                    (journal.c.journal_desc.in_(RECHARGE_DESCS), journal.c.amount),
                    else_=0,
                )
            ),
            0,
        ),
    ).where(
        journal.c.sub_account_type == WALLET_TYPE,
        journal.c.create_time >= month_begin,
        journal.c.create_time < month_end,
        journal.c.user_id.in_(company_users),
    )
    return gac_db.execute(stmt).one()


def _taxi_employee_count(
    gac_db: Session, company_scope: int | None, month_begin, month_end
) -> int:
    """Distinct employees with a type-7 'pay fare' record in the selected month."""
    company_users = _company_user_ids(company_scope)
    return gac_db.execute(
        select(func.count(func.distinct(journal.c.user_id))).where(
            journal.c.sub_account_type == WALLET_TYPE,
            journal.c.journal_desc == "支付车费",
            journal.c.create_time >= month_begin,
            journal.c.create_time < month_end,
            journal.c.user_id.in_(company_users),
        )
    ).scalar_one()


def compute_metrics(
    gac_db: Session,
    company_scope: int | None,
    month_begin,
    month_end,
) -> dict:
    """Return the five employee metric cards for the selected month."""
    employee_count = _headcount(gac_db, company_scope, month_end)
    wallet_total = _wallet_total(gac_db, company_scope, month_end)
    pay_sum, refund_sum, recharge_sum = _monthly_journal_totals(
        gac_db, company_scope, month_begin, month_end
    )
    taxi_count = _taxi_employee_count(
        gac_db, company_scope, month_begin, month_end
    )

    return {
        "employee_count": employee_count,
        "wallet_total": wallet_total,
        "taxi_employee_count": taxi_count,
        # Net spend is a positive number: negate negative fares, subtract refunds.
        "ride_amount": -pay_sum - refund_sum,
        "recharge_amount": recharge_sum,
    }

"""Company list for the admin filter.

Only companies that actually have rows in user_company are returned, so the
dropdown never offers an empty company. This is read-only and admin-only: the
route layer is responsible for rejecting non-admin callers.
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from employee.models.gac_tables import company_info, user_company


def list_companies(gac_db: Session) -> list[dict]:
    """Return distinct companies (id + name) that have at least one employee."""
    stmt = (
        select(
            company_info.c.company_id.label("company_id"),
            company_info.c.company_name.label("company_name"),
        )
        .select_from(
            user_company.join(
                company_info,
                company_info.c.company_id == user_company.c.company_id,
            )
        )
        .group_by(company_info.c.company_id, company_info.c.company_name)
        .order_by(company_info.c.company_id)
    )
    rows = gac_db.execute(stmt).all()
    return [
        {"company_id": int(row.company_id), "company_name": row.company_name}
        for row in rows
    ]

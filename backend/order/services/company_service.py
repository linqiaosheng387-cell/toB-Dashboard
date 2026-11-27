"""Company list for the admin order filter.

Only companies that actually have synced orders in ``tob_order_records`` are
returned, so the dropdown never offers an empty company. Company names live on
the gac instance (``gac_user.company_info``), a different host from the local
table, so the distinct company ids are read first and the names are looked up
separately; a missing name falls back to the id. This is read-only and
admin-only: the route layer rejects non-admin callers.
"""
from sqlalchemy import bindparam, select, text
from sqlalchemy.orm import Session

from order.models.order import OrderRecord

_NAME_SQL = text(
    """
    SELECT company_id, company_name
    FROM gac_user.company_info
    WHERE company_id IN :ids
    """
).bindparams(bindparam("ids", expanding=True))


def list_order_companies(local_db: Session, source_db: Session) -> list[dict]:
    """Return distinct companies (id + name) that have at least one order."""
    company_ids = sorted(
        int(value)
        for value in local_db.execute(
            select(OrderRecord.company_id).distinct()
        ).scalars().all()
    )
    if not company_ids:
        return []

    name_rows = source_db.execute(_NAME_SQL, {"ids": company_ids}).all()
    name_map = {int(row.company_id): row.company_name for row in name_rows}
    return [
        {
            "company_id": company_id,
            "company_name": name_map.get(company_id, str(company_id)),
        }
        for company_id in company_ids
    ]

"""Resolve the enforced company scope for the authenticated account."""
from sqlalchemy import column, select, table
from sqlalchemy.orm import Session

from management.app.services.errors import ServiceError

_accounts = table(
    "tob_accounts",
    column("account"),
    column("company_id"),
    column("status"),
)


def resolve_company_scope(db: Session, account: str) -> int | None:
    """Return the company_id enforced for this account; None means super admin.

    Queries the shared management accounts table. A missing account is rejected
    with 401, a non-active account with 403. company_id=0 is the super admin and
    sees every company.
    """
    row = db.execute(
        select(_accounts.c.company_id, _accounts.c.status).where(
            _accounts.c.account == account
        )
    ).first()
    if row is None:
        raise ServiceError("账号不存在或已被删除", 401)
    if row[1] != "active":
        raise ServiceError("账号已被停用，请联系管理员", 403)
    company_id = int(row[0])
    return None if company_id == 0 else company_id


def resolve_effective_scope(
    company_scope: int | None, requested_company_id: int | None
) -> int | None:
    """Apply the admin company filter without weakening tenant isolation.

    A tenant always keeps its enforced ``company_scope`` and any requested id
    is ignored. The super admin (scope ``None``) may narrow to one company, or
    pass ``None`` to see every company.
    """
    if company_scope is not None:
        return company_scope
    return requested_company_id

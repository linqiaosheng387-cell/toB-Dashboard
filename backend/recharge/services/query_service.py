"""Read-side queries over the local synced table, with company isolation."""
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from management.app.services.errors import ServiceError
from recharge.models.recharge import RechargeRecord


def resolve_company_scope(db: Session, account: str) -> str | None:
    """Return the company_id enforced for this account; None means super admin.

    Looks up the account in the shared management database. A missing or blocked
    account is rejected. company_id = 0 is the super admin and sees every company.
    """
    row = db.execute(
        select(
            _column("company_id"),
            _column("status"),
        ).select_from(_accounts_table()).where(_column("account") == account)
    ).first()
    if row is None:
        raise ServiceError("账号不存在或已被删除", 401)
    if row[1] != "active":
        raise ServiceError("账号已被停用，请联系管理员", 403)
    company_id = str(row[0])
    return None if company_id == "0" else company_id


def resolve_effective_scope(
    company_scope: str | None, requested_company_id: int | None
) -> str | None:
    """Apply the admin company filter without weakening tenant isolation.

    A tenant always keeps its enforced ``company_scope`` and any requested id
    is ignored. The super admin (scope ``None``) may narrow to one company, or
    pass ``None`` to see every company.
    """
    if company_scope is not None:
        return company_scope
    return str(requested_company_id) if requested_company_id is not None else None


def resolve_time_window(
    preset: str,
    mode: str,
    start_date: datetime | None,
    end_date: datetime | None,
) -> tuple[datetime | None, datetime | None]:
    """Translate a quick preset or detailed dates into an inclusive [start, end)."""
    if mode == "detailed":
        if start_date is None:
            return None, None
        start = start_date.replace(hour=0, minute=0, second=0, microsecond=0)
        end = (
            end_date.replace(hour=0, minute=0, second=0, microsecond=0)
            if end_date is not None
            else start
        ) + timedelta(days=1)
        return start, end

    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow = today + timedelta(days=1)
    if preset == "today":
        return today, tomorrow
    if preset == "yesterday":
        return today - timedelta(days=1), today
    if preset == "last_3_days":
        return today - timedelta(days=2), tomorrow
    if preset == "last_week":
        return today - timedelta(days=6), tomorrow
    if preset == "last_month":
        return today - timedelta(days=30), tomorrow
    return None, None  # "all"


def _apply_filters(
    stmt: Select,
    effective_scope: str | None,
    start: datetime | None,
    end: datetime | None,
    status: str,
    keyword: str,
) -> Select:
    if effective_scope is not None:
        stmt = stmt.where(RechargeRecord.company_id == effective_scope)
    if start is not None:
        stmt = stmt.where(RechargeRecord.create_time >= start)
    if end is not None:
        stmt = stmt.where(RechargeRecord.create_time < end)
    if status and status != "all":
        stmt = stmt.where(RechargeRecord.rpa_status == status)
    if keyword:
        like = f"%{keyword.strip()}%"
        stmt = stmt.where(
            (RechargeRecord.employee_id.like(like))
            | (RechargeRecord.phone.like(like))
        )
    return stmt


def list_records(
    db: Session,
    account: str,
    *,
    preset: str,
    mode: str,
    start_date: datetime | None,
    end_date: datetime | None,
    status: str,
    keyword: str,
    company_id: int | None,
    page: int,
    page_size: int,
) -> dict:
    company_scope = resolve_company_scope(db, account)
    effective_scope = resolve_effective_scope(company_scope, company_id)
    start, end = resolve_time_window(preset, mode, start_date, end_date)

    base = _apply_filters(
        select(RechargeRecord),
        effective_scope,
        start,
        end,
        status,
        keyword,
    )
    total = db.execute(
        select(func.count()).select_from(base.subquery())
    ).scalar_one()

    rows = db.execute(
        base.order_by(RechargeRecord.create_time.desc(), RechargeRecord.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).scalars().all()

    return {
        "items": rows,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def compute_metrics(
    db: Session,
    account: str,
    *,
    preset: str,
    mode: str,
    start_date: datetime | None,
    end_date: datetime | None,
    status: str,
    keyword: str,
    company_id: int | None = None,
) -> dict:
    company_scope = resolve_company_scope(db, account)
    effective_scope = resolve_effective_scope(company_scope, company_id)
    start, end = resolve_time_window(preset, mode, start_date, end_date)
    base = _apply_filters(
        select(RechargeRecord),
        effective_scope,
        start,
        end,
        status,
        keyword,
    )
    sub = base.subquery()
    row = db.execute(
        select(
            func.coalesce(func.sum(sub.c.actual_amount), Decimal("0")),
            func.count(),
            func.count(func.distinct(sub.c.employee_id)),
        )
    ).one()
    return {
        "total_amount": row[0],
        "queue_count": row[1],
        "employee_count": row[2],
    }


def list_status_options(db: Session, account: str) -> list[dict]:
    """Return the rpa_status values that actually exist for this account."""
    company_scope = resolve_company_scope(db, account)
    stmt = select(RechargeRecord.rpa_status).distinct()
    if company_scope is not None:
        stmt = stmt.where(RechargeRecord.company_id == company_scope)
    values = db.execute(
        stmt.order_by(RechargeRecord.rpa_status)
    ).scalars().all()
    return [{"value": value, "label": value} for value in values]


def get_last_sync_time(db: Session, account: str) -> datetime | None:
    """Return the most recent sync time visible to this account."""
    company_scope = resolve_company_scope(db, account)
    stmt = select(func.max(RechargeRecord.synced_at))
    if company_scope is not None:
        stmt = stmt.where(RechargeRecord.company_id == company_scope)
    return db.execute(stmt).scalar_one_or_none()


# --- helpers to reference the shared accounts table without a dedicated model ---
def _column(name: str):
    from sqlalchemy import column

    return column(name)


def _accounts_table():
    from sqlalchemy import table

    return table("tob_accounts")

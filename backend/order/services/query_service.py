"""Read-side queries over the local synced table, with company isolation.

The table grain is one ride-fare payment (journal_desc = '支付车费'); refunds
and top-ups are never stored. Time filtering and the amount metric use the
payment time (pay_time) and the signed negative journal amount, so monthly
totals equal the fare deductions within that payment-time window.
"""
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import Select, and_, column, func, or_, select, table
from sqlalchemy.orm import Session

from management.app.services.errors import ServiceError
from order.models.order import OrderRecord
from order.services import status_service

_accounts = table(
    "tob_accounts",
    column("account"),
    column("company_id"),
    column("status"),
)


def resolve_company_scope(db: Session, account: str) -> str | None:
    """Return the company_id enforced for this account; None means super admin.

    A missing account is rejected with 401, a blocked account with 403.
    company_id = 0 is the super admin and sees every company.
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
    approval: str,
    compliance: str,
    process: str,
    keyword: str,
) -> Select:
    """Apply every shared filter; list and metrics use the same base statement."""
    if effective_scope is not None:
        stmt = stmt.where(OrderRecord.company_id == effective_scope)
    # Time filtering uses the payment time.
    if start is not None:
        stmt = stmt.where(OrderRecord.pay_time >= start)
    if end is not None:
        stmt = stmt.where(OrderRecord.pay_time < end)

    approval_value = status_service.approval_filter_value(approval)
    if approval_value is not None:
        # Approval filters only match orders that reached the audit table.
        stmt = stmt.where(
            OrderRecord.audit_matched == 1,
            OrderRecord.is_approved == approval_value,
        )

    compliance_value = status_service.compliance_filter_value(compliance)
    if compliance_value is not None:
        # Compliance filters only match orders that reached the audit table.
        stmt = stmt.where(
            OrderRecord.audit_matched == 1,
            OrderRecord.is_violation == compliance_value,
        )

    process_group = status_service.process_filter_group(process)
    if process_group is not None:
        stmt = _apply_process_group(stmt, process_group)

    if keyword:
        like = f"%{keyword.strip()}%"
        stmt = stmt.where(
            OrderRecord.order_id.like(like)
            | OrderRecord.user_id.like(like)
            | OrderRecord.phone.like(like)
        )
    return stmt


def _apply_process_group(stmt: Select, group: str) -> Select:
    """Expand a process filter group into the matching raw conditions.

    The dash group covers both unmatched orders and audited, non-violation
    orders; the other two groups only match audited violation orders.
    """
    if group == status_service.PROCESS_NOT_APPLICABLE:
        return stmt.where(
            or_(
                OrderRecord.audit_matched == 0,
                and_(
                    OrderRecord.audit_matched == 1,
                    OrderRecord.is_violation == 0,
                ),
            )
        )
    if group == status_service.PROCESS_PROCESSING:
        return stmt.where(
            OrderRecord.audit_matched == 1,
            OrderRecord.is_violation == 1,
            OrderRecord.violation_solved == 0,
        )
    # PROCESS_COMPLETED
    return stmt.where(
        OrderRecord.audit_matched == 1,
        OrderRecord.is_violation == 1,
        OrderRecord.violation_solved == 1,
    )


def list_records(
    db: Session,
    account: str,
    *,
    preset: str,
    mode: str,
    start_date: datetime | None,
    end_date: datetime | None,
    approval: str,
    compliance: str,
    process: str,
    keyword: str,
    company_id: int | None,
    page: int,
    page_size: int,
) -> dict:
    """Return one paginated, fully filtered page as response-ready dicts."""
    company_scope = resolve_company_scope(db, account)
    effective_scope = resolve_effective_scope(company_scope, company_id)
    start, end = resolve_time_window(preset, mode, start_date, end_date)

    base = _apply_filters(
        select(OrderRecord),
        effective_scope,
        start,
        end,
        approval,
        compliance,
        process,
        keyword,
    )
    # Total is the number of fare-payment rows displayed.
    total = db.execute(
        select(func.count()).select_from(base.subquery())
    ).scalar_one()

    rows = db.execute(
        base.order_by(OrderRecord.pay_time.desc(), OrderRecord.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).scalars().all()

    return {
        "items": [_to_row_dict(row) for row in rows],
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
    approval: str,
    compliance: str,
    process: str,
    keyword: str,
    company_id: int | None,
) -> dict:
    """Return distinct order count and total fare deductions over the scope."""
    company_scope = resolve_company_scope(db, account)
    effective_scope = resolve_effective_scope(company_scope, company_id)
    start, end = resolve_time_window(preset, mode, start_date, end_date)
    base = _apply_filters(
        select(OrderRecord),
        effective_scope,
        start,
        end,
        approval,
        compliance,
        process,
        keyword,
    )
    sub = base.subquery()
    row = db.execute(
        select(
            func.count(func.distinct(sub.c.order_id)),
            # Fare payments are negative; negate the sum -> total fare amount.
            func.coalesce(-func.sum(sub.c.amount), Decimal("0")),
        )
    ).one()
    return {"order_count": row[0], "total_amount": row[1]}


def list_status_options(db: Session, account: str) -> dict:
    """Return distinct status codes actually present in this account's scope.

    One distinct pass over the raw flag combinations keeps the read side and
    the derived codes perfectly aligned.
    """
    company_scope = resolve_company_scope(db, account)

    stmt = select(
        OrderRecord.audit_matched,
        OrderRecord.is_approved,
        OrderRecord.is_violation,
        OrderRecord.violation_solved,
    ).distinct()
    if company_scope is not None:
        stmt = stmt.where(OrderRecord.company_id == company_scope)
    combinations = db.execute(stmt).all()

    approval_codes: set[str] = set()
    compliance_codes: set[str] = set()
    process_codes: set[str] = set()
    for audit_matched, is_approved, is_violation, solved in combinations:
        if audit_matched == 1:
            approval_codes.add(
                status_service.approval_code(1, is_approved)
            )
            compliance_codes.add(
                status_service.compliance_code(1, is_violation)
            )
            process_codes.add(
                status_service.process_code(1, is_violation, solved)
            )
        else:
            # Unmatched entries only contribute the dash, on the process group.
            process_codes.add(status_service.DASH_CODE)

    return {
        "approval": sorted(approval_codes),
        "compliance": sorted(compliance_codes),
        "process": sorted(process_codes),
    }


def get_last_sync_time(db: Session, account: str) -> datetime | None:
    """Return the most recent sync time visible to this account."""
    company_scope = resolve_company_scope(db, account)
    stmt = select(func.max(OrderRecord.synced_at))
    if company_scope is not None:
        stmt = stmt.where(OrderRecord.company_id == company_scope)
    return db.execute(stmt).scalar_one_or_none()


def _display_amount(row: OrderRecord) -> Decimal:
    """Positive magnitude for display; fare payments are stored negative."""
    return -row.amount


def _to_row_dict(row: OrderRecord) -> dict:
    """Convert an ORM fare payment to a response dict with derived status."""
    return {
        # order_id is a 19-digit bigint; emit as a string to keep every digit.
        "order_id": str(row.order_id),
        "journal_id": str(row.journal_id),
        "user_id": row.user_id,
        "driver_id": row.driver_id,
        "phone": row.phone,
        "start_city": row.start_city,
        "end_city": row.end_city,
        "start_address": row.start_address,
        "end_address": row.end_address,
        "car_type_name": row.car_type_name,
        "car_number": row.car_number,
        "car_model": row.car_model,
        "amount": _display_amount(row),
        "distance": row.distance,
        "order_create_time": row.order_create_time,
        "pay_time": row.pay_time,
        "approval_status": status_service.approval_code(
            row.audit_matched, row.is_approved
        ),
        "compliance_status": status_service.compliance_code(
            row.audit_matched, row.is_violation
        ),
        "process_status": status_service.process_code(
            row.audit_matched, row.is_violation, row.violation_solved
        ),
    }

"""Daily data-dashboard snapshot build.

The monthly cards and the three visualizations are refreshed once a day.
This routine:

1. ensures the four snapshot tables exist;
2. reads company balances and names straight from the read-only gac instance
   (gac_pay.company_balance and gac_user.company_info), with no external login;
3. for every scope (all companies + each company), runs a few whole-history
   aggregations on the local synced order/recharge tables and groups the per-day
   rows into months in Python;
4. idempotently upserts the snapshot keyed by snapshot_date.

The stored balance is a daily record only. The read-side top card does not rely
on it: it queries gac_pay.company_balance live on every request, so the displayed
allocation balance is always current. Re-running on the same day only refreshes
rows; the read side serves the latest snapshot for the remaining values.
"""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert as mysql_insert

from employee.core.gac_database import GacSessionLocal
from employee.models.gac_tables import company_balance, company_info
from employee.services import time_windows
from management.app.core.config import get_dashboard_settings
from management.app.core.database import Base, SessionLocal, engine

from data_dashboard.models import snapshot as models
from data_dashboard.services import aggregation_service as aggregation

# company_id stored for the all-companies aggregate.
ALL_COMPANY_ID = 0
ALL_COMPANY_NAME = "全部企业"
BATCH_SIZE = 1000

# Columns refreshed on the idempotent upsert of each table.
_COMPANY_UPDATE = ("company_name", "available_balance", "employee_count", "synced_at")
_MONTHLY_UPDATE = ("recharge_total_amount", "ride_amount", "order_count", "synced_at")
_TREND_UPDATE = ("month", "amount", "order_count", "synced_at")
_COMPOSITION_UPDATE = ("approved", "pending", "violations", "synced_at")


def ensure_tables() -> None:
    """Create the snapshot tables if missing (no effect on existing tables)."""
    Base.metadata.create_all(
        engine,
        tables=[
            models.CompanySnapshot.__table__,
            models.MonthlyMetricSnapshot.__table__,
            models.DailyTrendSnapshot.__table__,
            models.OrderCompositionSnapshot.__table__,
        ],
        checkfirst=True,
    )


def enumerate_months(start_month: str, end_month: str) -> list[str]:
    """Return every YYYY-MM from start through end, inclusive."""
    start_year, start_m = map(int, start_month.split("-"))
    end_year, end_m = map(int, end_month.split("-"))
    months: list[str] = []
    year, month = start_year, start_m
    while (year, month) <= (end_year, end_m):
        months.append(f"{year:04d}-{month:02d}")
        month += 1
        if month > 12:
            month = 1
            year += 1
    return months


def _upsert(db, table, rows: list[dict], update_columns) -> None:
    """Idempotently upsert rows in batches and commit."""
    if not rows:
        return
    for offset in range(0, len(rows), BATCH_SIZE):
        chunk = rows[offset:offset + BATCH_SIZE]
        stmt = mysql_insert(table).values(chunk)
        stmt = stmt.on_duplicate_key_update(
            **{col: stmt.inserted[col] for col in update_columns}
        )
        db.execute(stmt)
    db.commit()


def _summarize_orders(order_rows) -> tuple[dict, list[dict]]:
    """Accumulate per-day orders into monthly totals; return (monthly, trend)."""
    monthly: dict[str, list] = {}
    trend: list[dict] = []
    for stat_date, amount, count in order_rows:
        month = str(stat_date)[:7]
        bucket = monthly.setdefault(month, [Decimal("0"), 0])
        bucket[0] += amount
        bucket[1] += count
        trend.append({"stat_date": stat_date, "amount": amount, "order_count": count})
    return monthly, trend


def _summarize_recharge(recharge_rows) -> dict[str, Decimal]:
    """Accumulate per-day recharge amounts into monthly totals."""
    monthly: dict[str, Decimal] = {}
    for stat_date, amount in recharge_rows:
        month = str(stat_date)[:7]
        monthly[month] = monthly.get(month, Decimal("0")) + amount
    return monthly


def _summarize_composition(composition_rows) -> dict[str, list[int]]:
    """Apply the mutually exclusive classification and accumulate per month."""
    monthly: dict[str, list[int]] = {}
    for stat_date, audit, approved_flag, violation, solved, count in composition_rows:
        if audit != 1:  # unaudited orders do not enter the donut
            continue
        bucket = monthly.setdefault(str(stat_date)[:7], [0, 0, 0])
        if violation == 1 and solved == 0:  # open violation first
            bucket[0] += count
        elif approved_flag == 1:
            bucket[1] += count
        else:
            bucket[2] += count
    return monthly


def sync_dashboard_snapshot() -> dict[str, int]:
    """Build and persist one full daily snapshot. Returns row counts."""
    settings = get_dashboard_settings()
    now = datetime.now()
    snapshot_date = now.date()
    ensure_tables()

    # Balances and names come straight from the read-only gac instance instead
    # of an external Lagride login; both are read over one pooled connection.
    lookup_db = GacSessionLocal()
    try:
        balance_by_id = {
            int(cid): amount
            for cid, amount in lookup_db.execute(
                select(
                    company_balance.c.company_id,
                    company_balance.c.amount_to_allocate,
                )
            ).all()
        }
        name_by_id = {
            int(cid): name
            for cid, name in lookup_db.execute(
                select(company_info.c.company_id, company_info.c.company_name)
            ).all()
        }
    finally:
        lookup_db.close()

    scopes: list[int | None] = [None] + sorted(balance_by_id)
    months = enumerate_months(
        settings.dashboard_history_start_month, now.strftime("%Y-%m")
    )
    history_begin = time_windows.month_window(
        settings.dashboard_history_start_month
    )[0]

    company_rows: list[dict] = []
    monthly_rows: list[dict] = []
    trend_rows: list[dict] = []
    composition_rows: list[dict] = []

    local_db = SessionLocal()
    gac_db = GacSessionLocal()
    try:
        for scope in scopes:
            company_id = ALL_COMPANY_ID if scope is None else scope
            company_name = (
                ALL_COMPANY_NAME
                if scope is None
                else name_by_id.get(company_id, str(company_id))
            )
            available_balance = (
                sum(balance_by_id.values(), Decimal("0"))
                if scope is None
                else balance_by_id[company_id]
            )
            employee_count = aggregation.headcount(gac_db, scope, now)
            company_rows.append(
                {
                    "snapshot_date": snapshot_date,
                    "company_id": company_id,
                    "company_name": company_name,
                    "available_balance": available_balance,
                    "employee_count": employee_count,
                    "synced_at": now,
                }
            )

            order_monthly, per_day = _summarize_orders(
                aggregation.daily_orders_full(local_db, scope, history_begin, now)
            )
            recharge_monthly = _summarize_recharge(
                aggregation.daily_recharge_full(
                    local_db, scope, history_begin, now
                )
            )
            composition_monthly = _summarize_composition(
                aggregation.composition_full(
                    local_db, scope, history_begin, now
                )
            )

            for point in per_day:
                trend_rows.append(
                    {
                        "snapshot_date": snapshot_date,
                        "company_id": company_id,
                        "month": str(point["stat_date"])[:7],
                        "stat_date": point["stat_date"],
                        "amount": point["amount"],
                        "order_count": point["order_count"],
                        "synced_at": now,
                    }
                )

            # Use the full month skeleton so empty months still return zeros.
            for month in months:
                order_amount, order_count = order_monthly.get(
                    month, [Decimal("0"), 0]
                )
                monthly_rows.append(
                    {
                        "snapshot_date": snapshot_date,
                        "company_id": company_id,
                        "month": month,
                        "recharge_total_amount": recharge_monthly.get(
                            month, Decimal("0")
                        ),
                        "ride_amount": order_amount,
                        "order_count": order_count,
                        "synced_at": now,
                    }
                )
                violations, approved, pending = composition_monthly.get(
                    month, [0, 0, 0]
                )
                composition_rows.append(
                    {
                        "snapshot_date": snapshot_date,
                        "company_id": company_id,
                        "month": month,
                        "violations": violations,
                        "approved": approved,
                        "pending": pending,
                        "synced_at": now,
                    }
                )

        _upsert(
            local_db, models.CompanySnapshot.__table__, company_rows, _COMPANY_UPDATE
        )
        _upsert(
            local_db,
            models.MonthlyMetricSnapshot.__table__,
            monthly_rows,
            _MONTHLY_UPDATE,
        )
        _upsert(
            local_db, models.DailyTrendSnapshot.__table__, trend_rows, _TREND_UPDATE
        )
        _upsert(
            local_db,
            models.OrderCompositionSnapshot.__table__,
            composition_rows,
            _COMPOSITION_UPDATE,
        )
    except Exception:
        local_db.rollback()
        raise
    finally:
        local_db.close()
        gac_db.close()

    return {
        "companies": len(company_rows),
        "monthly": len(monthly_rows),
        "trend": len(trend_rows),
        "composition": len(composition_rows),
    }

"""Hourly sync: scan the order and audit sources and upsert the local table.

The two sources live on different MySQL hosts, so they cannot be joined in SQL:

- gac_order.order_info is on the gac instance (159.138.167.72). Only completed
  enterprise orders are taken: status = 9, user_company_id > 0, create_time in
  or after May 2026. It is read with a streaming result and processed in
  batches to bound memory.
- corporate_daily_audit_0610 is in the management database itself
  (emobility_data_structure on 203.123.87.64). It is small, so it is loaded
  once into a dict keyed by order_id.

Orders without an audit row keep the safe zero flags and are marked
audit_matched = 0; matched rows are marked audit_matched = 1. The merged rows
are idempotently upserted into tob_order_records; repeated runs only refresh
rows.
"""
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.dialects.mysql import insert as mysql_insert

from management.app.core.config import get_order_settings
from management.app.core.database import SessionLocal
from order.core.order_database import OrderSessionLocal

# Number of order rows merged and upserted per statement.
BATCH_SIZE = 1000

# Audit flags default to zero when an order has no audit row.
_DEFAULT_FLAGS = (0, 0, 0)
_SELECT_ORDER_SQL = text(
    """
    SELECT order_id,
           user_id,
           user_phone,
           user_company_id,
           user_company_dept_id,
           driver_id,
           start_city,
           end_city,
           charge_total_amount,
           charge_distance,
           create_time
    FROM gac_order.order_info
    WHERE status = 9
      AND user_company_id > 0
      AND create_time >= :cutoff
    ORDER BY order_id
    """
)

_SELECT_AUDIT_SQL = text(
    """
    SELECT order_id, is_approved, is_violation, violation_solved
    FROM corporate_daily_audit_0610
    """
)

# Columns refreshed on every idempotent upsert.
_UPDATE_COLUMNS = (
    "company_id",
    "dept_id",
    "user_id",
    "driver_id",
    "phone",
    "start_city",
    "end_city",
    "total_amount",
    "distance",
    "audit_matched",
    "is_approved",
    "is_violation",
    "violation_solved",
    "create_time",
    "synced_at",
)


def sync_order_records() -> dict[str, int]:
    """Scan both sources and idempotently upsert the local order table.

    Returns ``{"fetched": n, "upserted": n}``. Safe to run on startup and on
    every hourly tick.
    """
    settings = get_order_settings()
    now = datetime.now()

    source_db = OrderSessionLocal()
    local_db = SessionLocal()
    try:
        audit_flags = _load_audit_flags(local_db)

        result = source_db.execute(
            _SELECT_ORDER_SQL, {"cutoff": settings.order_cutoff}
        ).mappings().yield_per(BATCH_SIZE)

        fetched = 0
        batch = []
        for row in result:
            batch.append(_build_payload(row, audit_flags, now))
            fetched += 1
            if len(batch) >= BATCH_SIZE:
                _flush_batch(local_db, batch)
                batch = []
        if batch:
            _flush_batch(local_db, batch)

        return {"fetched": fetched, "upserted": fetched}
    except Exception:
        local_db.rollback()
        raise
    finally:
        source_db.close()
        local_db.close()


def _load_audit_flags(local_db) -> dict[str, tuple[int, int, int]]:
    """Load the audit table as {order_id: (is_approved, is_violation, solved)}."""
    rows = local_db.execute(_SELECT_AUDIT_SQL).all()
    return {
        str(order_id): (
            _flag(is_approved),
            _flag(is_violation),
            _flag(violation_solved),
        )
        for order_id, is_approved, is_violation, violation_solved in rows
    }


def _build_payload(row, audit_flags: dict, now: datetime) -> dict:
    """Merge one order row with its audit flags into an upsert payload."""
    order_key = str(row["order_id"])
    audit_matched = 1 if order_key in audit_flags else 0
    is_approved, is_violation, violation_solved = audit_flags.get(
        order_key, _DEFAULT_FLAGS
    )
    return {
        "order_id": row["order_id"],
        "company_id": str(row["user_company_id"]),
        "dept_id": row["user_company_dept_id"],
        "user_id": row["user_id"],
        "driver_id": row["driver_id"],
        "phone": row["user_phone"] or "",
        "start_city": row["start_city"] or "",
        "end_city": row["end_city"] or "",
        "total_amount": row["charge_total_amount"],
        "distance": row["charge_distance"],
        "audit_matched": audit_matched,
        "is_approved": is_approved,
        "is_violation": is_violation,
        "violation_solved": violation_solved,
        "create_time": row["create_time"],
        "synced_at": now,
    }


def _flush_batch(local_db, payload: list[dict]) -> None:
    """Upsert one batch and commit, keeping locks short."""
    stmt = mysql_insert(_table_for_upsert()).values(payload)
    update_cols = {
        col: stmt.inserted[col] for col in _UPDATE_COLUMNS
    }
    local_db.execute(stmt.on_duplicate_key_update(**update_cols))
    local_db.commit()


def _flag(value) -> int:
    """Coerce a nullable tinyint into a safe 0/1 integer."""
    return 1 if value == 1 else 0


def _table_for_upsert():
    """Import the table lazily to avoid circular imports."""
    from order.models.order import OrderRecord

    return OrderRecord.__table__

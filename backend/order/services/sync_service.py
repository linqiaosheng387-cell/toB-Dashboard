"""Hourly sync at fare-payment grain with frozen wallet company attribution.

The journal and order sources live on the same GAC MySQL instance, but to keep
the query predictable (no slow CAST join and no full-table pull) the data is
merged in the application, driven by the fare-payment journal:

- gac_pay.pay_sub_account_journal fare payments (sub_account_type = 7,
  journal_desc = '支付车费') drive the grain. Each payment carries the paying
  enterprise wallet (sub_account_id), a unique id, a signed negative amount and
  the order_id. Refunds, top-ups and other wallet movements are never selected.
- The distinct order_ids from those payments are looked back in
  gac_order.order_info in small indexed batches (no status filter: waiting-fee
  and every other fare payment is included; company=0 rows are kept too). Only
  orders actually referenced by an enterprise fare payment are fetched, so the
  large individual/non-enterprise order table is never scanned wholesale.
- corporate_daily_audit_0610 (management database, different host) is loaded
  once into a dict keyed by order_id for the three audit flags.

Company isolation never trusts order_info.user_company_id. The wallet registry
(order.services.wallet_service) freezes each sub_account_id to its owning
company once and never changes it, so an employee who transfers keeps old
payments on the original company while new payments follow the new wallet.

Every fare payment that matches an order becomes one local row, keyed by
journal_id and idempotently upserted; payments without a matching order are
skipped.
"""
from datetime import datetime

from sqlalchemy import column, select, table, text
from sqlalchemy.dialects.mysql import insert as mysql_insert

from management.app.core.config import get_order_settings
from management.app.core.database import SessionLocal
from order.core.order_database import OrderSessionLocal
from order.services import wallet_service

# Number of rows upserted per statement.
BATCH_SIZE = 1000
# Number of order_ids per indexed order_info lookup.
ORDER_LOOKUP_BATCH = 500

# Audit flags default to zero when an order has no audit row.
_DEFAULT_FLAGS = (0, 0, 0)

# gac_order.order_info columns fetched via indexed order_id batches.
_order_info_tbl = table(
    "order_info",
    column("order_id"),
    column("user_id"),
    column("user_phone"),
    column("user_company_id"),
    column("user_company_dept_id"),
    column("driver_id"),
    column("start_city"),
    column("end_city"),
    column("start_address"),
    column("end_address"),
    column("car_type_name"),
    column("car_number"),
    column("car_model"),
    column("charge_distance"),
    column("create_time"),
    schema="gac_order",
)

_SELECT_JOURNAL_SQL = text(
    """
    SELECT id,
           sub_account_id,
           order_id,
           amount,
           create_time
    FROM gac_pay.pay_sub_account_journal
    WHERE sub_account_type = 7
      AND journal_desc = '支付车费'
      AND create_time >= :cutoff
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
    "order_id",
    "company_id",
    "dept_id",
    "user_id",
    "driver_id",
    "phone",
    "start_city",
    "end_city",
    "start_address",
    "end_address",
    "car_type_name",
    "car_number",
    "car_model",
    "amount",
    "distance",
    "audit_matched",
    "is_approved",
    "is_violation",
    "violation_solved",
    "order_create_time",
    "pay_time",
    "synced_at",
)


def sync_order_records() -> dict[str, int]:
    """Merge fare payments/orders/audit and idempotently upsert payment rows.

    Returns small counters. Safe to run on startup and on every hourly tick.
    """
    settings = get_order_settings()
    now = datetime.now()

    source_db = OrderSessionLocal()
    local_db = SessionLocal()
    try:
        # 1) Drive the grain from enterprise fare payments.
        journal_rows = source_db.execute(
            _SELECT_JOURNAL_SQL, {"cutoff": settings.order_cutoff}
        ).mappings().all()

        # 2) Indexed batch lookup of only the referenced orders (all statuses).
        order_ids = _numeric_order_ids(journal_rows)
        orders = _load_orders(source_db, order_ids)
        audit_flags = _load_audit_flags(local_db)

        # 3) Match each fare payment to its order; skip payments without one.
        matched = []
        skipped_orphan = 0
        for jr in journal_rows:
            order = orders.get(str(jr["order_id"]))
            if order is None:
                skipped_orphan += 1
                continue
            matched.append((jr, order))

        # 4) Freeze wallet -> company and obtain the authoritative company map.
        wallet_company = wallet_service.resolve_wallet_companies(
            local_db, source_db, matched
        )

        # 5) Build and idempotently upsert rows.
        written = 0
        batch = []
        for jr, order in matched:
            batch.append(
                _build_payload(jr, order, audit_flags, wallet_company, now)
            )
            written += 1
            if len(batch) >= BATCH_SIZE:
                _flush_batch(local_db, batch)
                batch = []
        if batch:
            _flush_batch(local_db, batch)

        return {
            "fetched": written,
            "upserted": written,
            "skipped_orphan": skipped_orphan,
        }
    except Exception:
        local_db.rollback()
        raise
    finally:
        source_db.close()
        local_db.close()


def _numeric_order_ids(journal_rows) -> list[int]:
    """Distinct numeric order_ids referenced by the fare payments."""
    ids = set()
    for jr in journal_rows:
        value = str(jr["order_id"])
        if value.isdigit():
            ids.add(int(value))
    return list(ids)


def _load_orders(source_db, order_ids: list[int]) -> dict[str, dict]:
    """Indexed batch lookup into {str(order_id): row mapping}, all statuses."""
    result = {}
    ids = sorted(set(order_ids))
    for i in range(0, len(ids), ORDER_LOOKUP_BATCH):
        chunk = ids[i:i + ORDER_LOOKUP_BATCH]
        rows = source_db.execute(
            select(_order_info_tbl)
            .where(_order_info_tbl.c.order_id.in_(chunk))
        ).mappings().all()
        for row in rows:
            result[str(row["order_id"])] = row
    return result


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


def _build_payload(jr, order, audit_flags: dict, wallet_company: dict, now) -> dict:
    """Combine one fare payment with its order/audit; company comes from wallet."""
    order_key = str(order["order_id"])
    audit_matched = 1 if order_key in audit_flags else 0
    is_approved, is_violation, violation_solved = audit_flags.get(
        order_key, _DEFAULT_FLAGS
    )
    return {
        "journal_id": jr["id"],
        "order_id": order["order_id"],
        # Frozen owning company of the paying wallet, not order_info snapshot.
        "company_id": wallet_company[int(jr["sub_account_id"])],
        "dept_id": order["user_company_dept_id"],
        "user_id": order["user_id"],
        "driver_id": order["driver_id"],
        "phone": order["user_phone"] or "",
        "start_city": order["start_city"] or "",
        "end_city": order["end_city"] or "",
        "start_address": order["start_address"] or "",
        "end_address": order["end_address"] or "",
        "car_type_name": order["car_type_name"] or "",
        "car_number": order["car_number"] or "",
        "car_model": order["car_model"] or "",
        "amount": jr["amount"],
        "distance": order["charge_distance"],
        "audit_matched": audit_matched,
        "is_approved": is_approved,
        "is_violation": is_violation,
        "violation_solved": violation_solved,
        "order_create_time": order["create_time"],
        "pay_time": jr["create_time"],
        "synced_at": now,
    }


def _flush_batch(local_db, payload: list[dict]) -> None:
    """Upsert one batch and commit, keeping locks short."""
    stmt = mysql_insert(_table_for_upsert()).values(payload)
    update_cols = {col: stmt.inserted[col] for col in _UPDATE_COLUMNS}
    local_db.execute(stmt.on_duplicate_key_update(**update_cols))
    local_db.commit()


def _flag(value) -> int:
    """Coerce a nullable tinyint into a safe 0/1 integer."""
    return 1 if value == 1 else 0


def _table_for_upsert():
    """Import the table lazily to avoid circular imports."""
    from order.models.order import OrderRecord

    return OrderRecord.__table__

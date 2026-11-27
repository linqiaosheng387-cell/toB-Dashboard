"""Two-hour sync: pull enterprise wallet journals and upsert the local table.

Runs inside the single application's lifespan. It reads the gac_pay database
(joining gac_user on the same MySQL instance for phone and company) and writes
the processed rows into the management database using the shared session factory.

Source: gac_pay.pay_sub_account_journal, restricted to enterprise wallet
sub-accounts (sub_account_type = 7) whose journal description is a balance
recharge or the wallet-binding entry. Every synced row is treated as completed
for now; the status/result fields are filled with fixed values.
"""
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.dialects.mysql import insert as mysql_insert

from management.app.core.config import get_recharge_settings
from management.app.core.database import SessionLocal
from recharge.core.pay_database import PaySessionLocal

# Fixed status / result codes for every synced row (to be refined later).
FIXED_STATUS = "COMPLETED"
FIXED_RESULT = "COMPLETED"

# Cross-database query on the same MySQL instance (159.138.167.72).
# INNER JOINs naturally drop rows that have no company or no user/phone.
_SELECT_SQL = text(
    """
    SELECT j.id AS recharge_id,
           j.user_id,
           u.phone,
           uc.company_id,
           j.amount,
           j.sum_amount,
           j.create_time
    FROM gac_pay.pay_sub_account_journal j
    INNER JOIN gac_user.user_company uc ON uc.user_id = j.user_id
    INNER JOIN gac_user.user u ON u.user_id = j.user_id
    WHERE j.sub_account_type = 7
      AND j.journal_desc IN ('Recharge the balance', '绑定企业钱包')
      AND j.create_time >= :cutoff
    ORDER BY j.id
    """
)


def sync_recharge_records() -> dict[str, int]:
    """Pull eligible journal rows and idempotently upsert the local table.

    Returns a small summary ``{"fetched": n, "upserted": n}``. Safe to run on
    startup and on every two-hour tick; repeated runs only refresh existing rows.
    """
    settings = get_recharge_settings()
    now = datetime.now()

    pay_db = PaySessionLocal()
    local_db = SessionLocal()
    try:
        rows = pay_db.execute(
            _SELECT_SQL, {"cutoff": settings.recharge_cutoff}
        ).mappings().all()

        payload = []
        for row in rows:
            payload.append(
                {
                    "recharge_id": row["recharge_id"],
                    "employee_id": None
                    if row["user_id"] is None
                    else str(row["user_id"]),
                    "company_id": str(row["company_id"]),
                    "phone": row["phone"],
                    "actual_amount": row["amount"],
                    "balance_after": row["sum_amount"],
                    "rpa_status": FIXED_STATUS,
                    "result_label": FIXED_RESULT,
                    "create_time": row["create_time"],
                    "synced_at": now,
                }
            )

        if payload:
            stmt = mysql_insert(_table_for_upsert()).values(payload)
            update_cols = {
                col: stmt.inserted[col]
                for col in (
                    "employee_id",
                    "company_id",
                    "phone",
                    "actual_amount",
                    "balance_after",
                    "rpa_status",
                    "result_label",
                    "create_time",
                    "synced_at",
                )
            }
            local_db.execute(stmt.on_duplicate_key_update(**update_cols))
            local_db.commit()

        return {"fetched": len(payload), "upserted": len(payload)}
    except Exception:
        local_db.rollback()
        raise
    finally:
        pay_db.close()
        local_db.close()


def _table_for_upsert():
    """Import the table lazily to avoid circular imports."""
    from recharge.models.recharge import RechargeRecord

    return RechargeRecord.__table__

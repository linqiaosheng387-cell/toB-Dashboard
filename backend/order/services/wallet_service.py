"""Resolve and freeze the owning company of each enterprise wallet.

The company of a fare payment must reflect the wallet that actually paid, not
the employee's possibly-changed current membership. This service:

- keeps the frozen ``tob_wallet_registry`` mapping (insert-only);
- for an unseen wallet, derives the company from the dominant non-zero
  ``order_info.user_company_id`` among the orders paid by that wallet, and when
  every order is tagged 0, falls back to the user's current ``user_company``;
- never changes an already-frozen binding, so old payments stay on the old
  company after an employee transfers.
"""
from collections import defaultdict
from datetime import datetime

from sqlalchemy import column, func, select, table
from sqlalchemy.dialects.mysql import insert as mysql_insert

from order.models.wallet import WalletRegistry

# gac_user.user_company (the source session's default schema is gac_user).
_user_company = table(
    "user_company",
    column("user_id"),
    column("company_id"),
)


def _load_registry(local_db) -> dict[int, str]:
    """Return existing frozen bindings as {sub_account_id: company_id}."""
    rows = local_db.execute(
        select(WalletRegistry.sub_account_id, WalletRegistry.company_id)
    ).all()
    return {int(sub): str(company) for sub, company in rows}


def _current_company_for(source_db, user_ids: set) -> dict[int, int]:
    """Look up current company_id for the given users (fallback only)."""
    if not user_ids:
        return {}
    result = {}
    users = list(user_ids)
    for i in range(0, len(users), 500):
        chunk = users[i:i + 500]
        rows = source_db.execute(
            select(
                _user_company.c.user_id,
                _user_company.c.company_id,
            ).where(_user_company.c.user_id.in_(chunk))
        ).all()
        for user_id, company_id in rows:
            result[int(user_id)] = int(company_id)
    return result


def resolve_wallet_companies(
    local_db,
    source_db,
    matched: list,
) -> dict[int, str]:
    """Freeze any new wallet and return {sub_account_id: company_id}.

    ``matched`` is a list of ``(journal_row, order_row)`` mappings already
    restricted to fare payments whose order exists.
    """
    registry = _load_registry(local_db)

    # Per-wallet non-zero company counts and the owning user.
    company_counts: dict = defaultdict(lambda: defaultdict(int))
    wallet_user: dict[int, int] = {}
    all_wallets: set[int] = set()
    for journal_row, order_row in matched:
        sub = int(journal_row["sub_account_id"])
        all_wallets.add(sub)
        wallet_user[sub] = int(order_row["user_id"])
        order_company = order_row["user_company_id"]
        if order_company and int(order_company) > 0:
            company_counts[sub][int(order_company)] += 1

    # Split unseen wallets into dominant-company vs current-membership fallback.
    dominant_company: dict[int, int] = {}
    fallback_users: set[int] = set()
    for sub in all_wallets:
        if sub in registry:
            continue
        counts = company_counts.get(sub)
        if counts:
            # Highest count wins; ties break on the larger company id for stability.
            dominant_company[sub] = sorted(
                counts.items(), key=lambda kv: (kv[1], kv[0]), reverse=True
            )[0][0]
        else:
            fallback_users.add(wallet_user[sub])

    current = _current_company_for(source_db, fallback_users)

    new_rows = []
    now = datetime.now()
    for sub in all_wallets:
        if sub in registry:
            continue
        if sub in dominant_company:
            company = dominant_company[sub]
            derivation = "dominant"
        else:
            company = current.get(wallet_user[sub], 0)
            derivation = "current"
        new_rows.append({
            "sub_account_id": sub,
            "company_id": str(company),
            "source": derivation,
            "first_seen_at": now,
        })

    if new_rows:
        stmt = mysql_insert(WalletRegistry.__table__).values(new_rows)
        # Ignore a duplicate created by a concurrent run; keep the frozen row.
        local_db.execute(stmt.on_duplicate_key_update(
            sub_account_id=stmt.inserted.sub_account_id
        ))
        local_db.commit()
        registry.update(
            {int(r["sub_account_id"]): r["company_id"] for r in new_rows}
        )

    return registry


def count_wallets(local_db) -> int:
    """Return the number of registered wallets (for status/verification)."""
    return local_db.execute(
        select(func.count()).select_from(WalletRegistry.__table__)
    ).scalar_one()

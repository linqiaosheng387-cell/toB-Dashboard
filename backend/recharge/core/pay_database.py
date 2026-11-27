"""Read-only engine for the gac_pay database (pay_sub_account_journal).

This is the recharge module's source engine. The connection settings come from
the shared ``port/.env`` (GAC_PAY prefix) via the management config, so there
is no separate service configuration.
"""
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from management.app.core.config import get_gac_pay_settings

_pay_settings = get_gac_pay_settings()

pay_engine = create_engine(
    _pay_settings.database_url,
    pool_pre_ping=True,
    pool_recycle=3600,
)
PaySessionLocal = sessionmaker(
    bind=pay_engine, autoflush=False, autocommit=False
)


def get_pay_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a read-only gac_pay session."""
    db = PaySessionLocal()
    try:
        yield db
    finally:
        db.close()

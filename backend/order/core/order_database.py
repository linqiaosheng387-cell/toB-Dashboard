"""Read-only engine for the gac MySQL instance (gac_order schema).

gac_order is a schema on the same gac instance as gac_user (159.138.167.72), so
the GAC_USER connection settings are reused: the default database stays
gac_user, while the sync reads gac_order.order_info through its fully-qualified
name. Connection settings come from the shared port/.env via the management
config.
"""
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from management.app.core.config import get_gac_settings

_gac_settings = get_gac_settings()

order_engine = create_engine(
    _gac_settings.database_url,
    pool_pre_ping=True,
    pool_recycle=3600,
)
OrderSessionLocal = sessionmaker(
    bind=order_engine, autoflush=False, autocommit=False
)


def get_order_source_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a read-only gac instance session."""
    db = OrderSessionLocal()
    try:
        yield db
    finally:
        db.close()

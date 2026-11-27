"""Read-only engine for the gac MySQL instance (gac_user + gac_pay schemas).

gac_user and gac_pay are schemas on the same MySQL host (159.138.167.72), so a
single connection joins both via fully-qualified names (gac_user.table,
gac_pay.table). Connection settings come from the shared port/.env
(GAC_USER_ prefix) via the management config.
"""
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from management.app.core.config import get_gac_settings

_gac_settings = get_gac_settings()

gac_engine = create_engine(
    _gac_settings.database_url,
    pool_pre_ping=True,
    pool_recycle=3600,
)
GacSessionLocal = sessionmaker(bind=gac_engine, autoflush=False, autocommit=False)


def get_gac_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a read-only gac session."""
    db = GacSessionLocal()
    try:
        yield db
    finally:
        db.close()

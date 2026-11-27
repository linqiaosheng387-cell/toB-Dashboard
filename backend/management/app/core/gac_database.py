"""Read-only SQLAlchemy engine for the gac_user database (company master data)."""
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from .config import get_gac_settings

_gac_settings = get_gac_settings()

gac_engine = create_engine(
    _gac_settings.database_url,
    pool_pre_ping=True,
    pool_recycle=3600,
)
GacSessionLocal = sessionmaker(bind=gac_engine, autoflush=False, autocommit=False)


def get_gac_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a read-only gac_user session."""
    db = GacSessionLocal()
    try:
        yield db
    finally:
        db.close()

"""OmniMind — Database models and initialization.

Supports both PostgreSQL (prod) and SQLite (dev) via config-driven DATABASE_URL.

Phase 1 (MVP): plaintext stored directly in text column.
Phase 2: AES-256-GCM encrypted_blob + iv replaces this.
"""

import uuid
from datetime import datetime, timezone
from typing import Generator

from sqlalchemy import (
    Column,
    String,
    Text,
    DateTime,
    create_engine,
    event,
)
from sqlalchemy.orm import declarative_base, sessionmaker, Session

from .config import DATABASE_URL

Base = declarative_base()


class MemoryRecord(Base):
    __tablename__ = "memories"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), nullable=False, index=True)
    text = Column(Text, nullable=False)
    tags = Column(Text, nullable=True)     # JSON-encoded list
    source = Column(String(100), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


connect_args = {}
if "sqlite" in DATABASE_URL:
    connect_args["check_same_thread"] = False

engine = create_engine(DATABASE_URL, echo=False, connect_args=connect_args)


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record):
    """Enable WAL mode and foreign keys for SQLite."""
    if "sqlite" not in DATABASE_URL:
        return
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db():
    """Create all tables. Call on startup."""
    Base.metadata.create_all(bind=engine)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency: yields a DB session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

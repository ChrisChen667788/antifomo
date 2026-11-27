from collections.abc import Generator
from datetime import UTC, datetime

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.sqlite_compat import ensure_sqlite_compat_columns


settings = get_settings()

connect_args = {}
if settings.database_url.startswith("sqlite"):
    connect_args["check_same_thread"] = False
    connect_args["timeout"] = 30

engine = create_engine(settings.database_url, pool_pre_ping=True, connect_args=connect_args)

def configure_sqlite_connection(dbapi_connection, _connection_record):  # type: ignore[no-untyped-def]
    # Early Alembic versions used a PostgreSQL-style now() default. Keep
    # already-migrated SQLite files writable without rebuilding user tables.
    dbapi_connection.create_function("now", 0, lambda: datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S.%f"))
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=5000")
    finally:
        cursor.close()

if settings.database_url.startswith("sqlite"):
    event.listen(engine, "connect", configure_sqlite_connection)

ensure_sqlite_compat_columns(engine)

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, class_=Session)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

"""Database engine, session factory, and FastAPI session dependency."""

from functools import lru_cache
from typing import Generator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings


class DatabaseConfigurationError(RuntimeError):
    """Raised when the database connection is not configured correctly."""


def _get_database_url() -> str:
    """Return a SQLAlchemy URL from the configured database connection string."""
    database_url = settings.database_url
    if not database_url or not database_url.strip():
        raise DatabaseConfigurationError("DATABASE_URL is not configured.")

    if database_url.startswith("postgres://"):
        return database_url.replace("postgres://", "postgresql+psycopg://", 1)
    if database_url.startswith("postgresql://"):
        return database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    if database_url.startswith("postgresql+psycopg://"):
        return database_url
    if database_url.startswith("sqlite://"):
        return database_url

    raise DatabaseConfigurationError(
        "DATABASE_URL must use a PostgreSQL or SQLite connection URL."
    )


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Create and reuse the application-wide SQLAlchemy engine."""
    try:
        database_url = _get_database_url()
        connect_args = {"check_same_thread": False} if database_url.startswith("sqlite://") else {}
        engine = create_engine(database_url, pool_pre_ping=True, connect_args=connect_args)
        if database_url.startswith("sqlite://"):
            @event.listens_for(engine, "connect")
            def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
                cursor = dbapi_connection.cursor()
                try:
                    cursor.execute("PRAGMA foreign_keys=ON")
                finally:
                    cursor.close()

        return engine
    except (ImportError, SQLAlchemyError) as exc:
        raise DatabaseConfigurationError(
            "DATABASE_URL is invalid or the PostgreSQL driver is unavailable."
        ) from exc


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    """Return the reusable SQLAlchemy session factory."""
    return sessionmaker(bind=get_engine(), autoflush=False, autocommit=False)


def get_db() -> Generator[Session, None, None]:
    """Provide a database session to a FastAPI request and always close it."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def check_database_connection() -> None:
    """Raise when a simple query cannot reach the configured database."""
    with get_engine().connect() as connection:
        connection.execute(text("SELECT 1"))

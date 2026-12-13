"""Database engine, connection-pool isolation, and tenant RLS transaction helpers."""

from __future__ import annotations

from collections.abc import Generator
from uuid import UUID

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


def _build_runtime_engine() -> Engine:
    settings = get_settings()
    engine = create_engine(
        settings.database_url,
        pool_pre_ping=True,
        pool_reset_on_return="rollback",
        future=True,
    )

    @event.listens_for(engine, "checkin")
    def _reset_session_on_checkin(dbapi_connection, _connection_record) -> None:
        """Prevent session-level GUCs from ever leaking across pooled connections."""
        try:
            cursor = dbapi_connection.cursor()
            cursor.execute("RESET ALL;")
            cursor.close()
            dbapi_connection.rollback()
        except Exception:
            # If connection is already broken/closed, pool_pre_ping will discard it.
            pass

    return engine


engine = _build_runtime_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """Yield a runtime DB session using the non-owner NOBYPASSRLS sqip_app role."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def set_tenant_context(db: Session, organization_id: UUID) -> None:
    """Bind transaction-local tenant context for PostgreSQL FORCE ROW LEVEL SECURITY."""
    db.execute(
        text("SELECT set_config('app.current_organization_id', :org_id, true)"),
        {"org_id": str(organization_id)},
    )


def set_user_context(db: Session, user_id: UUID) -> None:
    """Bind transaction-local authenticated user ID for membership/org discovery RLS."""
    db.execute(
        text("SELECT set_config('app.current_user_id', :user_id, true)"),
        {"user_id": str(user_id)},
    )

"""Health check endpoint verifying real PostgreSQL, pgvector, and runtime role."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: str
    environment: str
    database_connected: bool
    database_role: str | None = None
    pgvector_version: str | None = None
    alembic_revision: str | None = None
    detail: str | None = None


@router.get("/health", response_model=HealthResponse)
def health_check(
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> HealthResponse:
    settings = get_settings()
    try:
        role_row = db.execute(text("SELECT current_user")).scalar_one()
        vec_row = db.execute(
            text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        ).scalar_one_or_none()
        rev_row = db.execute(
            text(
                "SELECT CASE WHEN to_regclass('public.alembic_version') IS NOT NULL "
                "THEN (SELECT version_num FROM public.alembic_version LIMIT 1) ELSE NULL END"
            )
        ).scalar_one_or_none()

        if vec_row is None:
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
            return HealthResponse(
                status="degraded",
                environment=settings.app_env,
                database_connected=True,
                database_role=role_row,
                pgvector_version=None,
                alembic_revision=rev_row,
                detail="pgvector extension is not installed",
            )

        return HealthResponse(
            status="ok",
            environment=settings.app_env,
            database_connected=True,
            database_role=role_row,
            pgvector_version=vec_row,
            alembic_revision=rev_row,
        )
    except Exception as exc:  # noqa: BLE001
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return HealthResponse(
            status="degraded",
            environment=settings.app_env,
            database_connected=False,
            detail=str(exc),
        )

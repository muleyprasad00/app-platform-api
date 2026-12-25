"""Application and database health check endpoints."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError

from app.database import (
    DatabaseConfigurationError,
    check_database_connection,
)

router = APIRouter(
    tags=["health"],
)
database_router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    """Response returned when the API is healthy."""

    status: str = Field(description="Current API health status.")
    message: str = Field(description="Human-readable health status message.")


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Check API health",
    description="Returns a simple status message to confirm that the API is running.",
    response_description="The API health status.",
)
def get_health() -> HealthResponse:
    """Return the current API health status."""
    return HealthResponse(
        status="healthy",
        message="App Platform API is running",
    )


class DatabaseHealthResponse(BaseModel):
    """Response returned when the database is reachable."""

    status: str
    database: str


@database_router.get(
    "/health/db",
    response_model=DatabaseHealthResponse,
    summary="Check database health",
    description="Runs a simple query to confirm that PostgreSQL is reachable.",
    response_description="The database health status.",
)
def get_database_health() -> DatabaseHealthResponse:
    """Return database health without exposing connection details."""
    try:
        check_database_connection()
    except DatabaseConfigurationError as exc:
        raise HTTPException(
            status_code=503,
            detail="Database is not configured or could not be reached.",
        ) from exc
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail="Database connection failed.",
        ) from exc

    return DatabaseHealthResponse(status="healthy", database="connected")

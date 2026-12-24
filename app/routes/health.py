"""Health check endpoint."""

from fastapi import APIRouter
from pydantic import BaseModel, Field

router = APIRouter(
    tags=["health"],
)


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

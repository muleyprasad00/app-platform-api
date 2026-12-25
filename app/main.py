"""Application entry point for the App Platform API."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.routes.configuration import router as configuration_router
from app.routes.github import router as github_router
from app.routes.health import database_router, router as health_router

app = FastAPI(
    title=settings.app_name,
    description=settings.app_description,
    version=settings.app_version,
    openapi_tags=[
        {
            "name": "health",
            "description": "Health-check endpoints.",
        },
        {
            "name": "github",
            "description": "Read and write access to the configured GitHub repository.",
        },
        {
            "name": "configuration",
            "description": "Generic application configuration management.",
        },
    ],
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Accept", "Authorization", "Content-Type", "Origin", "X-Requested-With"],
)

app.include_router(health_router, prefix="/api")
app.include_router(database_router)
app.include_router(github_router, prefix="/api")
app.include_router(configuration_router, prefix="/api")

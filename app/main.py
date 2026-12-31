"""Application entry point for the App Platform API."""

from contextlib import asynccontextmanager
import json
import logging
from pathlib import Path

import alembic.config
from alembic import command
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select

from app.auth import hash_password
from app.core.config import settings
from app.database import get_session_factory
from app.models import AppConfig, Application, User, UserRole
from app.constix.routes.attachments import router as constix_attachments_router
from app.constix.routes.categories import router as constix_categories_router
from app.constix.routes.commerce import router as constix_commerce_router
from app.constix.routes.dashboard import router as constix_dashboard_router
from app.constix.routes.expenses import router as constix_expenses_router
from app.constix.routes.progress import router as constix_progress_router
from app.constix.routes.projects import router as constix_projects_router
from app.routes.ai import router as ai_router
from app.routes.applications import router as applications_router
from app.routes.auth import router as auth_router
from app.routes.configuration import router as configuration_router
from app.routes.github import router as github_router
from app.routes.health import database_router, router as health_router
from app.routes.users import router as users_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Apply database migrations and bootstrap the generic default application."""
    try:
        alembic_config = alembic.config.Config(
            str(Path(__file__).resolve().parents[1] / "alembic.ini")
        )
        command.upgrade(alembic_config, "head")

        db = get_session_factory()()
        try:
            default_app = db.scalar(
                select(Application).where(Application.is_default.is_(True))
            )
            if default_app is None:
                default_app = db.scalar(select(Application).where(Application.app_id == "default"))
                if default_app is None:
                    default_app = Application(app_id="default", name="Default Application", is_active=True, is_default=True)
                    db.add(default_app)
                    db.flush()
                else:
                    default_app.is_default = True

            db.commit()

            # Seed the checked-in Constix navigation only when its database config is empty.
            constix_app = db.scalar(
                select(Application).where(Application.app_id == settings.constix_app_id)
            )
            constix_config_path = Path(__file__).resolve().parents[1] / "constix.config.json"
            if constix_app is not None and constix_config_path.is_file():
                try:
                    configured_navigation = json.loads(
                        constix_config_path.read_text(encoding="utf-8")
                    )
                except (OSError, json.JSONDecodeError):
                    logger.exception("Could not read the checked-in Constix UI configuration")
                else:
                    if isinstance(configured_navigation, dict):
                        app_config = db.scalar(
                            select(AppConfig).where(AppConfig.application_id == constix_app.id)
                        )
                        if app_config is None:
                            db.add(
                                AppConfig(
                                    application_id=constix_app.id,
                                    config=configured_navigation,
                                    version=1,
                                )
                            )
                            db.commit()
                        elif not app_config.config:
                            app_config.config = configured_navigation
                            app_config.version += 1
                            db.commit()

            if bool(settings.super_admin_email) != bool(settings.super_admin_password):
                raise RuntimeError(
                    "SUPER_ADMIN_EMAIL and SUPER_ADMIN_PASSWORD must both be configured."
                )
            if settings.super_admin_email and settings.super_admin_password:
                super_admin_email = settings.super_admin_email.strip().lower()
                existing = db.scalar(select(User).where(User.email == super_admin_email))
                if existing is not None and existing.role != UserRole.SUPER_ADMIN.value:
                    raise RuntimeError(
                        "SUPER_ADMIN_EMAIL belongs to an account that is not a Super Admin."
                    )
                super_admin = db.scalar(
                    select(User).where(User.role == UserRole.SUPER_ADMIN.value)
                )
                if existing is None and super_admin is None:
                    db.add(
                        User(
                            name=settings.super_admin_name or "Super Administrator",
                            email=super_admin_email,
                            password_hash=hash_password(settings.super_admin_password),
                            role=UserRole.SUPER_ADMIN.value,
                            is_active=True,
                        )
                    )
                    db.commit()

        finally:
            db.close()
    except Exception:
        # The API remains usable for health checks when the database is unavailable.
        logger.exception("Application database initialization failed")
    yield


app = FastAPI(
    title=settings.app_name,
    description=settings.app_description,
    version=settings.app_version,
    lifespan=lifespan,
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

app.include_router(health_router, prefix="/api")
app.include_router(database_router)
app.include_router(github_router, prefix="/api")
app.include_router(configuration_router, prefix="/api")
app.include_router(auth_router)
app.include_router(applications_router)
app.include_router(users_router)
app.include_router(ai_router)
app.include_router(constix_projects_router)
app.include_router(constix_expenses_router)
app.include_router(constix_categories_router)
app.include_router(constix_commerce_router)
app.include_router(constix_progress_router)
app.include_router(constix_dashboard_router)
app.include_router(constix_attachments_router)

# Keep CORS outside FastAPI's error middleware so browser clients can read 500 responses.
fastapi_app = app
app = CORSMiddleware(
    app=fastapi_app,
    allow_origins=settings.allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Accept", "Authorization", "Content-Type", "Origin", "X-Requested-With"],
)
# Keep FastAPI's dependency override map reachable to ASGI test clients through
# the outer CORS middleware. Both references point to the same mapping.
app.dependency_overrides = fastapi_app.dependency_overrides

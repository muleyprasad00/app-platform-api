import json
from datetime import datetime
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_super_admin
from app.database import get_db
from app.models import AppConfig, Application, User, UserRole

router = APIRouter(prefix="/applications", tags=["applications"])


class ApplicationCreate(BaseModel):
    app_id: str = Field(min_length=1, max_length=255)
    name: str = Field(min_length=1, max_length=255)
    launch_url: Optional[str] = Field(default=None, max_length=2048)
    is_active: bool = True
    is_default: bool = False


class ApplicationUpdate(BaseModel):
    app_id: Optional[str] = Field(default=None, min_length=1, max_length=255)
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    launch_url: Optional[str] = Field(default=None, max_length=2048)
    is_active: Optional[bool] = None
    is_default: Optional[bool] = None


class ApplicationResponse(BaseModel):
    id: int
    app_id: str
    name: str
    launch_url: Optional[str]
    is_active: bool
    is_default: bool

    model_config = {"from_attributes": True}


class ApplicationConfigResponse(BaseModel):
    application_id: str
    config: dict[str, Any]
    version: int
    updated_at: Optional[datetime] = None


class ApplicationConfigUpdate(BaseModel):
    config: dict[str, Any]


def get_application(db: Session, app_id: str) -> Application:
    application = db.scalar(select(Application).where(Application.app_id == app_id))
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    return application


def can_access_application(db: Session, user: User, application: Application) -> bool:
    if user.role == UserRole.SUPER_ADMIN.value:
        return application.is_default and application.is_active
    if not application.is_active:
        return False
    if application.is_default:
        return True
    if application in user.applications:
        return True
    return (
        user.role == UserRole.USER.value
        and user.creator is not None
        and user.creator.role == UserRole.ADMIN.value
        and application in user.creator.applications
    )


def get_or_create_application_config(db: Session, application: Application) -> AppConfig:
    app_config = db.scalar(
        select(AppConfig).where(AppConfig.application_id == application.id)
    )
    if app_config is None:
        app_config = AppConfig(application_id=application.id, config={}, version=1)
        db.add(app_config)
        db.commit()
        db.refresh(app_config)
    return app_config


@router.get("/{app_id}/config", response_model=ApplicationConfigResponse)
def read_application_config(
    app_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ApplicationConfigResponse:
    application = get_application(db, app_id)
    if not can_access_application(db, current_user, application):
        raise HTTPException(status_code=403, detail="Application access denied")

    app_config = get_or_create_application_config(db, application)
    return ApplicationConfigResponse(
        application_id=app_id,
        config=app_config.config,
        version=app_config.version,
        updated_at=app_config.updated_at,
    )


@router.put(
    "/{app_id}/config",
    response_model=ApplicationConfigResponse,
    dependencies=[Depends(require_super_admin)],
)
def update_application_config(
    app_id: str,
    request: ApplicationConfigUpdate,
    db: Session = Depends(get_db),
) -> ApplicationConfigResponse:
    application = get_application(db, app_id)
    if not application.is_default:
        raise HTTPException(status_code=403, detail="Application access denied")
    if not application.is_active:
        raise HTTPException(status_code=404, detail="Application not found")

    try:
        json.dumps(request.config, allow_nan=False)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Configuration must be valid JSON") from None

    app_config = db.scalar(
        select(AppConfig).where(AppConfig.application_id == application.id)
    )
    if app_config is None:
        app_config = AppConfig(
            application_id=application.id,
            config=request.config,
            version=1,
        )
    else:
        app_config.config = request.config
        app_config.version += 1
    db.add(app_config)
    db.commit()
    db.refresh(app_config)

    return ApplicationConfigResponse(
        application_id=app_id,
        config=app_config.config,
        version=app_config.version,
        updated_at=app_config.updated_at,
    )


@router.post("", response_model=ApplicationResponse, dependencies=[Depends(require_super_admin)], status_code=201)
def create_application(request: ApplicationCreate, db: Session = Depends(get_db)) -> Application:
    if db.scalar(select(Application).where(Application.app_id == request.app_id)):
        raise HTTPException(status_code=409, detail="Application ID already exists")
    if request.is_default:
        if not request.is_active:
            raise HTTPException(status_code=400, detail="The default application must be active")
        for existing in db.scalars(select(Application).where(Application.is_default.is_(True))).all():
            existing.is_default = False
        db.flush()
    application = Application(**request.model_dump())
    db.add(application)
    db.flush()
    db.add(AppConfig(application_id=application.id, config={}, version=1))
    db.commit()
    db.refresh(application)
    return application


@router.get("", response_model=list[ApplicationResponse])
def list_applications(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> list[Application]:
    applications = list(db.scalars(select(Application).order_by(Application.name)))
    if current_user.role == UserRole.SUPER_ADMIN.value:
        return applications
    return [item for item in applications if can_access_application(db, current_user, item)]


@router.get("/{app_id}", response_model=ApplicationResponse)
def get_application_endpoint(app_id: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> Application:
    application = get_application(db, app_id)
    if not can_access_application(db, current_user, application):
        raise HTTPException(status_code=403, detail="Application access denied")
    return application


@router.put("/{app_id}", response_model=ApplicationResponse, dependencies=[Depends(require_super_admin)])
def update_application(app_id: str, request: ApplicationUpdate, db: Session = Depends(get_db)) -> Application:
    application = get_application(db, app_id)
    updates = request.model_dump(exclude_unset=True)
    if "app_id" in updates:
        existing = db.scalar(select(Application).where(Application.app_id == updates["app_id"], Application.id != application.id))
        if existing:
            raise HTTPException(status_code=409, detail="Application ID already exists")
    if updates.get("is_default") is True:
        if updates.get("is_active", application.is_active) is False:
            raise HTTPException(status_code=400, detail="The default application must be active")
        for existing in db.scalars(select(Application).where(Application.is_default.is_(True), Application.id != application.id)).all():
            existing.is_default = False
        db.flush()
    if updates.get("is_active") is False and application.is_default:
        raise HTTPException(status_code=400, detail="The default application must remain active")
    if updates.get("is_default") is False:
        if not db.scalar(select(Application).where(Application.is_default.is_(True), Application.id != application.id)):
            raise HTTPException(status_code=400, detail="Exactly one application must remain the default")
    for field, value in updates.items():
        setattr(application, field, value)
    db.commit()
    db.refresh(application)
    return application


@router.delete("/{app_id}", dependencies=[Depends(require_super_admin)], status_code=204)
def delete_application(app_id: str, db: Session = Depends(get_db)) -> None:
    application = get_application(db, app_id)
    if application.is_default:
        raise HTTPException(status_code=400, detail="The default application cannot be deleted")
    db.delete(application)
    db.commit()

from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_admin
from app.database import get_db
from app.models import Application, User
from app.services.configuration import (
    get_configuration,
    list_configuration_files,
    save_configuration,
)
from app.services.github import GitHubServiceError, get_repository

router = APIRouter(prefix="/applications", tags=["applications"])
APPLICATION_CONFIG_FILENAME = "config.json"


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
    sha: Optional[str] = None
    operation: Optional[Literal["created", "updated"]] = None
    commit_sha: Optional[str] = None


class ApplicationConfigUpdate(BaseModel):
    config: dict[str, Any]


def get_application(db: Session, app_id: str) -> Application:
    application = db.scalar(select(Application).where(Application.app_id == app_id))
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    return application


def can_access_application(db: Session, user: User, application: Application) -> bool:
    if user.role == "admin":
        return application.is_active
    if not application.is_active:
        return False
    if application.is_default:
        return True
    return application in user.applications


@router.get("/{app_id}/config", response_model=ApplicationConfigResponse)
def read_application_config(
    app_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ApplicationConfigResponse:
    application = get_application(db, app_id)
    if not can_access_application(db, current_user, application):
        raise HTTPException(status_code=403, detail="Application access denied")

    try:
        branch = get_repository()["default_branch"]
        config_file = get_configuration(app_id, APPLICATION_CONFIG_FILENAME, branch)
    except GitHubServiceError as error:
        raise HTTPException(status_code=error.status_code, detail=error.message) from None

    return ApplicationConfigResponse(
        application_id=app_id,
        config=config_file["content"],
        sha=config_file.get("sha"),
    )


@router.put(
    "/{app_id}/config",
    response_model=ApplicationConfigResponse,
    dependencies=[Depends(require_admin)],
)
def update_application_config(
    app_id: str,
    request: ApplicationConfigUpdate,
    db: Session = Depends(get_db),
) -> ApplicationConfigResponse:
    application = get_application(db, app_id)
    if not application.is_active:
        raise HTTPException(status_code=404, detail="Application not found")

    try:
        branch = get_repository()["default_branch"]
        result = save_configuration(
            app_id,
            APPLICATION_CONFIG_FILENAME,
            branch,
            request.config,
            f"Update {app_id} UI configuration",
        )
    except GitHubServiceError as error:
        raise HTTPException(status_code=error.status_code, detail=error.message) from None

    return ApplicationConfigResponse(
        application_id=app_id,
        config=request.config,
        operation=result["operation"],
        commit_sha=result.get("commit_sha"),
    )


@router.post("", response_model=ApplicationResponse, dependencies=[Depends(require_admin)], status_code=201)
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
    try:
        branch = get_repository()["default_branch"]
        try:
            configuration_files = list_configuration_files(application.app_id, branch)
        except GitHubServiceError as error:
            if error.status_code != 404 or not error.message.startswith("Directory '"):
                raise
            configuration_files = []
        if APPLICATION_CONFIG_FILENAME not in configuration_files:
            save_configuration(
                application.app_id,
                APPLICATION_CONFIG_FILENAME,
                branch,
                {},
                f"Initialize {application.app_id} configuration",
            )
    except GitHubServiceError as error:
        db.rollback()
        raise HTTPException(status_code=error.status_code, detail=error.message) from None
    db.commit()
    db.refresh(application)
    return application


@router.get("", response_model=list[ApplicationResponse])
def list_applications(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> list[Application]:
    applications = list(db.scalars(select(Application).order_by(Application.name)))
    if current_user.role == "admin":
        return [item for item in applications if item.is_active]
    return [item for item in applications if can_access_application(db, current_user, item)]


@router.get("/{app_id}", response_model=ApplicationResponse)
def get_application_endpoint(app_id: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> Application:
    application = get_application(db, app_id)
    if not can_access_application(db, current_user, application):
        raise HTTPException(status_code=403, detail="Application access denied")
    return application


@router.put("/{app_id}", response_model=ApplicationResponse, dependencies=[Depends(require_admin)])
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


@router.delete("/{app_id}", dependencies=[Depends(require_admin)], status_code=204)
def delete_application(app_id: str, db: Session = Depends(get_db)) -> None:
    application = get_application(db, app_id)
    if application.is_default:
        raise HTTPException(status_code=400, detail="The default application cannot be deleted")
    db.delete(application)
    db.commit()

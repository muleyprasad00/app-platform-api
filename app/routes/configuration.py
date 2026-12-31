"""Generic configuration management endpoints."""

from typing import Any, Literal, NoReturn, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_super_admin
from app.database import get_db
from app.models import User, UserRole
from app.routes.applications import can_access_application, get_application
from app.services.configuration import (
    get_configuration,
    list_applications,
    list_configuration_files,
    save_configuration,
)
from app.services.github import GitHubServiceError, get_repository

router = APIRouter(tags=["configuration"])


def _raise_http_error(error: GitHubServiceError) -> NoReturn:
    """Convert safe service errors into FastAPI responses."""
    raise HTTPException(status_code=error.status_code, detail=error.message) from None


def _resolve_branch(branch: Optional[str]) -> str:
    """Use the requested branch or the repository default branch."""
    if branch:
        return branch
    try:
        return get_repository()["default_branch"]
    except GitHubServiceError as error:
        _raise_http_error(error)


class ConfigurationResponse(BaseModel):
    """A decoded JSON configuration file."""

    application: str
    filename: str
    branch: str
    content: dict[str, Any]
    sha: Optional[str] = None


class ConfigurationWriteRequest(BaseModel):
    """Configuration content and commit details."""

    branch: Optional[str] = Field(
        default=None,
        description="Target branch. Uses the repository default branch when omitted.",
    )
    content: dict[str, Any] = Field(description="JSON object to save.")
    message: str = Field(min_length=1, description="Commit message.")


class ConfigurationWriteResponse(BaseModel):
    """Result of creating or updating a configuration file."""

    operation: Literal["created", "updated"]
    application: str
    filename: str
    branch: str
    commit_sha: Optional[str] = None
    commit_url: Optional[str] = None


@router.get("/configurations/applications", summary="List applications")
def read_applications(
    branch: Optional[str] = Query(
        default=None,
        description="Branch name. Uses the repository default branch when omitted.",
    ),
    _: User = Depends(require_super_admin),
) -> list[str]:
    """List top-level application folders for administrators."""
    try:
        selected_branch = _resolve_branch(branch)
        return list_applications(selected_branch)
    except GitHubServiceError as error:
        _raise_http_error(error)


@router.get(
    "/configurations/applications/{application}/files",
    summary="List application configuration files",
    dependencies=[Depends(require_super_admin)],
)
def read_configuration_files(
    application: str,
    branch: Optional[str] = Query(
        default=None,
        description="Branch name. Uses the repository default branch when omitted.",
    ),
) -> list[str]:
    """List JSON configuration files in an application's folder."""
    try:
        selected_branch = _resolve_branch(branch)
        return list_configuration_files(application, selected_branch)
    except GitHubServiceError as error:
        _raise_http_error(error)


@router.get(
    "/configurations/applications/{application}/files/{filename}",
    summary="Fetch an application configuration",
)
def read_configuration(
    application: str,
    filename: str,
    branch: Optional[str] = Query(
        default=None,
        description="Branch name. Uses the repository default branch when omitted.",
    ),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ConfigurationResponse:
    """Fetch configuration only when the user may access the application."""
    try:
        app_record = get_application(db, application)
        if current_user.role != UserRole.SUPER_ADMIN.value and not can_access_application(
            db, current_user, app_record
        ):
            raise HTTPException(status_code=403, detail="Application access denied")
        selected_branch = _resolve_branch(branch)
        return ConfigurationResponse(**get_configuration(application, filename, selected_branch))
    except GitHubServiceError as error:
        _raise_http_error(error)


@router.put(
    "/configurations/applications/{application}/files/{filename}",
    summary="Save or update an application configuration",
    dependencies=[Depends(require_super_admin)],
)
def write_configuration(
    application: str,
    filename: str,
    request: ConfigurationWriteRequest,
) -> ConfigurationWriteResponse:
    """Create or update a configuration JSON file and commit it."""
    try:
        selected_branch = _resolve_branch(request.branch)
        result = save_configuration(
            application,
            filename,
            selected_branch,
            request.content,
            request.message,
        )
        return ConfigurationWriteResponse(**result)
    except GitHubServiceError as error:
        _raise_http_error(error)

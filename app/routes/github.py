"""GitHub repository read and write endpoints."""

from typing import Any, Literal, NoReturn, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth import require_super_admin
from pydantic import BaseModel, Field

from app.services.github import (
    GitHubServiceError,
    create_branch,
    create_or_update_file,
    get_branches,
    get_file,
    get_repository,
)

router = APIRouter(tags=["github"], dependencies=[Depends(require_super_admin)])


def _raise_http_error(error: GitHubServiceError) -> NoReturn:
    """Convert safe service errors into FastAPI responses."""
    raise HTTPException(status_code=error.status_code, detail=error.message) from None


class RepositoryResponse(BaseModel):
    """Public repository details returned by GitHub."""

    id: int
    name: str
    full_name: str
    private: bool
    visibility: Optional[str] = None
    description: Optional[str] = None
    html_url: str
    default_branch: str


class BranchResponse(BaseModel):
    """A branch name and its latest commit SHA."""

    name: str
    commit: Optional[str] = None
    url: Optional[str] = None
    html_url: Optional[str] = None


class FileResponse(BaseModel):
    """File metadata and decoded text content."""

    name: Optional[str] = None
    path: Optional[str] = None
    sha: Optional[str] = None
    size: Optional[int] = None
    html_url: Optional[str] = None
    content: str


class FileWriteRequest(BaseModel):
    """JSON configuration file to create or update."""

    branch: str = Field(min_length=1, description="Target branch name.")
    path: str = Field(min_length=1, description="Repository-relative JSON file path.")
    content: dict[str, Any] = Field(
        description="JSON object to write to the configuration file.",
        json_schema_extra={
            "examples": [
                {
                    "columns": [
                        {
                            "field": "name",
                            "headerName": "Name",
                            "visible": True,
                        }
                    ]
                }
            ]
        },
    )
    message: str = Field(min_length=1, description="Commit message.")

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "branch": "development",
                    "path": "configs/development/grid-config.json",
                    "content": {
                        "columns": [
                            {
                                "field": "name",
                                "headerName": "Name",
                                "visible": True,
                            }
                        ]
                    },
                    "message": "Update grid configuration",
                }
            ]
        }
    }


class FileWriteResponse(BaseModel):
    """Result of a file commit."""

    operation: Literal["created", "updated"]
    path: str
    branch: str
    commit_sha: Optional[str] = None
    commit_url: Optional[str] = None


class BranchCreateRequest(BaseModel):
    """Name of a new branch and the branch it should start from."""

    branch_name: str = Field(min_length=1, description="Name for the new branch.")
    source_branch: str = Field(min_length=1, description="Existing source branch.")

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "branch_name": "feature/grid-config",
                    "source_branch": "development",
                }
            ]
        }
    }


@router.get(
    "/github/repository",
    summary="Get repository information",
    description="Return basic information for the configured repository.",
    response_model=RepositoryResponse,
)
def read_repository() -> RepositoryResponse:
    """Return information about the configured GitHub repository."""
    try:
        return get_repository()
    except GitHubServiceError as error:
        _raise_http_error(error)


@router.get(
    "/github/branches",
    summary="List repository branches",
    description="Return the available branches in the configured repository.",
    response_model=list[BranchResponse],
    response_model_exclude_none=True,
)
def read_branches() -> list[BranchResponse]:
    """Return branch names and their latest commit IDs."""
    try:
        return get_branches()
    except GitHubServiceError as error:
        _raise_http_error(error)


@router.get(
    "/github/files",
    summary="Read a repository file",
    description="Return file metadata and decoded text content from a selected branch.",
    response_model=FileResponse,
)
def read_file(
    branch: str = Query(..., description="Branch name, such as main."),
    path: str = Query(
        ...,
        min_length=1,
        description="Repository-relative file path, such as config.json.",
    ),
) -> dict[str, Any]:
    """Read a text file from the configured repository."""
    try:
        return get_file(branch, path)
    except GitHubServiceError as error:
        _raise_http_error(error)


@router.put(
    "/github/files",
    summary="Create or update a JSON configuration file",
    description=(
        "Create the file when it does not exist, or update it using its current "
        "Git blob SHA. The response identifies which operation was performed."
    ),
    response_model=FileWriteResponse,
    responses={
        401: {"description": "GitHub token is invalid."},
        403: {"description": "GitHub denied access to the repository."},
        409: {"description": "GitHub could not apply the commit because of a conflict."},
        429: {"description": "GitHub API rate limit exceeded."},
        422: {"description": "The request body or GitHub file data is invalid."},
        503: {"description": "GitHub repository configuration is incomplete."},
    },
)
def write_file(request: FileWriteRequest) -> FileWriteResponse:
    """Create or update JSON content on the requested branch."""
    try:
        return create_or_update_file(
            request.branch,
            request.path,
            request.content,
            request.message,
        )
    except GitHubServiceError as error:
        _raise_http_error(error)


@router.post(
    "/github/branches",
    summary="Create a branch",
    description=(
        "Create a branch at the latest commit of the requested existing source branch."
    ),
    response_model=BranchResponse,
    response_model_exclude_none=True,
    responses={
        401: {"description": "GitHub token is invalid."},
        403: {"description": "GitHub denied access to the repository."},
        409: {"description": "A branch with that name already exists."},
        404: {"description": "The repository or source branch was not found."},
        429: {"description": "GitHub API rate limit exceeded."},
        503: {"description": "GitHub repository configuration is incomplete."},
    },
)
def write_branch(request: BranchCreateRequest) -> BranchResponse:
    """Create a new branch from an existing branch."""
    try:
        return create_branch(request.branch_name, request.source_branch)
    except GitHubServiceError as error:
        _raise_http_error(error)

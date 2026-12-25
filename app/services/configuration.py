"""Application configuration operations stored in the GitHub repository."""

import json
from typing import Any

from app.services.github import (
    GitHubServiceError,
    create_or_update_file,
    get_file,
    list_directory,
)


def _validate_name(name: str, label: str) -> str:
    """Reject names that could escape the repository folder structure."""
    if (
        not name
        or name.startswith("/")
        or "/" in name
        or "\\" in name
        or name in {".", ".."}
    ):
        raise GitHubServiceError(f"Invalid {label}.", 400)
    return name


def _configuration_path(application: str, filename: str) -> str:
    application = _validate_name(application, "application ID")
    filename = _validate_name(filename, "configuration filename")
    if not filename.lower().endswith(".json"):
        raise GitHubServiceError("Configuration filename must end with .json.", 400)
    return f"{application}/{filename}"


def list_applications(branch: str) -> list[str]:
    """List top-level application folders for a branch."""
    entries = list_directory(branch)
    return sorted(entry["name"] for entry in entries if entry["type"] == "dir")


def list_configuration_files(application: str, branch: str) -> list[str]:
    """List JSON configuration files for an application folder."""
    application = _validate_name(application, "application ID")
    entries = list_directory(branch, application)
    return sorted(
        entry["name"]
        for entry in entries
        if entry["type"] == "file" and entry["name"].lower().endswith(".json")
    )


def get_configuration(application: str, filename: str, branch: str) -> dict[str, Any]:
    """Read and JSON-decode a configuration file."""
    path = _configuration_path(application, filename)
    file_data = get_file(branch, path)

    try:
        content = json.loads(file_data["content"])
    except json.JSONDecodeError:
        raise GitHubServiceError(
            f"Configuration '{filename}' contains invalid JSON.", 422
        ) from None

    if not isinstance(content, dict):
        raise GitHubServiceError(
            f"Configuration '{filename}' must contain a JSON object.", 422
        )

    return {
        "application": application,
        "filename": filename,
        "branch": branch,
        "content": content,
        "sha": file_data.get("sha"),
    }


def save_configuration(
    application: str,
    filename: str,
    branch: str,
    content: dict[str, Any],
    message: str,
) -> dict[str, Any]:
    """Create or update a JSON configuration file."""
    path = _configuration_path(application, filename)
    result = create_or_update_file(branch, path, content, message)
    return {
        "operation": result["operation"],
        "application": application,
        "filename": filename,
        "branch": branch,
        "commit_sha": result.get("commit_sha"),
        "commit_url": result.get("commit_url"),
    }

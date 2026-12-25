"""Client for reading and writing files in the configured GitHub repository."""

import base64
import json
from typing import Any, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from app.core.config import settings

GITHUB_API_URL = "https://api.github.com"


class GitHubServiceError(Exception):
    """An error that can be returned safely to an API caller."""

    def __init__(
        self,
        message: str,
        status_code: int,
        github_status_code: Optional[int] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.github_status_code = github_status_code


def _repository_url() -> str:
    """Return the configured repository URL, or a clear configuration error."""
    if not settings.github_token:
        raise GitHubServiceError("GitHub is not configured: GITHUB_TOKEN is missing.", 503)
    if not settings.github_owner or not settings.github_repository:
        raise GitHubServiceError(
            "GitHub is not configured: set GITHUB_OWNER and GITHUB_REPOSITORY.",
            503,
        )

    owner = quote(settings.github_owner, safe="")
    repository = quote(settings.github_repository, safe="")
    return f"{GITHUB_API_URL}/repos/{owner}/{repository}"


def _request_json(
    url: str,
    method: str = "GET",
    body: Optional[dict[str, Any]] = None,
) -> Any:
    """Send an authenticated GitHub API request without exposing credentials."""
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {settings.github_token}",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "app-platform-api",
    }
    if data is not None:
        headers["Content-Type"] = "application/json"

    request = Request(url, data=data, headers=headers, method=method)

    try:
        with urlopen(request, timeout=15) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        try:
            error_body = json.loads(error.read().decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            error_body = {}
        github_message = (
            error_body.get("message", "").lower()
            if isinstance(error_body, dict)
            and isinstance(error_body.get("message"), str)
            else ""
        )
        if error.code == 401:
            raise GitHubServiceError(
                "GitHub authentication failed. Check GITHUB_TOKEN.", 401, error.code
            ) from None
        if error.code == 403 and (
            error.headers.get("X-RateLimit-Remaining") == "0"
            or "rate limit" in github_message
        ):
            raise GitHubServiceError(
                "GitHub API rate limit exceeded. Try again later.", 429, error.code
            ) from None
        if error.code == 403:
            raise GitHubServiceError(
                "GitHub denied access. Check token permissions.", 403, error.code
            ) from None
        if error.code == 429:
            raise GitHubServiceError(
                "GitHub API rate limit exceeded. Try again later.", 429, error.code
            ) from None
        if error.code == 409:
            raise GitHubServiceError(
                "GitHub could not apply the change because of a conflict.",
                409,
                error.code,
            ) from None
        if error.code == 422:
            raise GitHubServiceError(
                "GitHub rejected the request. Check the branch name and file data.",
                422,
                error.code,
            ) from None
        raise GitHubServiceError(
            f"GitHub API request failed with HTTP {error.code}.", 502, error.code
        ) from None
    except (URLError, TimeoutError):
        raise GitHubServiceError("Could not connect to the GitHub API.", 502) from None
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise GitHubServiceError("GitHub returned an invalid response.", 502) from None


def _ensure_repository_exists(repository_url: str) -> None:
    """Distinguish a missing repository from a missing branch or file."""
    try:
        _request_json(repository_url)
    except GitHubServiceError as error:
        if error.github_status_code == 404:
            raise GitHubServiceError(
                "Repository not found. Check GITHUB_OWNER and GITHUB_REPOSITORY.",
                404,
            ) from None
        raise


def _branch_url(repository_url: str, branch: str) -> str:
    return f"{repository_url}/branches/{quote(branch, safe='')}"


def _get_branch(repository_url: str, branch: str) -> dict[str, Any]:
    """Return a branch's GitHub metadata, raising a useful not-found error."""
    try:
        result = _request_json(_branch_url(repository_url, branch))
    except GitHubServiceError as error:
        if error.github_status_code == 404:
            _ensure_repository_exists(repository_url)
            raise GitHubServiceError(f"Branch '{branch}' was not found.", 404) from None
        raise
    if not isinstance(result, dict):
        raise GitHubServiceError("GitHub returned invalid branch information.", 502)
    return result


def get_repository() -> dict[str, Any]:
    """Fetch basic information about the configured repository."""
    try:
        result = _request_json(_repository_url())
    except GitHubServiceError as error:
        if error.github_status_code == 404:
            raise GitHubServiceError(
                "Repository not found. Check GITHUB_OWNER and GITHUB_REPOSITORY.",
                404,
            ) from None
        raise
    if isinstance(result, dict):
        fields = (
            "id",
            "name",
            "full_name",
            "private",
            "visibility",
            "description",
            "html_url",
            "default_branch",
        )
        return {field: result[field] for field in fields if field in result}
    raise GitHubServiceError("GitHub returned invalid repository information.", 502)


def get_branches() -> list[dict[str, Any]]:
    """Fetch the configured repository's branches, following API pagination."""
    repository_url = _repository_url()
    branches: list[dict[str, Any]] = []
    page = 1

    while True:
        query = urlencode({"per_page": 100, "page": page})
        try:
            result = _request_json(f"{repository_url}/branches?{query}")
        except GitHubServiceError as error:
            if error.github_status_code == 404:
                _ensure_repository_exists(repository_url)
            raise
        if not isinstance(result, list):
            raise GitHubServiceError("GitHub returned an invalid branch list.", 502)
        branches.extend(
            {"name": branch["name"], "commit": branch["commit"]["sha"]}
            for branch in result
            if isinstance(branch, dict)
            and isinstance(branch.get("commit"), dict)
            and "name" in branch
            and "sha" in branch["commit"]
        )
        if len(result) < 100:
            return branches
        page += 1


def list_directory(branch: str, path: str = "") -> list[dict[str, Any]]:
    """List files and directories at a repository-relative path."""
    repository_url = _repository_url()
    _get_branch(repository_url, branch)

    if path:
        normalized_path = _validate_directory_path(path)
    else:
        normalized_path = ""

    url = f"{repository_url}/contents"
    if normalized_path:
        url = f"{url}/{quote(normalized_path, safe='/')}"
    query = urlencode({"ref": branch})

    try:
        result = _request_json(f"{url}?{query}")
    except GitHubServiceError as error:
        if error.github_status_code == 404:
            raise GitHubServiceError(
                f"Directory '{normalized_path or '/'}' was not found on branch '{branch}'.",
                404,
            ) from None
        raise

    if not isinstance(result, list):
        raise GitHubServiceError("GitHub returned invalid directory contents.", 502)

    return [
        {
            "name": entry["name"],
            "path": entry.get("path"),
            "type": entry["type"],
            "sha": entry.get("sha"),
            "size": entry.get("size"),
        }
        for entry in result
        if isinstance(entry, dict)
        and isinstance(entry.get("name"), str)
        and isinstance(entry.get("type"), str)
    ]


def _file_url(repository_url: str, path: str) -> str:
    encoded_path = quote(path, safe="/")
    return f"{repository_url}/contents/{encoded_path}"


def _validate_file_path(path: str) -> str:
    """Normalize a repository-relative path and reject traversal-like paths."""
    normalized_path = path
    if (
        not normalized_path
        or normalized_path.startswith("/")
        or normalized_path.endswith("/")
        or "\\" in normalized_path
        or any(part in {"", ".", ".."} for part in normalized_path.split("/"))
    ):
        raise GitHubServiceError(
            "File path must be a non-empty repository-relative path.", 400
        )
    return normalized_path


def _validate_directory_path(path: str) -> str:
    """Normalize a directory path while rejecting traversal-like segments."""
    normalized_path = path
    if (
        normalized_path.startswith("/")
        or normalized_path.endswith("/")
        or "\\" in normalized_path
        or any(part in {"", ".", ".."} for part in normalized_path.split("/"))
    ):
        raise GitHubServiceError(
            "Directory path must be a repository-relative path.", 400
        )
    return normalized_path


def get_file(branch: str, path: str) -> dict[str, Any]:
    """Fetch metadata and decoded text content for a file on a branch."""
    repository_url = _repository_url()
    _get_branch(repository_url, branch)
    normalized_path = _validate_file_path(path)
    query = urlencode({"ref": branch})
    try:
        result = _request_json(f"{_file_url(repository_url, normalized_path)}?{query}")
    except GitHubServiceError as error:
        if error.github_status_code == 404:
            raise GitHubServiceError(
                f"File '{normalized_path}' was not found on branch '{branch}'.", 404
            ) from None
        raise

    if not isinstance(result, dict) or result.get("type") != "file":
        raise GitHubServiceError(f"Path '{normalized_path}' is not a file.", 400)
    if result.get("encoding") != "base64" or not isinstance(result.get("content"), str):
        raise GitHubServiceError(
            "GitHub did not return file content; the file may be too large.", 502
        )

    try:
        content = base64.b64decode(result["content"]).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        raise GitHubServiceError("GitHub returned invalid file content.", 502) from None

    return {
        "name": result.get("name"),
        "path": result.get("path"),
        "sha": result.get("sha"),
        "size": result.get("size"),
        "html_url": result.get("html_url"),
        "content": content,
    }


def create_or_update_file(
    branch: str,
    path: str,
    content: dict[str, Any],
    message: str,
) -> dict[str, Any]:
    """Create a JSON file or update it using its current blob SHA."""
    try:
        serialized_content = (
            json.dumps(content, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        )
    except (TypeError, ValueError):
        raise GitHubServiceError("Content must be valid JSON.", 422) from None

    normalized_path = _validate_file_path(path)
    repository_url = _repository_url()
    _get_branch(repository_url, branch)

    current_sha: Optional[str] = None
    try:
        current_file = get_file(branch, normalized_path)
        current_sha = current_file["sha"]
        if not isinstance(current_sha, str) or not current_sha:
            raise GitHubServiceError(
                "GitHub did not return the existing file's SHA; refusing to overwrite it.",
                502,
            )
    except GitHubServiceError as error:
        if error.status_code != 404 or not error.message.startswith("File '"):
            raise

    request_body: dict[str, Any] = {
        "message": message,
        "content": base64.b64encode(serialized_content.encode("utf-8")).decode("ascii"),
        "branch": branch,
    }
    operation = "created"
    if current_sha:
        request_body["sha"] = current_sha
        operation = "updated"

    result = _request_json(
        _file_url(repository_url, normalized_path),
        method="PUT",
        body=request_body,
    )
    if not isinstance(result, dict) or not isinstance(result.get("commit"), dict):
        raise GitHubServiceError("GitHub returned invalid commit information.", 502)

    commit = result["commit"]
    file_info = result.get("content")
    return {
        "operation": operation,
        "path": file_info.get("path", normalized_path)
        if isinstance(file_info, dict)
        else normalized_path,
        "branch": branch,
        "commit_sha": commit.get("sha"),
        "commit_url": commit.get("html_url"),
    }


def create_branch(branch_name: str, source_branch: str) -> dict[str, Any]:
    """Create a branch at the latest commit of the selected source branch."""
    repository_url = _repository_url()
    _ensure_repository_exists(repository_url)

    try:
        _request_json(f"{repository_url}/git/ref/heads/{quote(branch_name, safe='/')}")
    except GitHubServiceError as error:
        if error.github_status_code != 404:
            raise
    else:
        raise GitHubServiceError(f"Branch '{branch_name}' already exists.", 409)

    try:
        source_ref = _request_json(
            f"{repository_url}/git/ref/heads/{quote(source_branch, safe='/')}"
        )
    except GitHubServiceError as error:
        if error.github_status_code == 404:
            raise GitHubServiceError(
                f"Source branch '{source_branch}' was not found.", 404
            ) from None
        raise

    if not isinstance(source_ref, dict) or not isinstance(source_ref.get("object"), dict):
        raise GitHubServiceError("GitHub returned invalid source branch information.", 502)
    source_sha = source_ref["object"].get("sha")
    if not isinstance(source_sha, str):
        raise GitHubServiceError("GitHub returned invalid source commit information.", 502)

    result = _request_json(
        f"{repository_url}/git/refs",
        method="POST",
        body={"ref": f"refs/heads/{branch_name}", "sha": source_sha},
    )
    if not isinstance(result, dict) or not isinstance(result.get("object"), dict):
        raise GitHubServiceError("GitHub returned invalid created branch information.", 502)
    created_ref = result.get("ref")
    return {
        "name": created_ref.removeprefix("refs/heads/")
        if isinstance(created_ref, str)
        else branch_name,
        "commit": result["object"].get("sha"),
        "url": result.get("url"),
        "html_url": result.get("html_url"),
    }

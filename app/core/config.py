"""Application settings loaded from environment variables and an optional .env file."""

from typing import Literal, Optional
from urllib.parse import urlsplit, urlunsplit

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration values used by the API application."""

    app_name: str = "App Platform API"
    app_version: str = "0.1.0"
    app_description: str = "A lightweight backend API for the App Platform."
    environment: Literal["development", "production"] = "development"
    allowed_origins: list[str] = ["http://localhost:4200", "http://127.0.0.1:4200"]
    github_token: str = ""
    github_owner: str = ""
    github_repository: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    database_url: Optional[str] = None
    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    jwt_expiration_minutes: int = 60
    super_admin_name: str = "Super Administrator"
    super_admin_email: str = ""
    super_admin_password: str = ""
    constix_app_id: str = "constrix"

    @field_validator("allowed_origins")
    @classmethod
    def include_localhost_aliases(cls, origins: list[str]) -> list[str]:
        normalized = list(dict.fromkeys(origin.strip().rstrip("/") for origin in origins if origin.strip()))
        for origin in tuple(normalized):
            parsed = urlsplit(origin)
            if parsed.scheme != "http" or parsed.hostname not in {"localhost", "127.0.0.1"}:
                continue
            alias_host = "127.0.0.1" if parsed.hostname == "localhost" else "localhost"
            netloc = parsed.netloc.replace(parsed.hostname, alias_host, 1)
            alias = urlunsplit((parsed.scheme, netloc, "", "", ""))
            if alias not in normalized:
                normalized.append(alias)
        return normalized

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()

"""Application settings loaded from environment variables and an optional .env file."""

from typing import Literal, Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration values used by the API application."""

    app_name: str = "App Platform API"
    app_version: str = "0.1.0"
    app_description: str = "A lightweight backend API for the App Platform."
    environment: Literal["development", "production"] = "development"
    allowed_origins: list[str] = ["http://localhost:4200"]
    github_token: str = ""
    github_owner: str = ""
    github_repository: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    database_url: Optional[str] = None
    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    jwt_expiration_minutes: int = 60
    admin_name: str = "Administrator"
    admin_email: str = ""
    admin_password: str = ""
    super_admin_name: str = "Super Administrator"
    super_admin_email: str = ""
    super_admin_password: str = ""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()

"""Application settings loaded from environment variables and an optional .env file."""

from typing import Literal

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

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


settings = Settings()

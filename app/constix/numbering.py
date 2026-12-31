"""Read safe record-number prefixes from the registered Constix app config."""

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import AppConfig, Application

_PREFIX_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,15}")


def get_number_prefix(db: Session, setting_name: str, default: str) -> str:
    """Return a configured prefix or a built-in fallback when config is absent/invalid."""
    config = db.scalar(
        select(AppConfig.config)
        .join(Application, Application.id == AppConfig.application_id)
        .where(Application.app_id == settings.constix_app_id)
    )
    numbering = config.get("numbering") if isinstance(config, dict) else None
    prefix = numbering.get(setting_name) if isinstance(numbering, dict) else None
    if not isinstance(prefix, str):
        return default
    prefix = prefix.strip()
    if not _PREFIX_PATTERN.fullmatch(prefix):
        return default
    return prefix.upper()

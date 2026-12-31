"""Read safe record-number prefixes from the registered Constix app config."""

import re

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import AppConfig, Application
from app.constix.models import ConstixNumberSequence

_PREFIX_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,15}")
NUMBER_SERIES = ("PROJECT", "SALES_RECEIPT", "PURCHASE", "PAYMENT")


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


def initialize_tenant_number_sequences(db: Session, tenant_id: int) -> None:
    """Create the four counters in the same transaction as a new tenant."""
    db.add_all(
        ConstixNumberSequence(tenant_id=tenant_id, series=series, next_number=1)
        for series in NUMBER_SERIES
    )


def allocate_tenant_number(db: Session, tenant_id: int, series: str) -> int:
    """Atomically reserve a tenant-local number in the caller's transaction.

    Updating the counter in the same transaction as the business record means a
    rolled-back create does not consume a number. The single UPDATE serializes
    concurrent callers on both PostgreSQL and SQLite.
    """
    if series not in NUMBER_SERIES:
        raise ValueError("Unknown Constix number series")
    allocated = db.scalar(
        update(ConstixNumberSequence)
        .where(
            ConstixNumberSequence.tenant_id == tenant_id,
            ConstixNumberSequence.series == series,
        )
        .values(next_number=ConstixNumberSequence.next_number + 1)
        .returning(ConstixNumberSequence.next_number - 1)
    )
    if allocated is None:
        raise RuntimeError(
            f"Constix number sequence {series} is not initialized for this tenant"
        )
    return int(allocated)


def generate_tenant_number(
    db: Session,
    tenant_id: int,
    series: str,
    setting_name: str,
    default_prefix: str,
) -> str:
    value = allocate_tenant_number(db, tenant_id, series)
    prefix = get_number_prefix(db, setting_name, default_prefix)
    return f"{prefix}-{value:08d}"

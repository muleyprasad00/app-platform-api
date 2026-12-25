"""Add launch URL to applications.

Revision ID: 20261226_0002
Revises: 20261225_0001
Create Date: 2026-12-26
"""

from alembic import op
import sqlalchemy as sa

revision = "20261226_0002"
down_revision = "20261225_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "applications",
        sa.Column("launch_url", sa.String(length=2048), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("applications", "launch_url")

"""Enforce a single Super Admin account.

Revision ID: 20261230_0005
Revises: 20261230_0004
Create Date: 2026-12-30
"""

from alembic import op
import sqlalchemy as sa

revision = "20261230_0005"
down_revision = "20261230_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "uq_users_single_super_admin",
        "users",
        ["role"],
        unique=True,
        postgresql_where=sa.text("role = 'super_admin'"),
        sqlite_where=sa.text("role = 'super_admin'"),
    )


def downgrade() -> None:
    op.drop_index("uq_users_single_super_admin", table_name="users")

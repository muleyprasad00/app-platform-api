"""Add per-user default application.

Revision ID: 20261226_0003
Revises: 20261226_0002
Create Date: 2026-12-26
"""

from alembic import op
import sqlalchemy as sa

revision = "20261226_0003"
down_revision = "20261226_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(sa.Column("default_application_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_users_default_application_id_applications",
            "applications",
            ["default_application_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint(
            "fk_users_default_application_id_applications",
            type_="foreignkey",
        )
        batch_op.drop_column("default_application_id")

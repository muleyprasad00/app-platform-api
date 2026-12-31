"""Create Constix attachments metadata table.

Revision ID: 20261231_0007
Revises: 20261231_0006
Create Date: 2026-12-31
"""

from alembic import op
import sqlalchemy as sa

revision = "20261231_0007"
down_revision = "20261231_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "constix_attachments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("constix_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("related_entity_type", sa.String(length=32), nullable=False),
        sa.Column("related_entity_id", sa.Integer(), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("file_type", sa.String(length=128), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False, unique=True),
        sa.Column("uploaded_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "related_entity_type IN ('EXPENSE', 'DAILY_PROGRESS', 'PROJECT')",
            name="ck_constix_attachments_entity_type",
        ),
        sa.CheckConstraint("file_size > 0", name="ck_constix_attachments_file_size_positive"),
    )
    op.create_index("ix_constix_attachments_customer_id", "constix_attachments", ["customer_id"])
    op.create_index("ix_constix_attachments_project_id", "constix_attachments", ["project_id"])
    op.create_index(
        "ix_constix_attachments_entity",
        "constix_attachments",
        ["customer_id", "related_entity_type", "related_entity_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_constix_attachments_entity", table_name="constix_attachments")
    op.drop_index("ix_constix_attachments_project_id", table_name="constix_attachments")
    op.drop_index("ix_constix_attachments_customer_id", table_name="constix_attachments")
    op.drop_table("constix_attachments")

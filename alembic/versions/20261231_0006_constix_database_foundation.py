"""Create Constix database foundation tables.

Revision ID: 20261231_0006
Revises: 20261230_0005
Create Date: 2026-12-31
"""

from alembic import op
import sqlalchemy as sa

revision = "20261231_0006"
down_revision = "20261230_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "constix_projects",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("project_code", sa.String(length=64), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("location", sa.String(length=500), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("expected_end_date", sa.Date(), nullable=True),
        sa.Column("actual_end_date", sa.Date(), nullable=True),
        sa.Column("estimated_budget", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="PLANNING"),
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("customer_id", "project_code", name="uq_constix_projects_customer_code"),
        sa.CheckConstraint(
            "status IN ('PLANNING', 'ACTIVE', 'ON_HOLD', 'COMPLETED', 'CANCELLED')",
            name="ck_constix_projects_status",
        ),
    )
    op.create_index("ix_constix_projects_customer_id", "constix_projects", ["customer_id"])
    op.create_index("ix_constix_projects_customer_status", "constix_projects", ["customer_id", "status"])

    op.create_table(
        "constix_project_members",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("constix_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("assigned_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("project_id", "user_id", name="uq_constix_project_members_project_user"),
    )
    op.create_index("ix_constix_project_members_project_id", "constix_project_members", ["project_id"])
    op.create_index("ix_constix_project_members_user_id", "constix_project_members", ["user_id"])

    op.create_table(
        "constix_expense_categories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("customer_id", "name", name="uq_constix_expense_categories_customer_name"),
    )
    op.create_index("ix_constix_expense_categories_customer_id", "constix_expense_categories", ["customer_id"])

    op.create_table(
        "constix_expenses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("constix_projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("category_id", sa.Integer(), sa.ForeignKey("constix_expense_categories.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("expense_date", sa.Date(), nullable=False),
        sa.Column("payment_mode", sa.String(length=32), nullable=False, server_default="CASH"),
        sa.Column("reference_number", sa.String(length=128), nullable=True),
        sa.Column("receipt_url", sa.String(length=2048), nullable=True),
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("amount > 0", name="ck_constix_expenses_amount_positive"),
        sa.CheckConstraint(
            "payment_mode IN ('CASH', 'UPI', 'BANK_TRANSFER', 'CHEQUE', 'OTHER')",
            name="ck_constix_expenses_payment_mode",
        ),
    )
    op.create_index("ix_constix_expenses_customer_id", "constix_expenses", ["customer_id"])
    op.create_index("ix_constix_expenses_project_id", "constix_expenses", ["project_id"])
    op.create_index("ix_constix_expenses_category_id", "constix_expenses", ["category_id"])
    op.create_index("ix_constix_expenses_expense_date", "constix_expenses", ["expense_date"])
    op.create_index(
        "ix_constix_expenses_customer_project_date",
        "constix_expenses",
        ["customer_id", "project_id", "expense_date"],
    )

    op.create_table(
        "constix_daily_progress",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("constix_projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("report_date", sa.Date(), nullable=False),
        sa.Column("workers_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("weather", sa.String(length=100), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("project_id", "report_date", name="uq_constix_daily_progress_project_date"),
        sa.CheckConstraint("workers_count >= 0", name="ck_constix_daily_progress_workers_non_negative"),
    )
    op.create_index("ix_constix_daily_progress_customer_id", "constix_daily_progress", ["customer_id"])
    op.create_index("ix_constix_daily_progress_project_id", "constix_daily_progress", ["project_id"])
    op.create_index("ix_constix_daily_progress_report_date", "constix_daily_progress", ["report_date"])
    op.create_index(
        "ix_constix_daily_progress_customer_project",
        "constix_daily_progress",
        ["customer_id", "project_id"],
    )

    op.create_table(
        "constix_progress_activities",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("progress_id", sa.Integer(), sa.ForeignKey("constix_daily_progress.id", ondelete="CASCADE"), nullable=False),
        sa.Column("activity_name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("completion_percentage", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="NOT_STARTED"),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "completion_percentage >= 0 AND completion_percentage <= 100",
            name="ck_constix_progress_activities_pct_range",
        ),
        sa.CheckConstraint(
            "status IN ('NOT_STARTED', 'IN_PROGRESS', 'COMPLETED', 'ON_HOLD')",
            name="ck_constix_progress_activities_status",
        ),
    )
    op.create_index("ix_constix_progress_activities_progress_id", "constix_progress_activities", ["progress_id"])


def downgrade() -> None:
    op.drop_index("ix_constix_progress_activities_progress_id", table_name="constix_progress_activities")
    op.drop_table("constix_progress_activities")

    op.drop_index("ix_constix_daily_progress_customer_project", table_name="constix_daily_progress")
    op.drop_index("ix_constix_daily_progress_report_date", table_name="constix_daily_progress")
    op.drop_index("ix_constix_daily_progress_project_id", table_name="constix_daily_progress")
    op.drop_index("ix_constix_daily_progress_customer_id", table_name="constix_daily_progress")
    op.drop_table("constix_daily_progress")

    op.drop_index("ix_constix_expenses_customer_project_date", table_name="constix_expenses")
    op.drop_index("ix_constix_expenses_expense_date", table_name="constix_expenses")
    op.drop_index("ix_constix_expenses_category_id", table_name="constix_expenses")
    op.drop_index("ix_constix_expenses_project_id", table_name="constix_expenses")
    op.drop_index("ix_constix_expenses_customer_id", table_name="constix_expenses")
    op.drop_table("constix_expenses")

    op.drop_index("ix_constix_expense_categories_customer_id", table_name="constix_expense_categories")
    op.drop_table("constix_expense_categories")

    op.drop_index("ix_constix_project_members_user_id", table_name="constix_project_members")
    op.drop_index("ix_constix_project_members_project_id", table_name="constix_project_members")
    op.drop_table("constix_project_members")

    op.drop_index("ix_constix_projects_customer_status", table_name="constix_projects")
    op.drop_index("ix_constix_projects_customer_id", table_name="constix_projects")
    op.drop_table("constix_projects")

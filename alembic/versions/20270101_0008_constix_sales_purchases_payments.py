"""Add simplified Constix sales, purchases, people, suppliers and payments.

Revision ID: 20270101_0008
Revises: 20261231_0007
Create Date: 2026-12-31
"""

from alembic import op
import sqlalchemy as sa


revision = "20270101_0008"
down_revision = "20261231_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "constix_suppliers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("mobile_number", sa.String(length=32), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("customer_id", "name", name="uq_constix_suppliers_customer_name"),
    )
    op.create_index("ix_constix_suppliers_customer_id", "constix_suppliers", ["customer_id"])
    op.create_index(
        "ix_constix_suppliers_customer_active", "constix_suppliers", ["customer_id", "is_active"]
    )

    op.create_table(
        "constix_people",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("person_type", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("mobile_number", sa.String(length=32), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("person_type IN ('WORKER', 'CONTRACTOR')", name="ck_constix_people_type"),
    )
    op.create_index("ix_constix_people_customer_id", "constix_people", ["customer_id"])
    op.create_index(
        "ix_constix_people_customer_type_active",
        "constix_people",
        ["customer_id", "person_type", "is_active"],
    )

    op.create_table(
        "constix_sales_receipts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("constix_projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("receipt_number", sa.String(length=32), nullable=False),
        sa.Column("customer_name", sa.String(length=255), nullable=True),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("payment_date", sa.Date(), nullable=False),
        sa.Column("payment_mode", sa.String(length=32), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("customer_id", "receipt_number", name="uq_constix_receipts_customer_number"),
        sa.CheckConstraint("amount > 0", name="ck_constix_receipts_amount_positive"),
        sa.CheckConstraint(
            "payment_mode IN ('CASH', 'UPI', 'BANK_TRANSFER', 'CHEQUE', 'OTHER')",
            name="ck_constix_receipts_payment_mode",
        ),
    )
    op.create_index("ix_constix_sales_receipts_customer_id", "constix_sales_receipts", ["customer_id"])
    op.create_index("ix_constix_sales_receipts_project_id", "constix_sales_receipts", ["project_id"])
    op.create_index("ix_constix_sales_receipts_payment_date", "constix_sales_receipts", ["payment_date"])
    op.create_index(
        "ix_constix_receipts_customer_project_date",
        "constix_sales_receipts",
        ["customer_id", "project_id", "payment_date"],
    )

    op.create_table(
        "constix_purchases",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("constix_projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("supplier_id", sa.Integer(), sa.ForeignKey("constix_suppliers.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("purchase_number", sa.String(length=32), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("purchase_date", sa.Date(), nullable=False),
        sa.Column("payment_status", sa.String(length=24), nullable=False, server_default="UNPAID"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("customer_id", "purchase_number", name="uq_constix_purchases_customer_number"),
        sa.CheckConstraint("amount > 0", name="ck_constix_purchases_amount_positive"),
        sa.CheckConstraint(
            "payment_status IN ('PAID', 'UNPAID', 'PARTIALLY_PAID')",
            name="ck_constix_purchases_payment_status",
        ),
    )
    op.create_index("ix_constix_purchases_customer_id", "constix_purchases", ["customer_id"])
    op.create_index("ix_constix_purchases_project_id", "constix_purchases", ["project_id"])
    op.create_index("ix_constix_purchases_supplier_id", "constix_purchases", ["supplier_id"])
    op.create_index("ix_constix_purchases_purchase_date", "constix_purchases", ["purchase_date"])
    op.create_index(
        "ix_constix_purchases_customer_project_date",
        "constix_purchases",
        ["customer_id", "project_id", "purchase_date"],
    )

    op.create_table(
        "constix_payments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("constix_projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("person_id", sa.Integer(), sa.ForeignKey("constix_people.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("payment_number", sa.String(length=32), nullable=False),
        sa.Column("payee_type", sa.String(length=16), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("payment_date", sa.Date(), nullable=False),
        sa.Column("payment_mode", sa.String(length=32), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("customer_id", "payment_number", name="uq_constix_payments_customer_number"),
        sa.CheckConstraint("amount > 0", name="ck_constix_payments_amount_positive"),
        sa.CheckConstraint("payee_type IN ('WORKER', 'CONTRACTOR')", name="ck_constix_payments_payee_type"),
        sa.CheckConstraint(
            "payment_mode IN ('CASH', 'UPI', 'BANK_TRANSFER', 'CHEQUE', 'OTHER')",
            name="ck_constix_payments_payment_mode",
        ),
    )
    op.create_index("ix_constix_payments_customer_id", "constix_payments", ["customer_id"])
    op.create_index("ix_constix_payments_project_id", "constix_payments", ["project_id"])
    op.create_index("ix_constix_payments_person_id", "constix_payments", ["person_id"])
    op.create_index("ix_constix_payments_payment_date", "constix_payments", ["payment_date"])
    op.create_index(
        "ix_constix_payments_customer_project_date",
        "constix_payments",
        ["customer_id", "project_id", "payment_date"],
    )
    op.create_index(
        "ix_constix_payments_customer_person_date",
        "constix_payments",
        ["customer_id", "person_id", "payment_date"],
    )


def downgrade() -> None:
    op.drop_index("ix_constix_payments_customer_person_date", table_name="constix_payments")
    op.drop_index("ix_constix_payments_customer_project_date", table_name="constix_payments")
    op.drop_index("ix_constix_payments_payment_date", table_name="constix_payments")
    op.drop_index("ix_constix_payments_person_id", table_name="constix_payments")
    op.drop_index("ix_constix_payments_project_id", table_name="constix_payments")
    op.drop_index("ix_constix_payments_customer_id", table_name="constix_payments")
    op.drop_table("constix_payments")

    op.drop_index("ix_constix_purchases_customer_project_date", table_name="constix_purchases")
    op.drop_index("ix_constix_purchases_purchase_date", table_name="constix_purchases")
    op.drop_index("ix_constix_purchases_supplier_id", table_name="constix_purchases")
    op.drop_index("ix_constix_purchases_project_id", table_name="constix_purchases")
    op.drop_index("ix_constix_purchases_customer_id", table_name="constix_purchases")
    op.drop_table("constix_purchases")

    op.drop_index("ix_constix_receipts_customer_project_date", table_name="constix_sales_receipts")
    op.drop_index("ix_constix_sales_receipts_payment_date", table_name="constix_sales_receipts")
    op.drop_index("ix_constix_sales_receipts_project_id", table_name="constix_sales_receipts")
    op.drop_index("ix_constix_sales_receipts_customer_id", table_name="constix_sales_receipts")
    op.drop_table("constix_sales_receipts")

    op.drop_index("ix_constix_people_customer_type_active", table_name="constix_people")
    op.drop_index("ix_constix_people_customer_id", table_name="constix_people")
    op.drop_table("constix_people")

    op.drop_index("ix_constix_suppliers_customer_active", table_name="constix_suppliers")
    op.drop_index("ix_constix_suppliers_customer_id", table_name="constix_suppliers")
    op.drop_table("constix_suppliers")


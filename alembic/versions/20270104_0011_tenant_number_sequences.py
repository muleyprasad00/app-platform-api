"""Allocate project and transaction numbers independently per tenant.

Revision ID: 20270104_0011
Revises: 20270103_0010
Create Date: 2027-01-04
"""

import re

from alembic import op
import sqlalchemy as sa

revision = "20270104_0011"
down_revision = "20270103_0010"
branch_labels = None
depends_on = None

SERIES_COLUMNS = {
    "PROJECT": ("constix_projects", "project_code"),
    "SALES_RECEIPT": ("constix_sales_receipts", "receipt_number"),
    "PURCHASE": ("constix_purchases", "purchase_number"),
    "PAYMENT": ("constix_payments", "payment_number"),
}


def upgrade() -> None:
    op.create_table(
        "constix_number_sequences",
        sa.Column(
            "tenant_id",
            sa.Integer(),
            sa.ForeignKey("constix_tenants.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("series", sa.String(length=32), primary_key=True),
        sa.Column("next_number", sa.Integer(), nullable=False, server_default="1"),
        sa.CheckConstraint(
            "series IN ('PROJECT', 'SALES_RECEIPT', 'PURCHASE', 'PAYMENT')",
            name="ck_constix_number_sequences_series",
        ),
        sa.CheckConstraint("next_number > 0", name="ck_constix_number_sequences_positive"),
    )
    op.create_index(
        "ix_constix_number_sequences_tenant", "constix_number_sequences", ["tenant_id"]
    )

    bind = op.get_bind()
    tenant_ids = list(bind.execute(sa.text("SELECT id FROM constix_tenants")).scalars())
    counters: dict[tuple[int, str], int] = {
        (tenant_id, series): 1 for tenant_id in tenant_ids for series in SERIES_COLUMNS
    }
    for series, (table_name, column_name) in SERIES_COLUMNS.items():
        rows = bind.execute(
            sa.text(f"SELECT tenant_id, {column_name} FROM {table_name}")
        ).all()
        for tenant_id, number in rows:
            match = re.search(r"(\d+)$", number or "")
            if match:
                key = (tenant_id, series)
                counters[key] = max(counters.get(key, 1), int(match.group(1)) + 1)

    sequence_table = sa.table(
        "constix_number_sequences",
        sa.column("tenant_id", sa.Integer()),
        sa.column("series", sa.String(length=32)),
        sa.column("next_number", sa.Integer()),
    )
    if counters:
        op.bulk_insert(
            sequence_table,
            [
                {"tenant_id": tenant_id, "series": series, "next_number": next_number}
                for (tenant_id, series), next_number in sorted(counters.items())
            ],
        )

    unique_changes = (
        (
            "constix_projects",
            "uq_constix_projects_customer_code",
            "uq_constix_projects_tenant_code",
            "project_code",
        ),
        (
            "constix_sales_receipts",
            "uq_constix_receipts_customer_number",
            "uq_constix_receipts_tenant_number",
            "receipt_number",
        ),
        (
            "constix_purchases",
            "uq_constix_purchases_customer_number",
            "uq_constix_purchases_tenant_number",
            "purchase_number",
        ),
        (
            "constix_payments",
            "uq_constix_payments_customer_number",
            "uq_constix_payments_tenant_number",
            "payment_number",
        ),
    )
    for table_name, old_name, new_name, number_column in unique_changes:
        with op.batch_alter_table(table_name) as batch:
            batch.drop_constraint(old_name, type_="unique")
            batch.create_unique_constraint(new_name, ["tenant_id", number_column])


def downgrade() -> None:
    unique_changes = (
        (
            "constix_projects",
            "uq_constix_projects_tenant_code",
            "uq_constix_projects_customer_code",
            "project_code",
        ),
        (
            "constix_sales_receipts",
            "uq_constix_receipts_tenant_number",
            "uq_constix_receipts_customer_number",
            "receipt_number",
        ),
        (
            "constix_purchases",
            "uq_constix_purchases_tenant_number",
            "uq_constix_purchases_customer_number",
            "purchase_number",
        ),
        (
            "constix_payments",
            "uq_constix_payments_tenant_number",
            "uq_constix_payments_customer_number",
            "payment_number",
        ),
    )
    for table_name, old_name, new_name, number_column in unique_changes:
        with op.batch_alter_table(table_name) as batch:
            batch.drop_constraint(old_name, type_="unique")
            batch.create_unique_constraint(new_name, ["customer_id", number_column])

    op.drop_index("ix_constix_number_sequences_tenant", table_name="constix_number_sequences")
    op.drop_table("constix_number_sequences")

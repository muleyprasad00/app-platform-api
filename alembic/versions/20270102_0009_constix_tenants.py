"""Add explicit Constix tenants and user memberships.

Revision ID: 20270102_0009
Revises: 20270101_0008
Create Date: 2027-01-02
"""

from alembic import op
import sqlalchemy as sa

revision = "20270102_0009"
down_revision = "20270101_0008"
branch_labels = None
depends_on = None


CONSTIX_CUSTOMER_TABLES = (
    "constix_projects",
    "constix_expense_categories",
    "constix_expenses",
    "constix_daily_progress",
    "constix_attachments",
    "constix_suppliers",
    "constix_people",
    "constix_sales_receipts",
    "constix_purchases",
    "constix_payments",
)


def _validate_existing_customer_owners(bind: sa.Connection) -> None:
    for table_name in CONSTIX_CUSTOMER_TABLES:
        invalid = bind.execute(
            sa.text(
                f"""SELECT records.customer_id
                    FROM {table_name} AS records
                    LEFT JOIN users AS owners ON owners.id = records.customer_id
                    WHERE owners.id IS NULL OR owners.role <> 'admin'
                    LIMIT 1"""
            )
        ).first()
        if invalid is not None:
            raise RuntimeError(
                f"Cannot safely assign existing {table_name} data to a Constix tenant: "
                f"customer_id {invalid[0]} does not identify an Admin. "
                "Resolve this ownership explicitly, then rerun the migration."
            )


def upgrade() -> None:
    bind = op.get_bind()
    _validate_existing_customer_owners(bind)

    op.create_table(
        "constix_tenants",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "owner_admin_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("owner_admin_id", name="uq_constix_tenants_owner_admin"),
        sa.UniqueConstraint("id", "owner_admin_id", name="uq_constix_tenants_id_owner_admin"),
    )
    op.create_index("ix_constix_tenants_is_active", "constix_tenants", ["is_active"])

    op.create_table(
        "constix_tenant_members",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Integer(),
            sa.ForeignKey("constix_tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("user_id", name="uq_constix_tenant_members_user"),
        sa.UniqueConstraint("tenant_id", "user_id", name="uq_constix_tenant_members_tenant_user"),
    )
    op.create_index(
        "ix_constix_tenant_members_tenant", "constix_tenant_members", ["tenant_id"]
    )

    bind.execute(
        sa.text(
            """INSERT INTO constix_tenants (owner_admin_id, name, is_active)
               SELECT id, name, TRUE FROM users WHERE role = 'admin'"""
        )
    )
    bind.execute(
        sa.text(
            """INSERT INTO constix_tenant_members (tenant_id, user_id)
               SELECT tenants.id, admins.id
               FROM constix_tenants AS tenants
               JOIN users AS admins ON admins.id = tenants.owner_admin_id"""
        )
    )
    bind.execute(
        sa.text(
            """INSERT INTO constix_tenant_members (tenant_id, user_id)
               SELECT tenants.id, members.id
               FROM users AS members
               JOIN constix_tenants AS tenants ON tenants.owner_admin_id = members.created_by
               WHERE members.role = 'user'"""
        )
    )


def downgrade() -> None:
    op.drop_index("ix_constix_tenant_members_tenant", table_name="constix_tenant_members")
    op.drop_table("constix_tenant_members")
    op.drop_index("ix_constix_tenants_is_active", table_name="constix_tenants")
    op.drop_table("constix_tenants")

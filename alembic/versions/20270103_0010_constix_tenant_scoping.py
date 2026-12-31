"""Backfill tenant IDs and enforce tenant-consistent Constix relationships.

Revision ID: 20270103_0010
Revises: 20270102_0009
Create Date: 2027-01-03
"""

from alembic import op
import sqlalchemy as sa

revision = "20270103_0010"
down_revision = "20270102_0009"
branch_labels = None
depends_on = None

TENANT_TABLES = (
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


def _add_tenant_column(table_name: str) -> None:
    with op.batch_alter_table(table_name) as batch:
        batch.add_column(sa.Column("tenant_id", sa.Integer(), nullable=True))


def _finish_tenant_column(table_name: str) -> None:
    with op.batch_alter_table(table_name) as batch:
        batch.alter_column("tenant_id", existing_type=sa.Integer(), nullable=False)
        batch.create_foreign_key(
            f"fk_{table_name}_tenant_id_constix_tenants",
            "constix_tenants",
            ["tenant_id"],
            ["id"],
            ondelete="RESTRICT",
        )
    op.create_index(f"ix_{table_name}_tenant_id", table_name, ["tenant_id"])


def _add_unique_tenant_identity(table_name: str) -> None:
    with op.batch_alter_table(table_name) as batch:
        batch.create_unique_constraint(
            f"uq_{table_name}_tenant_id_id", ["tenant_id", "id"]
        )


def _add_composite_fk(
    table_name: str,
    constraint_name: str,
    local_columns: list[str],
    remote_table: str,
    remote_columns: list[str],
) -> None:
    with op.batch_alter_table(table_name) as batch:
        batch.create_foreign_key(
            constraint_name,
            remote_table,
            local_columns,
            remote_columns,
            ondelete="RESTRICT",
        )


def _assert_no_cross_tenant_relationships(bind: sa.Connection) -> None:
    checks = (
        ("constix_expenses", "project_id", "constix_projects", "Expense project"),
        ("constix_expenses", "category_id", "constix_expense_categories", "Expense category"),
        ("constix_daily_progress", "project_id", "constix_projects", "Progress project"),
        ("constix_attachments", "project_id", "constix_projects", "Attachment project"),
        ("constix_sales_receipts", "project_id", "constix_projects", "Receipt project"),
        ("constix_purchases", "project_id", "constix_projects", "Purchase project"),
        ("constix_purchases", "supplier_id", "constix_suppliers", "Purchase supplier"),
        ("constix_payments", "project_id", "constix_projects", "Payment project"),
        ("constix_payments", "person_id", "constix_people", "Payment person"),
    )
    for child, child_column, parent, label in checks:
        invalid = bind.execute(
            sa.text(
                f"""SELECT child.id
                    FROM {child} AS child
                    LEFT JOIN {parent} AS parent ON parent.id = child.{child_column}
                    WHERE child.{child_column} IS NOT NULL
                      AND (parent.id IS NULL OR child.tenant_id <> parent.tenant_id)
                    LIMIT 1"""
            )
        ).first()
        if invalid is not None:
            raise RuntimeError(
                f"Cannot enforce tenant isolation: {label} on record {invalid[0]} "
                "points to a missing or differently-owned record. Resolve ownership "
                "explicitly, then rerun the migration."
            )

    invalid_member = bind.execute(
        sa.text(
            """SELECT project_members.id
               FROM constix_project_members AS project_members
               LEFT JOIN constix_tenant_members AS members
                 ON members.tenant_id = project_members.tenant_id
                AND members.user_id = project_members.user_id
               WHERE members.id IS NULL LIMIT 1"""
        )
    ).first()
    if invalid_member is not None:
        raise RuntimeError(
            f"Cannot enforce tenant isolation: project member {invalid_member[0]} "
            "does not belong to its project's tenant. Resolve ownership explicitly, "
            "then rerun the migration."
        )

    invalid_attachment = bind.execute(
        sa.text(
            """SELECT attachments.id
               FROM constix_attachments AS attachments
               WHERE (attachments.related_entity_type = 'PROJECT'
                      AND attachments.related_entity_id <> attachments.project_id)
                  OR (attachments.related_entity_type = 'EXPENSE' AND NOT EXISTS (
                      SELECT 1 FROM constix_expenses AS expenses
                      WHERE expenses.id = attachments.related_entity_id
                        AND expenses.tenant_id = attachments.tenant_id
                        AND expenses.project_id = attachments.project_id
                  ))
                  OR (attachments.related_entity_type = 'DAILY_PROGRESS' AND NOT EXISTS (
                      SELECT 1 FROM constix_daily_progress AS progress
                      WHERE progress.id = attachments.related_entity_id
                        AND progress.tenant_id = attachments.tenant_id
                        AND progress.project_id = attachments.project_id
                  ))
               LIMIT 1"""
        )
    ).first()
    if invalid_attachment is not None:
        raise RuntimeError(
            f"Cannot enforce tenant isolation: attachment {invalid_attachment[0]} points "
            "to a missing or differently-owned record. Resolve ownership explicitly, "
            "then rerun the migration."
        )


def upgrade() -> None:
    tenant_unique_constraints = {
        item["name"]
        for item in sa.inspect(op.get_bind()).get_unique_constraints("constix_tenants")
    }
    if "uq_constix_tenants_id_owner_admin" not in tenant_unique_constraints:
        with op.batch_alter_table("constix_tenants") as batch:
            batch.create_unique_constraint(
                "uq_constix_tenants_id_owner_admin", ["id", "owner_admin_id"]
            )
    tenant_member_unique_constraints = {
        item["name"]
        for item in sa.inspect(op.get_bind()).get_unique_constraints(
            "constix_tenant_members"
        )
    }
    if "uq_constix_tenant_members_tenant_user" not in tenant_member_unique_constraints:
        with op.batch_alter_table("constix_tenant_members") as batch:
            batch.create_unique_constraint(
                "uq_constix_tenant_members_tenant_user", ["tenant_id", "user_id"]
            )

    for table_name in TENANT_TABLES:
        _add_tenant_column(table_name)

    bind = op.get_bind()
    for table_name in TENANT_TABLES:
        bind.execute(
            sa.text(
                f"""UPDATE {table_name}
                    SET tenant_id = (
                        SELECT tenants.id
                        FROM constix_tenants AS tenants
                        WHERE tenants.owner_admin_id = {table_name}.customer_id
                    )"""
            )
        )

    with op.batch_alter_table("constix_project_members") as batch:
        batch.add_column(sa.Column("tenant_id", sa.Integer(), nullable=True))
    bind.execute(
        sa.text(
            """UPDATE constix_project_members
               SET tenant_id = (
                   SELECT projects.tenant_id FROM constix_projects AS projects
                   WHERE projects.id = constix_project_members.project_id
               )"""
        )
    )

    missing_tenant = bind.execute(
        sa.text(
            """SELECT id FROM constix_projects
               WHERE tenant_id IS NULL LIMIT 1"""
        )
    ).first()
    if missing_tenant is not None:
        raise RuntimeError(
            f"Project {missing_tenant[0]} has no unambiguous tenant owner; migration stopped."
        )
    for table_name in TENANT_TABLES:
        missing_tenant = bind.execute(
            sa.text(f"SELECT id FROM {table_name} WHERE tenant_id IS NULL LIMIT 1")
        ).first()
        if missing_tenant is not None:
            raise RuntimeError(
                f"Record {missing_tenant[0]} in {table_name} has no unambiguous tenant owner; "
                "migration stopped."
            )

    with op.batch_alter_table("constix_project_members") as batch:
        batch.alter_column("tenant_id", existing_type=sa.Integer(), nullable=False)
        batch.create_foreign_key(
            "fk_constix_project_members_tenant_id_constix_tenants",
            "constix_tenants",
            ["tenant_id"],
            ["id"],
            ondelete="RESTRICT",
        )
    op.create_index(
        "ix_constix_project_members_tenant_id", "constix_project_members", ["tenant_id"]
    )

    for table_name in TENANT_TABLES:
        _finish_tenant_column(table_name)
    for table_name in (
        "constix_projects",
        "constix_expense_categories",
        "constix_suppliers",
        "constix_people",
    ):
        _add_unique_tenant_identity(table_name)

    _assert_no_cross_tenant_relationships(bind)

    constraints = (
        ("constix_projects", "fk_constix_projects_tenant_owner", ["tenant_id", "customer_id"], "constix_tenants", ["id", "owner_admin_id"]),
        ("constix_expense_categories", "fk_constix_expense_categories_tenant_owner", ["tenant_id", "customer_id"], "constix_tenants", ["id", "owner_admin_id"]),
        ("constix_expenses", "fk_constix_expenses_tenant_owner", ["tenant_id", "customer_id"], "constix_tenants", ["id", "owner_admin_id"]),
        ("constix_daily_progress", "fk_constix_progress_tenant_owner", ["tenant_id", "customer_id"], "constix_tenants", ["id", "owner_admin_id"]),
        ("constix_attachments", "fk_constix_attachments_tenant_owner", ["tenant_id", "customer_id"], "constix_tenants", ["id", "owner_admin_id"]),
        ("constix_suppliers", "fk_constix_suppliers_tenant_owner", ["tenant_id", "customer_id"], "constix_tenants", ["id", "owner_admin_id"]),
        ("constix_people", "fk_constix_people_tenant_owner", ["tenant_id", "customer_id"], "constix_tenants", ["id", "owner_admin_id"]),
        ("constix_sales_receipts", "fk_constix_receipts_tenant_owner", ["tenant_id", "customer_id"], "constix_tenants", ["id", "owner_admin_id"]),
        ("constix_purchases", "fk_constix_purchases_tenant_owner", ["tenant_id", "customer_id"], "constix_tenants", ["id", "owner_admin_id"]),
        ("constix_payments", "fk_constix_payments_tenant_owner", ["tenant_id", "customer_id"], "constix_tenants", ["id", "owner_admin_id"]),
        ("constix_project_members", "fk_constix_project_members_tenant_project", ["tenant_id", "project_id"], "constix_projects", ["tenant_id", "id"]),
        ("constix_project_members", "fk_constix_project_members_tenant_member", ["tenant_id", "user_id"], "constix_tenant_members", ["tenant_id", "user_id"]),
        ("constix_expenses", "fk_constix_expenses_tenant_project", ["tenant_id", "project_id"], "constix_projects", ["tenant_id", "id"]),
        ("constix_expenses", "fk_constix_expenses_tenant_category", ["tenant_id", "category_id"], "constix_expense_categories", ["tenant_id", "id"]),
        ("constix_daily_progress", "fk_constix_progress_tenant_project", ["tenant_id", "project_id"], "constix_projects", ["tenant_id", "id"]),
        ("constix_attachments", "fk_constix_attachments_tenant_project", ["tenant_id", "project_id"], "constix_projects", ["tenant_id", "id"]),
        ("constix_sales_receipts", "fk_constix_receipts_tenant_project", ["tenant_id", "project_id"], "constix_projects", ["tenant_id", "id"]),
        ("constix_purchases", "fk_constix_purchases_tenant_project", ["tenant_id", "project_id"], "constix_projects", ["tenant_id", "id"]),
        ("constix_purchases", "fk_constix_purchases_tenant_supplier", ["tenant_id", "supplier_id"], "constix_suppliers", ["tenant_id", "id"]),
        ("constix_payments", "fk_constix_payments_tenant_project", ["tenant_id", "project_id"], "constix_projects", ["tenant_id", "id"]),
        ("constix_payments", "fk_constix_payments_tenant_person", ["tenant_id", "person_id"], "constix_people", ["tenant_id", "id"]),
    )
    for table_name, name, local_columns, remote_table, remote_columns in constraints:
        _add_composite_fk(table_name, name, local_columns, remote_table, remote_columns)


def downgrade() -> None:
    constraints = (
        ("constix_projects", "fk_constix_projects_tenant_owner"),
        ("constix_expense_categories", "fk_constix_expense_categories_tenant_owner"),
        ("constix_expenses", "fk_constix_expenses_tenant_owner"),
        ("constix_daily_progress", "fk_constix_progress_tenant_owner"),
        ("constix_attachments", "fk_constix_attachments_tenant_owner"),
        ("constix_suppliers", "fk_constix_suppliers_tenant_owner"),
        ("constix_people", "fk_constix_people_tenant_owner"),
        ("constix_sales_receipts", "fk_constix_receipts_tenant_owner"),
        ("constix_purchases", "fk_constix_purchases_tenant_owner"),
        ("constix_payments", "fk_constix_payments_tenant_owner"),
        ("constix_project_members", "fk_constix_project_members_tenant_project"),
        ("constix_project_members", "fk_constix_project_members_tenant_member"),
        ("constix_expenses", "fk_constix_expenses_tenant_project"),
        ("constix_expenses", "fk_constix_expenses_tenant_category"),
        ("constix_daily_progress", "fk_constix_progress_tenant_project"),
        ("constix_attachments", "fk_constix_attachments_tenant_project"),
        ("constix_sales_receipts", "fk_constix_receipts_tenant_project"),
        ("constix_purchases", "fk_constix_purchases_tenant_project"),
        ("constix_purchases", "fk_constix_purchases_tenant_supplier"),
        ("constix_payments", "fk_constix_payments_tenant_project"),
        ("constix_payments", "fk_constix_payments_tenant_person"),
    )
    for table_name, constraint_name in constraints:
        with op.batch_alter_table(table_name) as batch:
            batch.drop_constraint(constraint_name, type_="foreignkey")

    for table_name in TENANT_TABLES:
        op.drop_index(f"ix_{table_name}_tenant_id", table_name=table_name)
        with op.batch_alter_table(table_name) as batch:
            batch.drop_constraint(
                f"fk_{table_name}_tenant_id_constix_tenants", type_="foreignkey"
            )
            if table_name in {
                "constix_projects",
                "constix_expense_categories",
                "constix_suppliers",
                "constix_people",
            }:
                batch.drop_constraint(f"uq_{table_name}_tenant_id_id", type_="unique")
            batch.drop_column("tenant_id")
    op.drop_index("ix_constix_project_members_tenant_id", table_name="constix_project_members")
    with op.batch_alter_table("constix_project_members") as batch:
        batch.drop_constraint(
            "fk_constix_project_members_tenant_id_constix_tenants", type_="foreignkey"
        )
        batch.drop_column("tenant_id")

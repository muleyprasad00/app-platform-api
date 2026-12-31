"""SQLAlchemy models for the Constix construction management module."""

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models import Base


class ProjectStatus(str, Enum):
    PLANNING = "PLANNING"
    ACTIVE = "ACTIVE"
    ON_HOLD = "ON_HOLD"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class PaymentMode(str, Enum):
    CASH = "CASH"
    UPI = "UPI"
    BANK_TRANSFER = "BANK_TRANSFER"
    CHEQUE = "CHEQUE"
    OTHER = "OTHER"


class PersonType(str, Enum):
    WORKER = "WORKER"
    CONTRACTOR = "CONTRACTOR"


class PurchasePaymentStatus(str, Enum):
    PAID = "PAID"
    UNPAID = "UNPAID"
    PARTIALLY_PAID = "PARTIALLY_PAID"


class ActivityStatus(str, Enum):
    NOT_STARTED = "NOT_STARTED"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    ON_HOLD = "ON_HOLD"


class AttachmentEntityType(str, Enum):
    EXPENSE = "EXPENSE"
    DAILY_PROGRESS = "DAILY_PROGRESS"
    PROJECT = "PROJECT"


DEFAULT_EXPENSE_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("TRANSPORT", "Delivery, freight, and vehicle transport charges"),
    ("ELECTRICITY", "Site electricity and power expenses"),
    ("WATER", "Site water supply and tanker charges"),
    ("FUEL", "Fuel for transport and site equipment"),
    ("MISCELLANEOUS", "Other project expenses not recorded as purchases or payments"),
)


class Project(Base):
    __tablename__ = "constix_projects"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_code", name="uq_constix_projects_tenant_code"),
        UniqueConstraint("tenant_id", "id", name="uq_constix_projects_tenant_id_id"),
        CheckConstraint(
            "status IN ('PLANNING', 'ACTIVE', 'ON_HOLD', 'COMPLETED', 'CANCELLED')",
            name="ck_constix_projects_status",
        ),
        Index("ix_constix_projects_customer_status", "customer_id", "status"),
        Index("ix_constix_projects_tenant_status", "tenant_id", "status"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["constix_tenants.id", "constix_tenants.owner_admin_id"],
            name="fk_constix_projects_tenant_owner",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("constix_tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    project_code: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    location: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    start_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    expected_end_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    actual_end_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    estimated_budget: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=ProjectStatus.PLANNING.value
    )
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    members: Mapped[list["ProjectMember"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    expenses: Mapped[list["Expense"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", overlaps="expenses"
    )
    daily_progress_reports: Mapped[list["DailyProgress"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    sales_receipts: Mapped[list["SalesReceipt"]] = relationship(back_populates="project")
    purchases: Mapped[list["Purchase"]] = relationship(
        back_populates="project", overlaps="purchases"
    )
    payments: Mapped[list["Payment"]] = relationship(
        back_populates="project", overlaps="payments"
    )


class ProjectMember(Base):
    __tablename__ = "constix_project_members"
    __table_args__ = (
        UniqueConstraint("project_id", "user_id", name="uq_constix_project_members_project_user"),
        ForeignKeyConstraint(
            ["tenant_id", "project_id"],
            ["constix_projects.tenant_id", "constix_projects.id"],
            name="fk_constix_project_members_tenant_project",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "user_id"],
            ["constix_tenant_members.tenant_id", "constix_tenant_members.user_id"],
            name="fk_constix_project_members_tenant_member",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        Integer, nullable=False, index=True
    )
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    assigned_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    project: Mapped[Project] = relationship(back_populates="members")


class ExpenseCategory(Base):
    __tablename__ = "constix_expense_categories"
    __table_args__ = (
        UniqueConstraint("customer_id", "name", name="uq_constix_expense_categories_customer_name"),
        UniqueConstraint("tenant_id", "id", name="uq_constix_expense_categories_tenant_id_id"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["constix_tenants.id", "constix_tenants.owner_admin_id"],
            name="fk_constix_expense_categories_tenant_owner",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("constix_tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    expenses: Mapped[list["Expense"]] = relationship(
        back_populates="category", overlaps="expenses,project"
    )


class Expense(Base):
    __tablename__ = "constix_expenses"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_constix_expenses_amount_positive"),
        CheckConstraint(
            "payment_mode IN ('CASH', 'UPI', 'BANK_TRANSFER', 'CHEQUE', 'OTHER')",
            name="ck_constix_expenses_payment_mode",
        ),
        Index("ix_constix_expenses_customer_project_date", "customer_id", "project_id", "expense_date"),
        Index("ix_constix_expenses_tenant_project_date", "tenant_id", "project_id", "expense_date"),
        ForeignKeyConstraint(
            ["tenant_id", "project_id"],
            ["constix_projects.tenant_id", "constix_projects.id"],
            name="fk_constix_expenses_tenant_project",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "category_id"],
            ["constix_expense_categories.tenant_id", "constix_expense_categories.id"],
            name="fk_constix_expenses_tenant_category",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["constix_tenants.id", "constix_tenants.owner_admin_id"],
            name="fk_constix_expenses_tenant_owner",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("constix_tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    project_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    category_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    expense_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    payment_mode: Mapped[str] = mapped_column(
        String(32), nullable=False, default=PaymentMode.CASH.value
    )
    reference_number: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    receipt_url: Mapped[Optional[str]] = mapped_column(String(2048), nullable=True)
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    project: Mapped[Project] = relationship(back_populates="expenses", overlaps="expenses")
    category: Mapped[ExpenseCategory] = relationship(
        back_populates="expenses", overlaps="project,expenses"
    )

    @property
    def project_code(self) -> Optional[str]:
        return self.project.project_code if self.project else None

    @property
    def project_name(self) -> Optional[str]:
        return self.project.name if self.project else None

    @property
    def category_name(self) -> Optional[str]:
        return self.category.name if self.category else None

    @property
    def project_name(self) -> Optional[str]:
        return self.project.name if self.project else None

    @property
    def project_code(self) -> Optional[str]:
        return self.project.project_code if self.project else None


class DailyProgress(Base):
    __tablename__ = "constix_daily_progress"
    __table_args__ = (
        UniqueConstraint("project_id", "report_date", name="uq_constix_daily_progress_project_date"),
        CheckConstraint("workers_count >= 0", name="ck_constix_daily_progress_workers_non_negative"),
        Index("ix_constix_daily_progress_customer_project", "customer_id", "project_id"),
        Index("ix_constix_daily_progress_tenant_project", "tenant_id", "project_id"),
        ForeignKeyConstraint(
            ["tenant_id", "project_id"],
            ["constix_projects.tenant_id", "constix_projects.id"],
            name="fk_constix_progress_tenant_project",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["constix_tenants.id", "constix_tenants.owner_admin_id"],
            name="fk_constix_progress_tenant_owner",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("constix_tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    project_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    report_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    workers_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    weather: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    project: Mapped[Project] = relationship(back_populates="daily_progress_reports")
    activities: Mapped[list["ProgressActivity"]] = relationship(
        back_populates="progress", cascade="all, delete-orphan"
    )

    @property
    def project_name(self) -> Optional[str]:
        return self.project.name if self.project else None

    @property
    def project_code(self) -> Optional[str]:
        return self.project.project_code if self.project else None


class ProgressActivity(Base):
    __tablename__ = "constix_progress_activities"
    __table_args__ = (
        CheckConstraint(
            "completion_percentage >= 0 AND completion_percentage <= 100",
            name="ck_constix_progress_activities_pct_range",
        ),
        CheckConstraint(
            "status IN ('NOT_STARTED', 'IN_PROGRESS', 'COMPLETED', 'ON_HOLD')",
            name="ck_constix_progress_activities_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    progress_id: Mapped[int] = mapped_column(
        ForeignKey("constix_daily_progress.id", ondelete="CASCADE"), nullable=False, index=True
    )
    activity_name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    completion_percentage: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=ActivityStatus.NOT_STARTED.value
    )
    remarks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    progress: Mapped[DailyProgress] = relationship(back_populates="activities")


class Attachment(Base):
    __tablename__ = "constix_attachments"
    __table_args__ = (
        CheckConstraint(
            "related_entity_type IN ('EXPENSE', 'DAILY_PROGRESS', 'PROJECT')",
            name="ck_constix_attachments_entity_type",
        ),
        CheckConstraint("file_size > 0", name="ck_constix_attachments_file_size_positive"),
        Index(
            "ix_constix_attachments_entity",
            "customer_id",
            "related_entity_type",
            "related_entity_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "project_id"],
            ["constix_projects.tenant_id", "constix_projects.id"],
            name="fk_constix_attachments_tenant_project",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["constix_tenants.id", "constix_tenants.owner_admin_id"],
            name="fk_constix_attachments_tenant_owner",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("constix_tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    project_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    related_entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    related_entity_id: Mapped[int] = mapped_column(Integer, nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_type: Mapped[str] = mapped_column(String(128), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False, unique=True)
    uploaded_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Supplier(Base):
    __tablename__ = "constix_suppliers"
    __table_args__ = (
        UniqueConstraint("customer_id", "name", name="uq_constix_suppliers_customer_name"),
        UniqueConstraint("tenant_id", "id", name="uq_constix_suppliers_tenant_id_id"),
        Index("ix_constix_suppliers_customer_active", "customer_id", "is_active"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["constix_tenants.id", "constix_tenants.owner_admin_id"],
            name="fk_constix_suppliers_tenant_owner",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("constix_tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    mobile_number: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    purchases: Mapped[list["Purchase"]] = relationship(
        back_populates="supplier", overlaps="purchases,project"
    )


class Person(Base):
    __tablename__ = "constix_people"
    __table_args__ = (
        CheckConstraint("person_type IN ('WORKER', 'CONTRACTOR')", name="ck_constix_people_type"),
        UniqueConstraint("tenant_id", "id", name="uq_constix_people_tenant_id_id"),
        Index("ix_constix_people_customer_type_active", "customer_id", "person_type", "is_active"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["constix_tenants.id", "constix_tenants.owner_admin_id"],
            name="fk_constix_people_tenant_owner",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("constix_tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    person_type: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    mobile_number: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    payments: Mapped[list["Payment"]] = relationship(
        back_populates="person", overlaps="payments,project"
    )


class SalesReceipt(Base):
    __tablename__ = "constix_sales_receipts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "receipt_number", name="uq_constix_receipts_tenant_number"),
        CheckConstraint("amount > 0", name="ck_constix_receipts_amount_positive"),
        CheckConstraint(
            "payment_mode IN ('CASH', 'UPI', 'BANK_TRANSFER', 'CHEQUE', 'OTHER')",
            name="ck_constix_receipts_payment_mode",
        ),
        Index("ix_constix_receipts_customer_project_date", "customer_id", "project_id", "payment_date"),
        Index("ix_constix_receipts_tenant_project_date", "tenant_id", "project_id", "payment_date"),
        ForeignKeyConstraint(
            ["tenant_id", "project_id"],
            ["constix_projects.tenant_id", "constix_projects.id"],
            name="fk_constix_receipts_tenant_project",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["constix_tenants.id", "constix_tenants.owner_admin_id"],
            name="fk_constix_receipts_tenant_owner",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("constix_tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    project_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    receipt_number: Mapped[str] = mapped_column(String(32), nullable=False)
    customer_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    payment_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    payment_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    project: Mapped[Project] = relationship(back_populates="sales_receipts")

    @property
    def project_name(self) -> Optional[str]:
        return self.project.name if self.project else None


class Purchase(Base):
    __tablename__ = "constix_purchases"
    __table_args__ = (
        UniqueConstraint("tenant_id", "purchase_number", name="uq_constix_purchases_tenant_number"),
        CheckConstraint("amount > 0", name="ck_constix_purchases_amount_positive"),
        CheckConstraint(
            "payment_status IN ('PAID', 'UNPAID', 'PARTIALLY_PAID')",
            name="ck_constix_purchases_payment_status",
        ),
        Index("ix_constix_purchases_customer_project_date", "customer_id", "project_id", "purchase_date"),
        Index("ix_constix_purchases_tenant_project_date", "tenant_id", "project_id", "purchase_date"),
        ForeignKeyConstraint(
            ["tenant_id", "project_id"],
            ["constix_projects.tenant_id", "constix_projects.id"],
            name="fk_constix_purchases_tenant_project",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "supplier_id"],
            ["constix_suppliers.tenant_id", "constix_suppliers.id"],
            name="fk_constix_purchases_tenant_supplier",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["constix_tenants.id", "constix_tenants.owner_admin_id"],
            name="fk_constix_purchases_tenant_owner",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("constix_tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    project_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    supplier_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    purchase_number: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    purchase_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    payment_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=PurchasePaymentStatus.UNPAID.value
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    project: Mapped[Project] = relationship(back_populates="purchases", overlaps="purchases")
    supplier: Mapped[Optional[Supplier]] = relationship(
        back_populates="purchases", overlaps="project,purchases"
    )

    @property
    def project_name(self) -> Optional[str]:
        return self.project.name if self.project else None

    @property
    def supplier_name(self) -> Optional[str]:
        return self.supplier.name if self.supplier else None


class Payment(Base):
    __tablename__ = "constix_payments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "payment_number", name="uq_constix_payments_tenant_number"),
        CheckConstraint("amount > 0", name="ck_constix_payments_amount_positive"),
        CheckConstraint(
            "payee_type IN ('WORKER', 'CONTRACTOR')", name="ck_constix_payments_payee_type"
        ),
        CheckConstraint(
            "payment_mode IN ('CASH', 'UPI', 'BANK_TRANSFER', 'CHEQUE', 'OTHER')",
            name="ck_constix_payments_payment_mode",
        ),
        Index("ix_constix_payments_customer_project_date", "customer_id", "project_id", "payment_date"),
        Index("ix_constix_payments_customer_person_date", "customer_id", "person_id", "payment_date"),
        Index("ix_constix_payments_tenant_project_date", "tenant_id", "project_id", "payment_date"),
        Index("ix_constix_payments_tenant_person_date", "tenant_id", "person_id", "payment_date"),
        ForeignKeyConstraint(
            ["tenant_id", "project_id"],
            ["constix_projects.tenant_id", "constix_projects.id"],
            name="fk_constix_payments_tenant_project",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "person_id"],
            ["constix_people.tenant_id", "constix_people.id"],
            name="fk_constix_payments_tenant_person",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["constix_tenants.id", "constix_tenants.owner_admin_id"],
            name="fk_constix_payments_tenant_owner",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("constix_tenants.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    project_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    person_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    payment_number: Mapped[str] = mapped_column(String(32), nullable=False)
    payee_type: Mapped[str] = mapped_column(String(16), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    payment_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    payment_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    project: Mapped[Project] = relationship(back_populates="payments", overlaps="payments")
    person: Mapped[Person] = relationship(
        back_populates="payments", overlaps="project,payments"
    )

    @property
    def project_name(self) -> Optional[str]:
        return self.project.name if self.project else None

    @property
    def person_name(self) -> Optional[str]:
        return self.person.name if self.person else None


class ConstixNumberSequence(Base):
    """Transactional numbering counters, independent for each tenant and series."""

    __tablename__ = "constix_number_sequences"
    __table_args__ = (
        CheckConstraint(
            "series IN ('PROJECT', 'SALES_RECEIPT', 'PURCHASE', 'PAYMENT')",
            name="ck_constix_number_sequences_series",
        ),
        CheckConstraint("next_number > 0", name="ck_constix_number_sequences_positive"),
        Index("ix_constix_number_sequences_tenant", "tenant_id"),
    )

    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("constix_tenants.id", ondelete="CASCADE"), primary_key=True
    )
    series: Mapped[str] = mapped_column(String(32), primary_key=True)
    next_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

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
    ("MATERIAL", "Construction materials such as cement, steel, sand, bricks"),
    ("LABOUR", "Daily wages and contractor labour costs"),
    ("TRANSPORT", "Delivery, freight, and vehicle transport charges"),
    ("EQUIPMENT", "Machinery rental, tools, and equipment maintenance"),
    ("ELECTRICITY", "Site electricity and power expenses"),
    ("WATER", "Site water supply and tanker charges"),
    ("OTHER", "Miscellaneous project expenses"),
)


class Project(Base):
    __tablename__ = "constix_projects"
    __table_args__ = (
        UniqueConstraint("customer_id", "project_code", name="uq_constix_projects_customer_code"),
        CheckConstraint(
            "status IN ('PLANNING', 'ACTIVE', 'ON_HOLD', 'COMPLETED', 'CANCELLED')",
            name="ck_constix_projects_status",
        ),
        Index("ix_constix_projects_customer_status", "customer_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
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
        back_populates="project", cascade="all, delete-orphan"
    )
    daily_progress_reports: Mapped[list["DailyProgress"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class ProjectMember(Base):
    __tablename__ = "constix_project_members"
    __table_args__ = (
        UniqueConstraint("project_id", "user_id", name="uq_constix_project_members_project_user"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("constix_projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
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
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    expenses: Mapped[list["Expense"]] = relationship(back_populates="category")


class Expense(Base):
    __tablename__ = "constix_expenses"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_constix_expenses_amount_positive"),
        CheckConstraint(
            "payment_mode IN ('CASH', 'UPI', 'BANK_TRANSFER', 'CHEQUE', 'OTHER')",
            name="ck_constix_expenses_payment_mode",
        ),
        Index("ix_constix_expenses_customer_project_date", "customer_id", "project_id", "expense_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    project_id: Mapped[int] = mapped_column(
        ForeignKey("constix_projects.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    category_id: Mapped[int] = mapped_column(
        ForeignKey("constix_expense_categories.id", ondelete="RESTRICT"), nullable=False, index=True
    )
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

    project: Mapped[Project] = relationship(back_populates="expenses")
    category: Mapped[ExpenseCategory] = relationship(back_populates="expenses")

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
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    project_id: Mapped[int] = mapped_column(
        ForeignKey("constix_projects.id", ondelete="RESTRICT"), nullable=False, index=True
    )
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
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    project_id: Mapped[int] = mapped_column(
        ForeignKey("constix_projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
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

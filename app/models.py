from datetime import datetime
from enum import Enum
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, synonym, validates


class Base(DeclarativeBase):
    pass


class UserRole(str, Enum):
    SUPER_ADMIN = "super_admin"
    ADMIN = "admin"
    USER = "user"


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "role IN ('super_admin', 'admin', 'user')",
            name="ck_users_role",
        ),
        Index(
            "uq_users_single_super_admin",
            "role",
            unique=True,
            postgresql_where=text("role = 'super_admin'"),
            sqlite_where=text("role = 'super_admin'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    hashed_password = synonym("password_hash")
    role: Mapped[str] = mapped_column(String(32), nullable=False, default=UserRole.USER.value)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    default_application_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("applications.id", ondelete="SET NULL"), nullable=True
    )

    creator: Mapped[Optional["User"]] = relationship(
        "User", remote_side="User.id", foreign_keys=[created_by], back_populates="created_users"
    )
    created_users: Mapped[list["User"]] = relationship(
        "User", foreign_keys=[created_by], back_populates="creator"
    )
    applications: Mapped[list["Application"]] = relationship(
        "Application", secondary="user_app_assignments", back_populates="users"
    )
    constix_membership: Mapped[Optional["ConstixTenantMember"]] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )

    @validates("role")
    def validate_role(self, _key: str, value: str | UserRole) -> str:
        try:
            return UserRole(value.lower() if isinstance(value, str) else value).value
        except ValueError:
            raise ValueError("Role must be SUPER_ADMIN, ADMIN, or USER") from None


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (
        UniqueConstraint("app_id", name="uq_applications_app_id"),
        Index(
            "uq_applications_single_default",
            "is_default",
            unique=True,
            postgresql_where=text("is_default = true"),
            sqlite_where=text("is_default = 1"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    app_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    launch_url: Mapped[Optional[str]] = mapped_column(String(2048), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    users: Mapped[list[User]] = relationship(
        "User", secondary="user_app_assignments", back_populates="applications"
    )
    config: Mapped["AppConfig | None"] = relationship(
        back_populates="application", uselist=False, cascade="all, delete-orphan"
    )


class UserAppAssignment(Base):
    __tablename__ = "user_app_assignments"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    application_id: Mapped[int] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"), primary_key=True
    )


class AppConfig(Base):
    __tablename__ = "app_configs"

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    config: Mapped[dict] = mapped_column(JSONB().with_variant(JSON(), "sqlite"), nullable=False, default=dict)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_at: Mapped[DateTime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    application: Mapped[Application] = relationship(back_populates="config")


class ConstixTenant(Base):
    """A company workspace in Constix, owned by one platform Admin account."""

    __tablename__ = "constix_tenants"
    __table_args__ = (
        UniqueConstraint("owner_admin_id", name="uq_constix_tenants_owner_admin"),
        UniqueConstraint("id", "owner_admin_id", name="uq_constix_tenants_id_owner_admin"),
        Index("ix_constix_tenants_is_active", "is_active"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_admin_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    owner_admin: Mapped[User] = relationship(foreign_keys=[owner_admin_id])
    members: Mapped[list["ConstixTenantMember"]] = relationship(
        back_populates="tenant", cascade="all, delete-orphan"
    )


class ConstixTenantMember(Base):
    """Maps a platform identity to its single Constix company tenant."""

    __tablename__ = "constix_tenant_members"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_constix_tenant_members_user"),
        UniqueConstraint("tenant_id", "user_id", name="uq_constix_tenant_members_tenant_user"),
        Index("ix_constix_tenant_members_tenant", "tenant_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(
        ForeignKey("constix_tenants.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    tenant: Mapped[ConstixTenant] = relationship(back_populates="members")
    user: Mapped[User] = relationship(back_populates="constix_membership")

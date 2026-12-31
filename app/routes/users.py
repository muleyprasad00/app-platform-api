from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import hash_password, require_admin, require_super_admin
from app.constix.numbering import initialize_tenant_number_sequences
from app.database import get_db
from app.models import (
    Application,
    ConstixTenant,
    ConstixTenantMember,
    User,
    UserRole,
)
from app.routes.applications import can_access_application

router = APIRouter(prefix="/users", tags=["users"])


class UserCreate(BaseModel):
    model_config = {"extra": "forbid"}

    name: str = Field(min_length=1, max_length=255)
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8)
    role: str = UserRole.USER.value
    is_active: bool = True
    application_ids: list[int] = Field(default_factory=list)
    default_application_id: Optional[int] = None


class UserUpdate(BaseModel):
    model_config = {"extra": "forbid"}

    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    email: Optional[str] = Field(default=None, min_length=3, max_length=255)
    password: Optional[str] = Field(default=None, min_length=8)
    role: Optional[str] = None
    is_active: Optional[bool] = None
    application_ids: Optional[list[int]] = None
    default_application_id: Optional[int] = None


class UserResponse(BaseModel):
    id: int
    name: str
    email: str
    role: str
    is_active: bool
    created_by: Optional[int] = None
    created_at: datetime
    updated_at: datetime
    default_application_id: Optional[int] = None

    model_config = {"from_attributes": True}


class ApplicationSummary(BaseModel):
    id: int
    app_id: str
    name: str
    launch_url: Optional[str]
    is_active: bool
    is_default: bool

    model_config = {"from_attributes": True}


def validate_role(role: str) -> str:
    try:
        normalized = role.strip().lower()
        return UserRole(normalized).value
    except (AttributeError, ValueError):
        raise HTTPException(
            status_code=422,
            detail="Role must be SUPER_ADMIN, ADMIN, or USER",
        ) from None


def validate_assignments(db: Session, application_ids: list[int]) -> list[Application]:
    applications = list(db.scalars(select(Application).where(Application.id.in_(application_ids))).all())
    found = {item.id for item in applications}
    missing = set(application_ids) - found
    if missing:
        raise HTTPException(status_code=404, detail="One or more applications were not found")
    return applications


def validate_actor_assignments(
    db: Session,
    actor: User,
    applications: list[Application],
) -> None:
    if actor.role == UserRole.SUPER_ADMIN.value:
        return
    if any(not can_access_application(db, actor, application) for application in applications):
        raise HTTPException(
            status_code=403,
            detail="You cannot assign applications that are not available to your account",
        )


def inherited_applications(user: User) -> list[Application]:
    if user.role != UserRole.USER.value or user.creator is None:
        return []
    if user.creator.role != UserRole.ADMIN.value:
        return []
    return list(user.creator.applications)


def validate_default_application(
    db: Session,
    application_id: Optional[int],
    assigned_applications: list[Application],
) -> None:
    if application_id is None:
        return

    application = db.get(Application, application_id)
    if application is None or not application.is_active:
        raise HTTPException(status_code=404, detail="Default application was not found")
    if application.is_default or application in assigned_applications:
        return
    raise HTTPException(
        status_code=422,
        detail="The default application must be assigned to the user or be the platform default",
    )


def can_manage_user(actor: User, target: User) -> bool:
    if target.role == UserRole.SUPER_ADMIN.value:
        return False
    if actor.role == UserRole.SUPER_ADMIN.value:
        return target.role in {UserRole.ADMIN.value, UserRole.USER.value}
    return (
        actor.role == UserRole.ADMIN.value
        and target.role == UserRole.USER.value
        and target.created_by == actor.id
    )


def get_managed_user(db: Session, actor: User, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None or not can_manage_user(actor, user):
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    request: UserCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
) -> User:
    role = validate_role(request.role)
    if role == UserRole.SUPER_ADMIN.value:
        raise HTTPException(status_code=422, detail="A Super Admin cannot be created through this API")
    if current_user.role == UserRole.ADMIN.value and role != UserRole.USER.value:
        raise HTTPException(status_code=403, detail="Admins can create USER accounts only")

    email = request.email.strip().lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="Email already exists")
    applications = validate_assignments(db, request.application_ids)
    validate_actor_assignments(db, current_user, applications)
    default_applications = list(applications)
    if current_user.role == UserRole.ADMIN.value:
        default_applications.extend(current_user.applications)
    validate_default_application(db, request.default_application_id, default_applications)
    user = User(
        name=request.name,
        email=email,
        password_hash=hash_password(request.password),
        role=role,
        is_active=request.is_active,
        created_by=current_user.id,
        applications=applications,
        default_application_id=request.default_application_id,
    )
    db.add(user)
    db.flush()
    if role == UserRole.ADMIN.value:
        tenant = ConstixTenant(owner_admin_id=user.id, name=user.name, is_active=True)
        db.add(tenant)
        db.flush()
        db.add(ConstixTenantMember(tenant_id=tenant.id, user_id=user.id))
        initialize_tenant_number_sequences(db, tenant.id)
    elif current_user.role == UserRole.ADMIN.value:
        membership = db.scalar(
            select(ConstixTenantMember).where(ConstixTenantMember.user_id == current_user.id)
        )
        if membership is None:
            raise HTTPException(
                status_code=409,
                detail="The Admin account has no Constix tenant; tenant setup is required first",
            )
        db.add(ConstixTenantMember(tenant_id=membership.tenant_id, user_id=user.id))
    db.commit()
    db.refresh(user)
    return user


@router.get("", response_model=list[UserResponse])
def list_users(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
) -> list[User]:
    query = select(User).where(User.role.in_([UserRole.ADMIN.value, UserRole.USER.value]))
    if current_user.role == UserRole.ADMIN.value:
        query = query.where(
            User.role == UserRole.USER.value,
            User.created_by == current_user.id,
        )
    return list(db.scalars(query.order_by(User.name)))


@router.get("/{user_id}", response_model=UserResponse)
def get_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
) -> User:
    return get_managed_user(db, current_user, user_id)


@router.put("/{user_id}", response_model=UserResponse)
def update_user(
    user_id: int,
    request: UserUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
) -> User:
    user = get_managed_user(db, current_user, user_id)
    updates = request.model_dump(exclude_unset=True)
    if "role" in updates:
        role = validate_role(updates["role"])
        if role == UserRole.SUPER_ADMIN.value:
            raise HTTPException(status_code=422, detail="A Super Admin role cannot be assigned through this API")
        if current_user.role == UserRole.ADMIN.value and role != UserRole.USER.value:
            raise HTTPException(status_code=403, detail="Admins cannot change managed users to ADMIN")
        if role != user.role:
            raise HTTPException(
                status_code=409,
                detail="Changing a user's platform role requires an explicit tenant migration",
            )
        updates["role"] = role
    if "email" in updates:
        email = updates["email"].strip().lower()
        existing = db.scalar(select(User).where(User.email == email, User.id != user.id))
        if existing:
            raise HTTPException(status_code=409, detail="Email already exists")
        updates["email"] = email
    if "password" in updates:
        user.password_hash = hash_password(updates.pop("password"))
    application_ids = updates.pop("application_ids", None)
    has_default_application = "default_application_id" in updates
    default_application_id = updates.pop("default_application_id", None)
    applications = (
        validate_assignments(db, application_ids)
        if application_ids is not None
        else list(user.applications)
    )
    validate_actor_assignments(db, current_user, applications)
    default_applications = {
        application.id: application
        for application in [*applications, *inherited_applications(user)]
    }
    if (
        application_ids is not None
        and not has_default_application
        and user.default_application_id is not None
        and user.default_application_id not in default_applications
    ):
        existing_default = db.get(Application, user.default_application_id)
        if existing_default is None or not existing_default.is_default:
            user.default_application_id = None
    if has_default_application:
        validate_default_application(
            db,
            default_application_id,
            list(default_applications.values()),
        )
    for field, value in updates.items():
        setattr(user, field, value)
    if application_ids is not None:
        user.applications = applications
    if has_default_application:
        user.default_application_id = default_application_id
    db.commit()
    db.refresh(user)
    return user


@router.delete("/{user_id}", dependencies=[Depends(require_super_admin)], status_code=204)
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_super_admin),
) -> None:
    user = get_managed_user(db, current_user, user_id)
    if db.scalar(
        select(ConstixTenant.id).where(ConstixTenant.owner_admin_id == user.id)
    ) is not None:
        raise HTTPException(
            status_code=409,
            detail="An Admin who owns a Constix tenant cannot be deleted until the tenant is transferred or archived",
        )
    db.delete(user)
    db.commit()


@router.get("/{user_id}/applications", response_model=list[ApplicationSummary])
def get_user_applications(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
) -> list[Application]:
    user = get_managed_user(db, current_user, user_id)
    applications = {application.id: application for application in user.applications}
    applications.update(
        {application.id: application for application in inherited_applications(user)}
    )
    return sorted(applications.values(), key=lambda application: application.name)

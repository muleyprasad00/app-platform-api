from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth import hash_password, require_admin
from app.database import get_db
from app.models import Application, User, UserAppAssignment

router = APIRouter(prefix="/users", tags=["users"])


class UserCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8)
    role: str = "user"
    is_active: bool = True
    application_ids: list[int] = Field(default_factory=list)
    default_application_id: Optional[int] = None


class UserUpdate(BaseModel):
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


def validate_role(role: str) -> None:
    if role not in {"admin", "user"}:
        raise HTTPException(status_code=422, detail="Role must be 'admin' or 'user'")


def validate_assignments(db: Session, application_ids: list[int]) -> list[Application]:
    applications = list(db.scalars(select(Application).where(Application.id.in_(application_ids))).all())
    found = {item.id for item in applications}
    missing = set(application_ids) - found
    if missing:
        raise HTTPException(status_code=404, detail="One or more applications were not found")
    return applications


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


@router.post("", response_model=UserResponse, dependencies=[Depends(require_admin)], status_code=201)
def create_user(request: UserCreate, db: Session = Depends(get_db)) -> User:
    validate_role(request.role)
    email = request.email.strip().lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="Email already exists")
    applications = validate_assignments(db, request.application_ids)
    validate_default_application(db, request.default_application_id, applications)
    user = User(
        name=request.name,
        email=email,
        password_hash=hash_password(request.password),
        role=request.role,
        is_active=request.is_active,
        applications=applications,
        default_application_id=request.default_application_id,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.get("", response_model=list[UserResponse], dependencies=[Depends(require_admin)])
def list_users(db: Session = Depends(get_db)) -> list[User]:
    return list(db.scalars(select(User).order_by(User.name)))


@router.get("/{user_id}", response_model=UserResponse, dependencies=[Depends(require_admin)])
def get_user(user_id: int, db: Session = Depends(get_db)) -> User:
    user = db.scalar(select(User).where(User.id == user_id))
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.put("/{user_id}", response_model=UserResponse, dependencies=[Depends(require_admin)])
def update_user(user_id: int, request: UserUpdate, db: Session = Depends(get_db)) -> User:
    user = db.scalar(select(User).where(User.id == user_id))
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    updates = request.model_dump(exclude_unset=True)
    if "role" in updates:
        validate_role(updates["role"])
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
    if (
        application_ids is not None
        and not has_default_application
        and user.default_application_id is not None
        and user.default_application_id
        not in {application.id for application in applications}
    ):
        existing_default = db.get(Application, user.default_application_id)
        if existing_default is None or not existing_default.is_default:
            user.default_application_id = None
    if has_default_application:
        validate_default_application(db, default_application_id, applications)
    for field, value in updates.items():
        setattr(user, field, value)
    if application_ids is not None:
        user.applications = applications
    if has_default_application:
        user.default_application_id = default_application_id
    db.commit()
    db.refresh(user)
    return user


@router.delete("/{user_id}", dependencies=[Depends(require_admin)], status_code=204)
def delete_user(user_id: int, db: Session = Depends(get_db)) -> None:
    user = db.scalar(select(User).where(User.id == user_id))
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    db.delete(user)
    db.commit()


@router.get("/{user_id}/applications", response_model=list[ApplicationSummary], dependencies=[Depends(require_admin)])
def get_user_applications(user_id: int, db: Session = Depends(get_db)) -> list[Application]:
    user = db.scalar(select(User).where(User.id == user_id))
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return list(user.applications)

"""Pydantic schemas for Constix APIs."""

from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field

from app.constix.models import ActivityStatus, AttachmentEntityType, PaymentMode, ProjectStatus


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    project_code: str = Field(min_length=1, max_length=64)
    description: Optional[str] = None
    location: Optional[str] = Field(default=None, max_length=500)
    start_date: Optional[date] = None
    expected_end_date: Optional[date] = None
    actual_end_date: Optional[date] = None
    estimated_budget: Decimal = Field(default=Decimal("0.00"), ge=0)
    status: ProjectStatus = ProjectStatus.PLANNING


class ProjectUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    project_code: Optional[str] = Field(default=None, min_length=1, max_length=64)
    description: Optional[str] = None
    location: Optional[str] = Field(default=None, max_length=500)
    start_date: Optional[date] = None
    expected_end_date: Optional[date] = None
    actual_end_date: Optional[date] = None
    estimated_budget: Optional[Decimal] = Field(default=None, ge=0)
    status: Optional[ProjectStatus] = None


class ProjectStatusUpdate(BaseModel):
    status: ProjectStatus


class ProjectResponse(BaseModel):
    id: int
    customer_id: int
    name: str
    project_code: str
    description: Optional[str] = None
    location: Optional[str] = None
    start_date: Optional[date] = None
    expected_end_date: Optional[date] = None
    actual_end_date: Optional[date] = None
    estimated_budget: Decimal
    status: str
    is_archived: bool
    created_by: Optional[int] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ProjectMemberCreate(BaseModel):
    user_id: int


class ProjectMemberResponse(BaseModel):
    id: int
    project_id: int
    user_id: int
    assigned_by: Optional[int] = None
    created_at: datetime
    user_name: Optional[str] = None
    user_email: Optional[str] = None

    model_config = {"from_attributes": True}


class ExpenseCreate(BaseModel):
    project_id: int
    category_id: int
    amount: Decimal = Field(gt=0)
    description: Optional[str] = None
    expense_date: date
    payment_mode: PaymentMode = PaymentMode.CASH
    reference_number: Optional[str] = Field(default=None, max_length=128)
    receipt_url: Optional[str] = Field(default=None, max_length=2048)


class ExpenseUpdate(BaseModel):
    category_id: Optional[int] = None
    amount: Optional[Decimal] = Field(default=None, gt=0)
    description: Optional[str] = None
    expense_date: Optional[date] = None
    payment_mode: Optional[PaymentMode] = None
    reference_number: Optional[str] = Field(default=None, max_length=128)
    receipt_url: Optional[str] = Field(default=None, max_length=2048)


class ExpenseResponse(BaseModel):
    id: int
    customer_id: int
    project_id: int
    project_code: Optional[str] = None
    project_name: Optional[str] = None
    category_id: int
    category_name: Optional[str] = None
    amount: Decimal
    description: Optional[str] = None
    expense_date: date
    payment_mode: str
    reference_number: Optional[str] = None
    receipt_url: Optional[str] = None
    is_archived: bool
    created_by: Optional[int] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class PaginatedExpensesResponse(BaseModel):
    items: list[ExpenseResponse]
    total: int
    page: int
    page_size: int


class ExpenseCategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: Optional[str] = Field(default=None, max_length=500)


class ExpenseCategoryUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    description: Optional[str] = Field(default=None, max_length=500)


class ExpenseCategoryStatusUpdate(BaseModel):
    is_active: bool


class ExpenseCategoryResponse(BaseModel):
    id: int
    customer_id: int
    name: str
    description: Optional[str] = None
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class ProgressActivityInput(BaseModel):
    activity_name: str = Field(min_length=1, max_length=255)
    description: Optional[str] = None
    completion_percentage: int = Field(default=0, ge=0, le=100)
    status: ActivityStatus = ActivityStatus.NOT_STARTED
    remarks: Optional[str] = None


class ProgressActivityResponse(BaseModel):
    id: int
    progress_id: int
    activity_name: str
    description: Optional[str] = None
    completion_percentage: int
    status: str
    remarks: Optional[str] = None

    model_config = {"from_attributes": True}


class DailyProgressCreate(BaseModel):
    project_id: int
    report_date: date
    workers_count: int = Field(default=0, ge=0)
    weather: Optional[str] = Field(default=None, max_length=100)
    description: Optional[str] = None
    activities: list[ProgressActivityInput] = Field(default_factory=list)


class DailyProgressUpdate(BaseModel):
    workers_count: Optional[int] = Field(default=None, ge=0)
    weather: Optional[str] = Field(default=None, max_length=100)
    description: Optional[str] = None
    activities: Optional[list[ProgressActivityInput]] = None


class DailyProgressResponse(BaseModel):
    id: int
    customer_id: int
    project_id: int
    project_code: Optional[str] = None
    project_name: Optional[str] = None
    report_date: date
    workers_count: int
    weather: Optional[str] = None
    description: Optional[str] = None
    is_archived: bool
    created_by: Optional[int] = None
    created_at: datetime
    updated_at: datetime
    activities: list[ProgressActivityResponse] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class DashboardSummaryResponse(BaseModel):
    total_projects: int
    active_projects: int
    completed_projects: int
    total_budget: Decimal
    total_expenses: Decimal
    remaining_budget: Decimal


class CategoryExpenseBreakdown(BaseModel):
    category_id: int
    category_name: str
    total_amount: Decimal


class ProjectDashboardResponse(BaseModel):
    project: ProjectResponse
    estimated_budget: Decimal
    total_expenses: Decimal
    remaining_budget: Decimal
    expense_category_breakdown: list[CategoryExpenseBreakdown]
    latest_progress_report: Optional[DailyProgressResponse] = None
    recent_activities: list[ProgressActivityResponse] = Field(default_factory=list)


class ExpenseReportResponse(BaseModel):
    total_expenses: Decimal
    category_breakdown: list[CategoryExpenseBreakdown]


class AttachmentCreate(BaseModel):
    project_id: int
    related_entity_type: AttachmentEntityType
    related_entity_id: int
    file_name: str = Field(min_length=1, max_length=255)
    file_type: str = Field(min_length=1, max_length=128)
    file_size: int = Field(gt=0, le=10 * 1024 * 1024)


class AttachmentResponse(BaseModel):
    id: int
    customer_id: int
    project_id: int
    project_code: Optional[str] = None
    project_name: Optional[str] = None
    related_entity_type: str
    related_entity_id: int
    file_name: str
    file_type: str
    file_size: int
    storage_key: str
    uploaded_by: Optional[int] = None
    created_at: datetime

    model_config = {"from_attributes": True}

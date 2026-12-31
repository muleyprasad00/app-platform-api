"""Pydantic schemas for Constix APIs."""

from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.constix.models import (
    ActivityStatus,
    AttachmentEntityType,
    PaymentMode,
    PersonType,
    ProjectStatus,
    PurchasePaymentStatus,
)


class CustomerScopedRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ActiveStatusUpdate(CustomerScopedRequest):
    is_active: bool


class SupplierCreate(CustomerScopedRequest):
    name: str = Field(min_length=1, max_length=255)
    mobile_number: Optional[str] = Field(default=None, max_length=32)
    notes: Optional[str] = None


class SupplierUpdate(CustomerScopedRequest):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    mobile_number: Optional[str] = Field(default=None, max_length=32)
    notes: Optional[str] = None


class SupplierResponse(BaseModel):
    id: int
    customer_id: int
    name: str
    mobile_number: Optional[str] = None
    notes: Optional[str] = None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class PersonCreate(CustomerScopedRequest):
    person_type: PersonType
    name: str = Field(min_length=1, max_length=255)
    mobile_number: Optional[str] = Field(default=None, max_length=32)
    notes: Optional[str] = None


class PersonUpdate(CustomerScopedRequest):
    person_type: Optional[PersonType] = None
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    mobile_number: Optional[str] = Field(default=None, max_length=32)
    notes: Optional[str] = None


class PersonResponse(BaseModel):
    id: int
    customer_id: int
    person_type: str
    name: str
    mobile_number: Optional[str] = None
    notes: Optional[str] = None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class SalesReceiptCreate(CustomerScopedRequest):
    project_id: int = Field(gt=0)
    customer_name: Optional[str] = Field(default=None, max_length=255)
    amount: Decimal = Field(gt=0)
    payment_date: date
    payment_mode: PaymentMode
    notes: Optional[str] = None


class SalesReceiptUpdate(CustomerScopedRequest):
    project_id: Optional[int] = Field(default=None, gt=0)
    customer_name: Optional[str] = Field(default=None, max_length=255)
    amount: Optional[Decimal] = Field(default=None, gt=0)
    payment_date: Optional[date] = None
    payment_mode: Optional[PaymentMode] = None
    notes: Optional[str] = None


class SalesReceiptResponse(BaseModel):
    id: int
    customer_id: int
    project_id: int
    project_name: Optional[str] = None
    receipt_number: str
    customer_name: Optional[str] = None
    amount: Decimal
    payment_date: date
    payment_mode: str
    notes: Optional[str] = None
    created_by: Optional[int] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class PurchaseCreate(CustomerScopedRequest):
    project_id: int = Field(gt=0)
    supplier_id: Optional[int] = Field(default=None, gt=0)
    description: str = Field(min_length=1)
    amount: Decimal = Field(gt=0)
    purchase_date: date
    payment_status: PurchasePaymentStatus = PurchasePaymentStatus.UNPAID
    notes: Optional[str] = None


class PurchaseUpdate(CustomerScopedRequest):
    project_id: Optional[int] = Field(default=None, gt=0)
    supplier_id: Optional[int] = Field(default=None, gt=0)
    description: Optional[str] = Field(default=None, min_length=1)
    amount: Optional[Decimal] = Field(default=None, gt=0)
    purchase_date: Optional[date] = None
    payment_status: Optional[PurchasePaymentStatus] = None
    notes: Optional[str] = None


class PurchaseResponse(BaseModel):
    id: int
    customer_id: int
    project_id: int
    project_name: Optional[str] = None
    supplier_id: Optional[int] = None
    supplier_name: Optional[str] = None
    purchase_number: str
    description: str
    amount: Decimal
    purchase_date: date
    payment_status: str
    notes: Optional[str] = None
    created_by: Optional[int] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class PaymentCreate(CustomerScopedRequest):
    project_id: int = Field(gt=0)
    person_id: int = Field(gt=0)
    payee_type: PersonType
    amount: Decimal = Field(gt=0)
    payment_date: date
    payment_mode: PaymentMode
    notes: Optional[str] = None


class PaymentResponse(BaseModel):
    id: int
    customer_id: int
    project_id: int
    project_name: Optional[str] = None
    person_id: int
    person_name: Optional[str] = None
    payment_number: str
    payee_type: str
    amount: Decimal
    payment_date: date
    payment_mode: str
    notes: Optional[str] = None
    created_by: Optional[int] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=255)
    description: Optional[str] = None
    location: Optional[str] = Field(default=None, max_length=500)
    start_date: Optional[date] = None
    expected_end_date: Optional[date] = None
    actual_end_date: Optional[date] = None
    estimated_budget: Decimal = Field(default=Decimal("0.00"), ge=0)
    status: ProjectStatus = ProjectStatus.PLANNING


class ProjectUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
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

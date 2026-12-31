"""Simple customer-scoped sales, purchase, supplier, person and payment APIs."""

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.constix.dependencies import (
    ConstixContext,
    get_accessible_project,
    get_constix_context,
    require_constix_admin,
)
from app.constix.models import (
    Payment,
    Person,
    PersonType,
    ProjectMember,
    Purchase,
    PurchasePaymentStatus,
    SalesReceipt,
    Supplier,
)
from app.constix.numbering import generate_tenant_number
from app.constix.schemas import (
    ActiveStatusUpdate,
    PaymentCreate,
    PaymentResponse,
    PersonCreate,
    PersonResponse,
    PersonUpdate,
    PurchaseCreate,
    PurchaseResponse,
    PurchaseUpdate,
    SalesReceiptCreate,
    SalesReceiptResponse,
    SalesReceiptUpdate,
    SupplierCreate,
    SupplierResponse,
    SupplierUpdate,
)
from app.database import get_db
from app.models import UserRole

router = APIRouter(prefix="/api/v1", tags=["constix-commerce"])


def _validate_date_range(date_from: Optional[date], date_to: Optional[date]) -> None:
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="date_from must be on or before date_to",
        )


def _reject_null_updates(updates: dict, *fields: str) -> None:
    if any(field in updates and updates[field] is None for field in fields):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"{', '.join(fields)} cannot be null",
        )


def _get_supplier(db: Session, ctx: ConstixContext, supplier_id: int) -> Supplier:
    supplier = db.scalar(
        select(Supplier).where(
            Supplier.id == supplier_id,
            Supplier.tenant_id == ctx.tenant_id,
            Supplier.is_active.is_(True),
        )
    )
    if supplier is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active supplier not found")
    return supplier


def _get_person(
    db: Session,
    ctx: ConstixContext,
    person_id: int,
    *,
    require_active: bool = True,
) -> Person:
    query = select(Person).where(Person.id == person_id, Person.tenant_id == ctx.tenant_id)
    if require_active:
        query = query.where(Person.is_active.is_(True))
    person = db.scalar(query)
    if person is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Person not found")
    return person


def _get_receipt(db: Session, ctx: ConstixContext, receipt_id: int) -> SalesReceipt:
    receipt = db.scalar(
        select(SalesReceipt).where(
            SalesReceipt.id == receipt_id,
            SalesReceipt.tenant_id == ctx.tenant_id,
        )
    )
    if receipt is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sales receipt not found")
    get_accessible_project(db, ctx, receipt.project_id)
    return receipt


def _get_purchase(db: Session, ctx: ConstixContext, purchase_id: int) -> Purchase:
    purchase = db.scalar(
        select(Purchase).where(
            Purchase.id == purchase_id,
            Purchase.tenant_id == ctx.tenant_id,
        )
    )
    if purchase is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Purchase not found")
    get_accessible_project(db, ctx, purchase.project_id)
    return purchase


def _get_payment(db: Session, ctx: ConstixContext, payment_id: int) -> Payment:
    payment = db.scalar(
        select(Payment).where(
            Payment.id == payment_id,
            Payment.tenant_id == ctx.tenant_id,
        )
    )
    if payment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found")
    get_accessible_project(db, ctx, payment.project_id)
    return payment


@router.get("/suppliers/", response_model=list[SupplierResponse])
def list_suppliers(
    include_inactive: bool = Query(default=False),
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(get_constix_context),
) -> list[Supplier]:
    query = select(Supplier).where(Supplier.tenant_id == ctx.tenant_id)
    if not include_inactive or ctx.user.role == UserRole.USER.value:
        query = query.where(Supplier.is_active.is_(True))
    return list(db.scalars(query.order_by(Supplier.name)))


@router.post("/suppliers/", response_model=SupplierResponse, status_code=status.HTTP_201_CREATED)
def create_supplier(
    request: SupplierCreate,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> Supplier:
    name = request.name.strip()
    existing = db.scalar(
        select(Supplier.id).where(
            Supplier.tenant_id == ctx.tenant_id,
            func.lower(Supplier.name) == name.lower(),
        )
    )
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Supplier already exists")
    supplier = Supplier(
        customer_id=ctx.customer_id,
        tenant_id=ctx.tenant_id,
        name=name,
        mobile_number=request.mobile_number,
        notes=request.notes,
        is_active=True,
    )
    db.add(supplier)
    db.commit()
    db.refresh(supplier)
    return supplier


@router.put("/suppliers/{supplier_id}", response_model=SupplierResponse)
def update_supplier(
    supplier_id: int,
    request: SupplierUpdate,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> Supplier:
    supplier = db.scalar(
        select(Supplier).where(
            Supplier.id == supplier_id,
            Supplier.tenant_id == ctx.tenant_id,
        )
    )
    if supplier is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Supplier not found")
    updates = request.model_dump(exclude_unset=True)
    _reject_null_updates(updates, "name")
    if "name" in updates and updates["name"] is not None:
        name = updates["name"].strip()
        duplicate = db.scalar(
            select(Supplier.id).where(
                Supplier.tenant_id == ctx.tenant_id,
                Supplier.id != supplier.id,
                func.lower(Supplier.name) == name.lower(),
            )
        )
        if duplicate is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Supplier already exists")
        updates["name"] = name
    for field, value in updates.items():
        setattr(supplier, field, value)
    db.commit()
    db.refresh(supplier)
    return supplier


@router.patch("/suppliers/{supplier_id}/status", response_model=SupplierResponse)
def update_supplier_status(
    supplier_id: int,
    request: ActiveStatusUpdate,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> Supplier:
    supplier = db.scalar(
        select(Supplier).where(
            Supplier.id == supplier_id,
            Supplier.tenant_id == ctx.tenant_id,
        )
    )
    if supplier is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Supplier not found")
    supplier.is_active = request.is_active
    db.commit()
    db.refresh(supplier)
    return supplier


@router.get("/people/", response_model=list[PersonResponse])
def list_people(
    person_type: Optional[PersonType] = Query(default=None),
    include_inactive: bool = Query(default=False),
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(get_constix_context),
) -> list[Person]:
    query = select(Person).where(Person.tenant_id == ctx.tenant_id)
    if person_type is not None:
        query = query.where(Person.person_type == person_type.value)
    if not include_inactive or ctx.user.role == UserRole.USER.value:
        query = query.where(Person.is_active.is_(True))
    return list(db.scalars(query.order_by(Person.name)))


@router.post("/people/", response_model=PersonResponse, status_code=status.HTTP_201_CREATED)
def create_person(
    request: PersonCreate,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> Person:
    person = Person(
        customer_id=ctx.customer_id,
        tenant_id=ctx.tenant_id,
        person_type=request.person_type.value,
        name=request.name.strip(),
        mobile_number=request.mobile_number,
        notes=request.notes,
        is_active=True,
    )
    db.add(person)
    db.commit()
    db.refresh(person)
    return person


@router.put("/people/{person_id}", response_model=PersonResponse)
def update_person(
    person_id: int,
    request: PersonUpdate,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> Person:
    person = db.scalar(
        select(Person).where(Person.id == person_id, Person.tenant_id == ctx.tenant_id)
    )
    if person is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Person not found")
    updates = request.model_dump(exclude_unset=True)
    _reject_null_updates(updates, "name", "person_type")
    if "name" in updates and updates["name"] is not None:
        updates["name"] = updates["name"].strip()
    if "person_type" in updates and updates["person_type"] is not None:
        updates["person_type"] = updates["person_type"].value
    for field, value in updates.items():
        setattr(person, field, value)
    db.commit()
    db.refresh(person)
    return person


@router.patch("/people/{person_id}/status", response_model=PersonResponse)
def update_person_status(
    person_id: int,
    request: ActiveStatusUpdate,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> Person:
    person = db.scalar(
        select(Person).where(Person.id == person_id, Person.tenant_id == ctx.tenant_id)
    )
    if person is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Person not found")
    person.is_active = request.is_active
    db.commit()
    db.refresh(person)
    return person


@router.get("/sales-receipts/", response_model=list[SalesReceiptResponse])
def list_sales_receipts(
    project_id: Optional[int] = Query(default=None, gt=0),
    date_from: Optional[date] = Query(default=None),
    date_to: Optional[date] = Query(default=None),
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(get_constix_context),
) -> list[SalesReceipt]:
    _validate_date_range(date_from, date_to)
    query = select(SalesReceipt).where(SalesReceipt.tenant_id == ctx.tenant_id)
    if ctx.user.role == UserRole.USER.value:
        query = query.join(ProjectMember, ProjectMember.project_id == SalesReceipt.project_id).where(
            ProjectMember.user_id == ctx.user.id,
            ProjectMember.tenant_id == ctx.tenant_id,
        )
    if project_id is not None:
        query = query.where(SalesReceipt.project_id == project_id)
    if date_from is not None:
        query = query.where(SalesReceipt.payment_date >= date_from)
    if date_to is not None:
        query = query.where(SalesReceipt.payment_date <= date_to)
    return list(db.scalars(query.order_by(SalesReceipt.payment_date.desc(), SalesReceipt.id.desc())))


@router.get("/sales-receipts/{receipt_id}", response_model=SalesReceiptResponse)
def get_sales_receipt(
    receipt_id: int,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(get_constix_context),
) -> SalesReceipt:
    return _get_receipt(db, ctx, receipt_id)


@router.post("/sales-receipts/", response_model=SalesReceiptResponse, status_code=status.HTTP_201_CREATED)
def create_sales_receipt(
    request: SalesReceiptCreate,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> SalesReceipt:
    project = get_accessible_project(db, ctx, request.project_id)
    receipt = SalesReceipt(
        customer_id=ctx.customer_id,
        tenant_id=ctx.tenant_id,
        project_id=project.id,
        receipt_number=generate_tenant_number(
            db, ctx.tenant_id, "SALES_RECEIPT", "salesReceiptPrefix", "RCPT"
        ),
        customer_name=request.customer_name.strip() if request.customer_name else None,
        amount=request.amount,
        payment_date=request.payment_date,
        payment_mode=request.payment_mode.value,
        notes=request.notes,
        created_by=ctx.user.id,
    )
    db.add(receipt)
    db.commit()
    db.refresh(receipt)
    return receipt


@router.put("/sales-receipts/{receipt_id}", response_model=SalesReceiptResponse)
def update_sales_receipt(
    receipt_id: int,
    request: SalesReceiptUpdate,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> SalesReceipt:
    receipt = _get_receipt(db, ctx, receipt_id)
    updates = request.model_dump(exclude_unset=True)
    _reject_null_updates(updates, "project_id", "amount", "payment_date", "payment_mode")
    if "project_id" in updates:
        get_accessible_project(db, ctx, updates["project_id"])
    if "customer_name" in updates and updates["customer_name"] is not None:
        updates["customer_name"] = updates["customer_name"].strip()
    if "payment_mode" in updates and updates["payment_mode"] is not None:
        updates["payment_mode"] = updates["payment_mode"].value
    for field, value in updates.items():
        setattr(receipt, field, value)
    db.commit()
    db.refresh(receipt)
    return receipt


@router.get("/purchases/", response_model=list[PurchaseResponse])
def list_purchases(
    project_id: Optional[int] = Query(default=None, gt=0),
    supplier_id: Optional[int] = Query(default=None, gt=0),
    date_from: Optional[date] = Query(default=None),
    date_to: Optional[date] = Query(default=None),
    payment_status: Optional[PurchasePaymentStatus] = Query(default=None),
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(get_constix_context),
) -> list[Purchase]:
    _validate_date_range(date_from, date_to)
    query = select(Purchase).where(Purchase.tenant_id == ctx.tenant_id)
    if ctx.user.role == UserRole.USER.value:
        query = query.join(ProjectMember, ProjectMember.project_id == Purchase.project_id).where(
            ProjectMember.user_id == ctx.user.id,
            ProjectMember.tenant_id == ctx.tenant_id,
        )
    if project_id is not None:
        query = query.where(Purchase.project_id == project_id)
    if supplier_id is not None:
        query = query.where(Purchase.supplier_id == supplier_id)
    if date_from is not None:
        query = query.where(Purchase.purchase_date >= date_from)
    if date_to is not None:
        query = query.where(Purchase.purchase_date <= date_to)
    if payment_status is not None:
        query = query.where(Purchase.payment_status == payment_status.value)
    return list(db.scalars(query.order_by(Purchase.purchase_date.desc(), Purchase.id.desc())))


@router.get("/purchases/{purchase_id}", response_model=PurchaseResponse)
def get_purchase(
    purchase_id: int,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(get_constix_context),
) -> Purchase:
    return _get_purchase(db, ctx, purchase_id)


@router.post("/purchases/", response_model=PurchaseResponse, status_code=status.HTTP_201_CREATED)
def create_purchase(
    request: PurchaseCreate,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> Purchase:
    project = get_accessible_project(db, ctx, request.project_id)
    if request.supplier_id is not None:
        _get_supplier(db, ctx, request.supplier_id)
    purchase = Purchase(
        customer_id=ctx.customer_id,
        tenant_id=ctx.tenant_id,
        project_id=project.id,
        supplier_id=request.supplier_id,
        purchase_number=generate_tenant_number(
            db, ctx.tenant_id, "PURCHASE", "purchasePrefix", "PUR"
        ),
        description=request.description.strip(),
        amount=request.amount,
        purchase_date=request.purchase_date,
        payment_status=request.payment_status.value,
        notes=request.notes,
        created_by=ctx.user.id,
    )
    db.add(purchase)
    db.commit()
    db.refresh(purchase)
    return purchase


@router.put("/purchases/{purchase_id}", response_model=PurchaseResponse)
def update_purchase(
    purchase_id: int,
    request: PurchaseUpdate,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> Purchase:
    purchase = _get_purchase(db, ctx, purchase_id)
    updates = request.model_dump(exclude_unset=True)
    _reject_null_updates(
        updates, "project_id", "description", "amount", "purchase_date", "payment_status"
    )
    if "project_id" in updates:
        get_accessible_project(db, ctx, updates["project_id"])
    if "supplier_id" in updates and updates["supplier_id"] is not None:
        _get_supplier(db, ctx, updates["supplier_id"])
    if "description" in updates and updates["description"] is not None:
        updates["description"] = updates["description"].strip()
    if "payment_status" in updates and updates["payment_status"] is not None:
        updates["payment_status"] = updates["payment_status"].value
    for field, value in updates.items():
        setattr(purchase, field, value)
    db.commit()
    db.refresh(purchase)
    return purchase


@router.get("/payments/", response_model=list[PaymentResponse])
def list_payments(
    project_id: Optional[int] = Query(default=None, gt=0),
    person_id: Optional[int] = Query(default=None, gt=0),
    date_from: Optional[date] = Query(default=None),
    date_to: Optional[date] = Query(default=None),
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(get_constix_context),
) -> list[Payment]:
    _validate_date_range(date_from, date_to)
    query = select(Payment).where(Payment.tenant_id == ctx.tenant_id)
    if ctx.user.role == UserRole.USER.value:
        query = query.join(ProjectMember, ProjectMember.project_id == Payment.project_id).where(
            ProjectMember.user_id == ctx.user.id,
            ProjectMember.tenant_id == ctx.tenant_id,
        )
    if project_id is not None:
        query = query.where(Payment.project_id == project_id)
    if person_id is not None:
        query = query.where(Payment.person_id == person_id)
    if date_from is not None:
        query = query.where(Payment.payment_date >= date_from)
    if date_to is not None:
        query = query.where(Payment.payment_date <= date_to)
    return list(db.scalars(query.order_by(Payment.payment_date.desc(), Payment.id.desc())))


@router.get("/payments/{payment_id}", response_model=PaymentResponse)
def get_payment(
    payment_id: int,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(get_constix_context),
) -> Payment:
    return _get_payment(db, ctx, payment_id)


@router.post("/payments/", response_model=PaymentResponse, status_code=status.HTTP_201_CREATED)
def create_payment(
    request: PaymentCreate,
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(require_constix_admin),
) -> Payment:
    project = get_accessible_project(db, ctx, request.project_id)
    person = _get_person(db, ctx, request.person_id)
    if person.person_type != request.payee_type.value:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="payee_type must match the selected worker or contractor",
        )
    payment = Payment(
        customer_id=ctx.customer_id,
        tenant_id=ctx.tenant_id,
        project_id=project.id,
        person_id=person.id,
        payment_number=generate_tenant_number(
            db, ctx.tenant_id, "PAYMENT", "paymentPrefix", "PAY"
        ),
        payee_type=request.payee_type.value,
        amount=request.amount,
        payment_date=request.payment_date,
        payment_mode=request.payment_mode.value,
        notes=request.notes,
        created_by=ctx.user.id,
    )
    db.add(payment)
    db.commit()
    db.refresh(payment)
    return payment


@router.get("/people/{person_id}/payments", response_model=list[PaymentResponse])
def list_person_payments(
    person_id: int,
    project_id: Optional[int] = Query(default=None, gt=0),
    date_from: Optional[date] = Query(default=None),
    date_to: Optional[date] = Query(default=None),
    db: Session = Depends(get_db),
    ctx: ConstixContext = Depends(get_constix_context),
) -> list[Payment]:
    _validate_date_range(date_from, date_to)
    _get_person(db, ctx, person_id, require_active=False)
    query = select(Payment).where(
        Payment.tenant_id == ctx.tenant_id,
        Payment.person_id == person_id,
    )
    if ctx.user.role == UserRole.USER.value:
        query = query.join(ProjectMember, ProjectMember.project_id == Payment.project_id).where(
            ProjectMember.user_id == ctx.user.id,
            ProjectMember.tenant_id == ctx.tenant_id,
        )
    if project_id is not None:
        query = query.where(Payment.project_id == project_id)
    if date_from is not None:
        query = query.where(Payment.payment_date >= date_from)
    if date_to is not None:
        query = query.where(Payment.payment_date <= date_to)
    return list(db.scalars(query.order_by(Payment.payment_date.desc(), Payment.id.desc())))

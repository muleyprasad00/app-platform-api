# Constrix API — UI Development Guide

Backend: `app-platform-api` (FastAPI)  
Interactive Docs (Swagger UI): `http://127.0.0.1:8000/docs`  
OpenAPI Schema: `http://127.0.0.1:8000/openapi.json`

---

## Development status (2026-12-31)

The source now includes the requested simplified Constix modules. API source and the checked-in UI configuration have been reviewed, and the Angular production build and API OpenAPI import completed successfully. The database migration has not been applied to a live database.

| Module | API/UI status |
|---|---|
| Dashboard and Projects | Existing modules retained. |
| Sales & Receipts | Create, edit, details, project/date history filters. |
| Purchases | Create, edit, supplier selection, and Paid/Unpaid/Partially Paid status. |
| Payments | Shared worker/contractor payments; project and person are required; history filters by project, person, and date. |
| Workers & Contractors | Create, edit, activate/deactivate, and payment history; payment form supports create-and-select. |
| Other Expenses and Expense Categories | Existing expense/category flow retained; default categories focus on non-purchase and non-payment costs. |
| Suppliers | Customer-scoped create, edit, activation, and selection in Purchases. |
| Daily Progress and Attachments | Existing API routes are preserved and omitted from the Constix sidebar configuration. |

The checked-in `constix.config.json` is seeded into an empty Constix application config row at API startup. Existing non-empty database configuration remains authoritative. The backend resolves a distinct tenant ID from the authenticated user's Constix tenant membership. Request schemas reject both `customer_id` and `tenant_id`; clients must not supply tenant identity.

See the endpoint summary below and the [console architecture assessment](../app-platform-console/ARCHITECTURE_ASSESSMENT.md). No live deployment or database migration was performed.

---
## 1. Authentication & Access Rules

All Constrix endpoints require a Bearer JWT token from the existing App Platform auth flow.

### Login
- `POST /auth/login`
  ```json
  { "email": "admin@company.com", "password": "your-password" }
  ```
  Response `200 OK`:
  ```json
  { "access_token": "<jwt>", "token_type": "bearer" }
  ```

### Header for all requests
```http
Authorization: Bearer <access_token>
Content-Type: application/json
```

### Current User
- `GET /auth/me`
  Returns `id`, `name`, `email`, `role` (`super_admin` | `admin` | `user`), `is_active`, `default_application_id`.

### Multi-tenant & Role Notes for the UI
- **Never send `customer_id`, `tenant_id`, or `admin_id`** in a request body — the backend resolves the tenant from the logged-in user's database membership.
- The user must have access to the **`constrix`** application (`app_id = "constrix"`). Otherwise every `/api/v1/*` call returns `403 Forbidden`.
- **`SUPER_ADMIN`**: Does **not** have automatic Constrix access (`403 Forbidden`).
- **`ADMIN`**: Owns one Constix tenant and has full access to that company's records, projects, members, categories, expenses, progress reports, dashboard, and attachments.
- **`USER`**: Read-only access to assigned projects, expenses, active categories, and attachments; can create/update daily progress reports for assigned projects.
- Business records are filtered by tenant in FastAPI. Tenant-aware foreign keys reject cross-tenant project, supplier, person, and category references in the database.

---

## 2. Enums

| Enum | Allowed Values |
|---|---|
| `ProjectStatus` | `PLANNING`, `ACTIVE`, `ON_HOLD`, `COMPLETED`, `CANCELLED` |
| `PaymentMode` | `CASH`, `UPI`, `BANK_TRANSFER`, `CHEQUE`, `OTHER` |
| `ActivityStatus` | `NOT_STARTED`, `IN_PROGRESS`, `COMPLETED`, `ON_HOLD` |
| `AttachmentEntityType` | `EXPENSE`, `DAILY_PROGRESS`, `PROJECT` |

Default expense categories (auto-seeded on first `GET /api/v1/expense-categories/` per customer):
`TRANSPORT`, `ELECTRICITY`, `WATER`, `FUEL`, `MISCELLANEOUS`

The Other Expenses module is for costs outside Purchases and Payments. Existing customer-defined categories and records are preserved.

## 2A. Sales & Receipts, Purchases, Payments, People and Suppliers

All routes below require Constix application access. ADMIN users can write; USER users can read records only for projects assigned to them. Customer ownership is derived from the authenticated user and cannot be set in request bodies.

| Method | Path | Description |
|---|---|---|
| `GET`, `POST` | `/api/v1/suppliers/` | List active suppliers; ADMIN can include inactive. Create supplier (ADMIN). |
| `PUT` | `/api/v1/suppliers/{supplier_id}` | Edit supplier (ADMIN). |
| `PATCH` | `/api/v1/suppliers/{supplier_id}/status` | Activate/deactivate supplier (ADMIN). |
| `GET`, `POST` | `/api/v1/people/` | List people, optionally filter `person_type`; create worker/contractor (ADMIN). |
| `PUT` | `/api/v1/people/{person_id}` | Edit person (ADMIN). |
| `PATCH` | `/api/v1/people/{person_id}/status` | Activate/deactivate person (ADMIN). |
| `GET` | `/api/v1/people/{person_id}/payments` | Payment history; accepts `project_id`, `date_from`, `date_to`. |
| `GET`, `POST` | `/api/v1/sales-receipts/` | List receipt history with `project_id`, `date_from`, `date_to`; create receipt (ADMIN). |
| `GET`, `PUT` | `/api/v1/sales-receipts/{receipt_id}` | View or edit a receipt (ADMIN for edit). |
| `GET`, `POST` | `/api/v1/purchases/` | List purchases with project, supplier, date, and payment status filters; create (ADMIN). |
| `GET`, `PUT` | `/api/v1/purchases/{purchase_id}` | View or edit a purchase (ADMIN for edit). |
| `GET`, `POST` | `/api/v1/payments/` | List payment history with `project_id`, `person_id`, `date_from`, `date_to`; create (ADMIN). |
| `GET` | `/api/v1/payments/{payment_id}` | View payment details. |

Codes and numbers are generated on creation with an independent sequence for each tenant and record type. Configure `numbering.projectCodePrefix`, `numbering.salesReceiptPrefix`, `numbering.purchasePrefix`, and `numbering.paymentPrefix` in the Constix application configuration. Defaults are `PRJ`, `RCPT`, `PUR`, and `PAY`; generated values use the prefix followed by a hyphen and an eight-digit sequence number. Existing tenant counters continue after that tenant's highest saved number. Counter updates share the record transaction, so a rolled-back create does not consume a number. Prefixes must be 1–16 letters, digits, underscores, or hyphens and start with a letter or digit. Changing a prefix affects new records only.

Project and person IDs are required for payments. A payment's payee type must match the selected active person. Date filters are inclusive and `date_from` cannot be after `date_to`.

Example payment request:

```json
{
  "project_id": 12,
  "person_id": 34,
  "payee_type": "WORKER",
  "amount": "850.00",
  "payment_date": "2026-12-31",
  "payment_mode": "UPI",
  "notes": "Site work"
}
```

---

## 3. Projects (`/api/v1/projects`)

| Method | Path | Access | Description |
|---|---|---|---|
| `GET` | `/api/v1/projects/` | ADMIN / USER | List accessible projects. Query: `status`, `include_archived` (`false`) |
| `GET` | `/api/v1/projects/{project_id}` | ADMIN / USER | Project details |
| `POST` | `/api/v1/projects/` | ADMIN | Create project with auto-generated `project_code` (`201`) |
| `PUT` | `/api/v1/projects/{project_id}` | ADMIN | Update project (partial fields allowed) |
| `PATCH` | `/api/v1/projects/{project_id}/status` | ADMIN | Update status only |
| `DELETE` | `/api/v1/projects/{project_id}` | ADMIN | Archive project (`is_archived = true`, `204`) |
| `GET` | `/api/v1/projects/{project_id}/members` | ADMIN / USER | List assigned members |
| `POST` | `/api/v1/projects/{project_id}/members` | ADMIN | Assign active `USER` from same company (`201`) |
| `DELETE` | `/api/v1/projects/{project_id}/members/{user_id}` | ADMIN | Remove member (`204`) |

### `POST /api/v1/projects/`
```json
{
  "name": "Green Valley Apartments",
  "description": "Residential block A",
  "location": "Pune",
  "start_date": "2026-12-01",
  "expected_end_date": "2027-12-01",
  "actual_end_date": null,
  "estimated_budget": "2500000.00",
  "status": "PLANNING"
}
```
The response includes an automatically generated `project_code`; do not send one in the request.

### `PATCH /api/v1/projects/{project_id}/status`
```json
{ "status": "ACTIVE" }
```

### `POST /api/v1/projects/{project_id}/members`
```json
{ "user_id": 5 }
```
Response `201`:
```json
{
  "id": 1,
  "project_id": 1,
  "user_id": 5,
  "assigned_by": 2,
  "created_at": "2026-12-31T02:00:00Z",
  "user_name": "Site Engineer",
  "user_email": "engineer@company.com"
}
```

---

## 4. Expense Categories (`/api/v1/expense-categories`)

| Method | Path | Access | Description |
|---|---|---|---|
| `GET` | `/api/v1/expense-categories/` | ADMIN / USER | List categories. Query: `include_inactive` (`false`, ignored for `USER`) |
| `POST` | `/api/v1/expense-categories/` | ADMIN | Create category (`201`, name auto-uppercased) |
| `PUT` | `/api/v1/expense-categories/{category_id}` | ADMIN | Update category name/description |
| `PATCH` | `/api/v1/expense-categories/{category_id}/status` | ADMIN | Activate/deactivate category |

### `POST /api/v1/expense-categories/`
```json
{
  "name": "SECURITY",
  "description": "Site security guard expenses"
}
```

### `PATCH /api/v1/expense-categories/{category_id}/status`
```json
{ "is_active": false }
```

---

## 5. Expenses (`/api/v1/expenses`)

| Method | Path | Access | Description |
|---|---|---|---|
| `GET` | `/api/v1/expenses/` | ADMIN / USER | Paginated list. Query: `project_id`, `category_id`, `expense_date_from`, `expense_date_to`, `payment_mode`, `include_archived` (`false`), `page` (`1`), `page_size` (`20`, max `100`) |
| `GET` | `/api/v1/expenses/{expense_id}` | ADMIN / USER | Expense details |
| `POST` | `/api/v1/expenses/` | ADMIN | Create expense (`201`, `amount > 0`) |
| `PUT` | `/api/v1/expenses/{expense_id}` | ADMIN | Update expense |
| `DELETE` | `/api/v1/expenses/{expense_id}` | ADMIN | Void/archive expense (`is_archived = true`, `204`) |

### `POST /api/v1/expenses/`
```json
{
  "project_id": 1,
  "category_id": 1,
  "amount": "12500.50",
  "description": "50 bags of cement",
  "expense_date": "2026-12-31",
  "payment_mode": "UPI",
  "reference_number": "UPI-987654321",
  "receipt_url": null
}
```

### `GET /api/v1/expenses/` Response
```json
{
  "items": [ { "id": 1, "project_id": 1, "category_id": 1, "amount": "12500.50", "..." : "..." } ],
  "total": 42,
  "page": 1,
  "page_size": 20
}
```

---

## 6. Daily Construction Progress (`/api/v1/progress`)

| Method | Path | Access | Description |
|---|---|---|---|
| `GET` | `/api/v1/progress/` | ADMIN / USER | List reports. Query: `project_id`, `report_date`, `date_from`, `date_to`, `include_archived` (`false`) |
| `GET` | `/api/v1/progress/{progress_id}` | ADMIN / USER | Report details with nested `activities` |
| `POST` | `/api/v1/progress/` | ADMIN / USER | Create report (`201`, one report per project+date) |
| `PUT` | `/api/v1/progress/{progress_id}` | ADMIN / USER | Update report; passing `activities` replaces the full list |
| `DELETE` | `/api/v1/progress/{progress_id}` | ADMIN | Archive report (`is_archived = true`, `204`) |

### `POST /api/v1/progress/`
```json
{
  "project_id": 1,
  "report_date": "2026-12-31",
  "workers_count": 24,
  "weather": "Sunny",
  "description": "Ground floor slab reinforcement",
  "activities": [
    {
      "activity_name": "Bar bending & tying",
      "description": "North wing",
      "completion_percentage": 75,
      "status": "IN_PROGRESS",
      "remarks": "On schedule"
    }
  ]
}
```

---

## 7. Dashboard & Reports (`/api/v1/dashboard`)

| Method | Path | Access | Description |
|---|---|---|---|
| `GET` | `/api/v1/dashboard/summary` | ADMIN / USER | Overall KPI totals |
| `GET` | `/api/v1/dashboard/projects/{project_id}` | ADMIN / USER | Per-project budget, category breakdown, latest report, recent activities |
| `GET` | `/api/v1/dashboard/reports/expenses` | ADMIN / USER | Filtered expense total & category breakdown (`project_id`, `category_id`, `date_from`, `date_to`) |

### `GET /api/v1/dashboard/summary` Response
```json
{
  "total_projects": 4,
  "active_projects": 2,
  "completed_projects": 1,
  "total_budget": "10000000.00",
  "total_expenses": "3450000.00",
  "remaining_budget": "6550000.00"
}
```

### `GET /api/v1/dashboard/reports/expenses` Response
```json
{
  "total_expenses": "3450000.00",
  "category_breakdown": [
    { "category_id": 1, "category_name": "MATERIAL", "total_amount": "2100000.00" },
    { "category_id": 2, "category_name": "LABOUR", "total_amount": "1350000.00" }
  ]
}
```

---

## 8. Attachments Metadata (`/api/v1/attachments`)

Metadata only (binary object storage is not wired yet).  
Allowed `file_type`: `image/jpeg`, `image/png`, `image/webp`, `application/pdf`.  
Max `file_size`: `10485760` bytes (10 MB).

| Method | Path | Access | Description |
|---|---|---|---|
| `GET` | `/api/v1/attachments/` | ADMIN / USER | List metadata. Query: `project_id`, `related_entity_type`, `related_entity_id` |
| `GET` | `/api/v1/attachments/{attachment_id}` | ADMIN / USER | Get single metadata record |
| `POST` | `/api/v1/attachments/` | ADMIN / USER | Register attachment metadata (`201`) |
| `DELETE` | `/api/v1/attachments/{attachment_id}` | ADMIN | Delete metadata (`204`) |

### `POST /api/v1/attachments/`
```json
{
  "project_id": 1,
  "related_entity_type": "EXPENSE",
  "related_entity_id": 12,
  "file_name": "cement-bill.pdf",
  "file_type": "application/pdf",
  "file_size": 245760
}
```

---

## 9. Common HTTP Error Codes

| Code | Meaning |
|---|---|
| `401` | Missing, expired, or invalid Bearer token |
| `403` | No Constrix app access or insufficient role |
| `404` | Record not found (also returned for cross-customer or unassigned project IDs) |
| `409` | Duplicate category `name`, project member, or `(project_id, report_date)` |
| `422` | Validation error (e.g. `amount <= 0`, `completion_percentage` outside `0..100`, invalid file type/size) |


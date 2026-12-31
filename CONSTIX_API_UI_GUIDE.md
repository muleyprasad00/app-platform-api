# Constrix API — UI Development Guide

Backend: `app-platform-api` (FastAPI)  
Interactive Docs (Swagger UI): `http://127.0.0.1:8000/docs`  
OpenAPI Schema: `http://127.0.0.1:8000/openapi.json`

---

## Development status (2026-12-31)

This snapshot is based on the API and console source in the workspace. It is a code review, not a live deployment check.

| Area | Status |
|---|---|
| Constix API | Implemented: project/member, expense category, expense, progress, dashboard/report, and attachment metadata route modules are registered under `/api/v1`. |
| Authentication and access | Implemented in API dependencies: bearer identity, application access, customer scoping, and role checks. |
| Console framework | Implemented: dynamic navigation, API-backed configured grids/actions, dynamic form dialog, detail renderer, and dashboard renderer. |
| Constix screens | Not yet connected in this repository: no Constix app `config.json` was found to bind screens/actions to these endpoints. |
| Attachments | Metadata endpoints exist; file upload/download bytes need an external storage integration. |
| Verification | No live service/deployment check was performed for this update. |

The next integration work is to author the Constix app configuration, map each page and action to the API request/response shapes (including expense pagination and filters), and verify role-specific behavior. See the [console architecture assessment](../app-platform-console/ARCHITECTURE_ASSESSMENT.md) for the UI component inventory and gaps.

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
- **Never send `customer_id`** in any request body — the backend derives it automatically from the logged-in user's token.
- The user must have access to the **`constrix`** application (`app_id = "constrix"`). Otherwise every `/api/v1/*` call returns `403 Forbidden`.
- **`SUPER_ADMIN`**: Does **not** have automatic Constrix access (`403 Forbidden`).
- **`ADMIN`**: Represents one construction company; full access to own projects, members, categories, expenses, progress reports, dashboard, and attachments.
- **`USER`**: Read-only access to assigned projects, expenses, active categories, and attachments; can create/update daily progress reports for assigned projects.

---

## 2. Enums

| Enum | Allowed Values |
|---|---|
| `ProjectStatus` | `PLANNING`, `ACTIVE`, `ON_HOLD`, `COMPLETED`, `CANCELLED` |
| `PaymentMode` | `CASH`, `UPI`, `BANK_TRANSFER`, `CHEQUE`, `OTHER` |
| `ActivityStatus` | `NOT_STARTED`, `IN_PROGRESS`, `COMPLETED`, `ON_HOLD` |
| `AttachmentEntityType` | `EXPENSE`, `DAILY_PROGRESS`, `PROJECT` |

Default expense categories (auto-seeded on first `GET /api/v1/expense-categories/` per customer):
`MATERIAL`, `LABOUR`, `TRANSPORT`, `EQUIPMENT`, `ELECTRICITY`, `WATER`, `OTHER`

---

## 3. Projects (`/api/v1/projects`)

| Method | Path | Access | Description |
|---|---|---|---|
| `GET` | `/api/v1/projects/` | ADMIN / USER | List accessible projects. Query: `status`, `include_archived` (`false`) |
| `GET` | `/api/v1/projects/{project_id}` | ADMIN / USER | Project details |
| `POST` | `/api/v1/projects/` | ADMIN | Create project (`201`) |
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
  "project_code": "GVA-001",
  "description": "Residential block A",
  "location": "Pune",
  "start_date": "2026-12-01",
  "expected_end_date": "2027-12-01",
  "actual_end_date": null,
  "estimated_budget": "2500000.00",
  "status": "PLANNING"
}
```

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
| `409` | Duplicate `project_code`, category `name`, project member, or `(project_id, report_date)` |
| `422` | Validation error (e.g. `amount <= 0`, `completion_percentage` outside `0..100`, invalid file type/size) |


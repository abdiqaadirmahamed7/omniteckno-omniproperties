# Backend APIs, business logic and database integration

![Backend API and business flow](./backend-api-flow.svg)

## API conventions

The API root is `/api/v1/`. Django REST Framework routers provide list/detail endpoints, while dedicated actions represent state transitions or nested financial operations. Authenticated API access is the default. Responses are JSON unless a PDF endpoint is requested.

## Endpoint map

| Area | Endpoints | Purpose |
| --- | --- | --- |
| Authentication | `GET /auth/csrf/`, `POST /auth/login/`, `POST /auth/refresh/`, `POST /auth/logout/`, `GET /auth/me/` | CSRF bootstrap, login, refresh rotation, logout and current-user profile |
| Properties and units | `/properties/`, `/units/` | Property and unit CRUD with property-scope permissions |
| Listings | `/listings/` | Management listing lifecycle |
| Tenant discovery | `GET /available-listings/` | Tenant-only published listings for active properties and available units |
| Applications | `/applications/` | Applicant submission and management review actions |
| Tenants | `/tenants/`, `POST /tenants/from-application/`, `PATCH /tenants/{id}/status/` | Tenant read/detail, approved-application conversion and controlled status changes |
| Leases | `/leases/`, `POST /leases/{id}/activate/`, `POST /leases/{id}/terminate/` | Draft creation, controlled editing, activation and termination |
| Deposits | `/deposits/`, `/deposits/{id}/transactions/` | Deposit accounts, payment/refund/deduction transactions and immutable history |
| Rent | `/rent-schedules/`, `/rent-schedules/{id}/payments/` | Monthly obligations, payment history and payment validation |
| Billing | `/invoices/`, `/invoices/{id}/pdf/`, `/receipts/`, `/receipts/{id}/pdf/` | Read-only financial documents and authenticated PDF downloads |
| Maintenance | `/maintenance-requests/`, `/maintenance-requests/{id}/updates/` and actions | Tenant requests, management assignment/status workflow and immutable updates |
| Operations/reporting | `/availability/`, `/renewal-alerts/`, `/occupancy-reports/`, `/occupancy-reports/trends/`, `/occupancy-reports/export/`, `/dashboard/` | Availability, lease alerts, occupancy analytics and role-scoped dashboard data |
| Health | `GET /health/` | Minimal database/application health status |

## Business logic examples

### Applications and tenants

An application must be associated with an eligible listing. Tenant conversion accepts only `application_id`; the server copies applicant identity fields and requires the application to be approved. A unique relationship and atomic transaction prevent duplicate tenant creation. Application records and review history remain intact.

### Leases and occupancy

Lease creation validates active tenant status, unit/application compatibility, dates, positive rent, non-negative deposit and payment due day. Monthly rent is initialized from the unit but the agreed contract value is preserved. Overlapping leases are prevented using transaction-safe validation and PostgreSQL constraints. Draft leases do not change availability. Activation locks the unit and updates occupancy only when the lease is effective. Future active leases are scheduled; `process_leases` later synchronizes effective occupancy and expiry.

### Rent schedules and payments

Activation generates monthly schedules using the lease rent and due day, handling short months and leap years. Partial calendar periods use the documented calendar-day proration policy. Payment creation locks the schedule, rejects zero/negative or overpayments, and calculates paid/outstanding/status values from immutable payment history. Cancelled schedules cannot accept payments.

### Security deposits

The required amount is derived from `Lease.security_deposit`. Deposit transactions are separate from rent payments. Payments may be partial or full; refunds and deductions cannot exceed funds held, deductions require a reason, and settlement is restricted to expired or terminated leases. Transaction rows are protected from editing/deletion.

### Invoices, receipts and PDFs

Invoices and receipts are read-only documents generated from rent-payment events. Their financial history is preserved. PDF requests pass through authenticated object-scoped endpoints and return binary content; document text is escaped before ReportLab rendering.

### Maintenance and reporting

Maintenance request access is linked to tenant lease/unit ownership or authorized property scope. Updates form an immutable history. Availability, occupancy, trends and dashboard responses are filtered by the same authorization scope as operational records.

## Database integration

The application uses Django ORM models and PostgreSQL. Key protections include:

- `PROTECT` relationships for historical financial and lease records.
- Unique constraints for lease numbers, deposit accounts, document numbers and generated schedules.
- Check constraints for positive financial amounts and valid ranges.
- PostgreSQL `btree_gist` support for non-overlapping lease periods.
- `transaction.atomic()` around financial writes and lease lifecycle changes.
- `select_for_update()` when a state transition depends on current balances or occupancy.
- Long-lived production connections are configured through `DB_CONN_MAX_AGE` with health checks.

## What to demonstrate in an interview

Show the route map, then trace one workflow: a tenant discovers a listing, submits an application, a manager approves it, the system converts it to a tenant, a manager creates/activates a lease, activation generates rent schedules, and a payment creates the financial history used by invoices and receipts. Emphasize that each transition is server-validated and scoped to the user’s role and property.

# OmniProperties Technical Documentation

**Document status:** Implementation reference
**Audience:** Developers, reviewers, operators and technical interviewers
**System:** OmniProperties property operations platform

## 1. Purpose and scope

OmniProperties is a role-scoped property management system for property owners, property managers, administrators and tenants. It supports the complete operational path from listing discovery and applications through leases, occupancy, rent, deposits, invoices, receipts, maintenance and reporting.

This document describes the implemented architecture, data model, APIs, business rules, security controls, local setup and Linux VPS deployment model. It does not replace environment-specific secret management or an operations runbook.

## 2. Architecture

![System architecture](./architecture.svg)

```mermaid
flowchart LR
  U[Browser] -->|HTTPS| N[Nginx]
  N -->|static assets| R[React SPA]
  N -->|/api and /admin| G[Gunicorn]
  G --> D[Django REST Framework]
  D --> P[Permissions + serializers]
  D --> S[Domain services]
  P --> DB[(PostgreSQL)]
  S --> DB
  T[systemd timer] --> C[process_leases]
  C --> S
```

### Runtime request flow

1. Nginx terminates TLS and serves the Vite build.
2. `/api/` and `/admin/` are proxied to Gunicorn on `127.0.0.1:8000`.
3. DRF authenticates the bearer token, applies role/object permissions and validates input.
4. Domain services perform atomic state transitions and financial calculations.
5. PostgreSQL constraints, row locks and protected relationships preserve invariants.

### Technology stack

| Layer | Technology | Responsibility |
|---|---|---|
| UI | React, Vite, React Router, Axios | Responsive SPA and authenticated API client |
| API | Django, Django REST Framework | Serializers, viewsets, permissions and routing |
| Auth | SimpleJWT, CSRF middleware, refresh cookies | Access tokens, rotation and session protection |
| Database | PostgreSQL | Relational persistence, constraints and transactions |
| Web edge | Nginx | TLS, static files, reverse proxy and rate limiting |
| App server | Gunicorn + systemd | Non-root Django process and lifecycle management |
| Documents | ReportLab | Authenticated invoice and receipt PDFs |

## 3. Database design

![Core data model](./data-model.svg)

```text
Property 1--* Unit 1--* Listing 1--* Applicant 1--0..1 Tenant
Tenant 1--* Lease *--1 Unit
Lease 1--0..1 Deposit 1--* DepositTransaction
Lease 1--* RentSchedule 1--* RentPayment
Lease 1--* Invoice 1--* Receipt
Unit 1--* MaintenanceRequest 1--* MaintenanceUpdate
```

### Important relationships and invariants

- Tenant conversion has a unique application relationship and copies approved applicant identity on the server.
- A lease stores tenant, unit, dates, rent, deposit, due day, status, creator and timestamps.
- Lease activation is the only workflow that changes current occupancy; draft leases do not reserve units.
- Deposits and rent payments are separate financial domains with immutable transaction history.
- Rent schedules and invoices are generated idempotently during lease activation.
- `PROTECT`, unique constraints, check constraints, `transaction.atomic()` and `select_for_update()` protect historical and concurrent writes.
- Lease overlap protection uses PostgreSQL range support (`btree_gist`) plus application validation.

## 4. API reference

All endpoints are rooted at `/api/v1/`. JSON is the default response format; PDF endpoints return authenticated binary responses.

| Area | Endpoints | Notes |
|---|---|---|
| Authentication | `GET /auth/csrf/`, `POST /auth/login/`, `POST /auth/refresh/`, `POST /auth/logout/`, `GET /auth/me/` | CSRF bootstrap, JWT login/rotation and profile |
| Properties | `/properties/`, `/units/` | Property-scoped management CRUD |
| Listings | `/listings/` | Management lifecycle; tenant discovery is separate |
| Tenant discovery | `GET /available-listings/` | Published listings for active properties and available units |
| Applications | `/applications/` | Submit, review and approve applications |
| Tenants | `/tenants/`, `POST /tenants/from-application/`, `PATCH /tenants/{id}/status/` | Approved conversion and controlled status |
| Leases | `/leases/`, `POST /leases/{id}/activate/`, `POST /leases/{id}/terminate/` | Draft lifecycle and occupancy transitions |
| Deposits | `/deposits/`, `/deposits/{id}/transactions/` | Payment, refund and deduction history |
| Rent | `/rent-schedules/`, `/rent-schedules/{id}/payments/` | Obligations and immutable payments |
| Billing | `/invoices/`, `/invoices/{id}/pdf/`, `/receipts/`, `/receipts/{id}/pdf/` | Read-only documents and downloads |
| Maintenance | `/maintenance-requests/`, `/maintenance-requests/{id}/updates/` | Tenant requests and management workflow |
| Operations | `/availability/`, `/renewal-alerts/`, `/occupancy-reports/`, `/occupancy-reports/trends/`, `/occupancy-reports/export/`, `/dashboard/` | Role-scoped operational views |
| Health | `GET /health/` | Minimal application/database health check |

## 5. Business workflows

### Application to tenant

The tenant discovers an eligible listing, submits an application, and a manager approves it. Tenant conversion accepts only `application_id`; applicant name, email and phone are copied server-side. Pending, rejected and duplicate conversions are rejected atomically.

### Lease and occupancy

Lease creation requires an active tenant, matching approved application/unit, valid dates, positive rent, non-negative deposit and a due day from 1–31. Activation locks the unit, prevents overlaps and generates rent schedules and invoices. Future leases remain scheduled until effective. Termination preserves history and cancels only eligible future unpaid schedules.

### Financial records

Rent and deposit transactions are validated against current balances while locks are held. Overpayments, negative amounts and invalid settlement transitions are rejected. Receipts are generated from rent payments; invoice and receipt records are read-only through the API.

## 6. Authentication, authorization and security

- Access JWTs are held in frontend memory, never localStorage.
- Refresh tokens rotate in HTTP-only, path-scoped cookies and old tokens are blacklisted.
- CSRF initialization and validation protect cookie-authenticated login, refresh and logout.
- DRF permissions, scoped querysets and object-level checks enforce property and tenant boundaries.
- Owners and managers see only owned/assigned properties; tenants see linked records and have read-only financial access.
- Serializers mark identity, owner, recorded-by and calculated totals as server-managed.
- Nginx provides HTTPS, private Gunicorn proxying and login rate limiting.
- PostgreSQL is private, uses a restricted application role and supports operator-controlled backups.

## 7. Local setup

### Backend

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Configure local PostgreSQL and environment values in an untracked `.env`. Never commit secrets, QA credentials or database dumps.

### Frontend

```powershell
cd frontend
npm ci
npm run dev
```

Development uses the Vite proxy. Production uses the same-origin `/api/v1/` path through Nginx.

### Verification

```powershell
cd backend
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test accounts properties

cd ..\frontend
npm.cmd run build
npm.cmd run lint
```

## 8. Linux VPS deployment

Recommended topology: Ubuntu LTS, Nginx, Gunicorn under systemd, PostgreSQL on loopback/private network and a dedicated non-root service account.

```text
Internet -> Nginx :443 -> Gunicorn 127.0.0.1:8000 -> Django -> PostgreSQL
                         ^
                         systemd timer: process_leases (daily)
```

Deployment sequence:

1. Provision the VPS, firewall SSH/HTTP/HTTPS only, and create the `omniteckno` service account.
2. Create a non-superuser PostgreSQL role/database; keep port 5432 private.
3. Copy a reviewed release to `/srv/omniteckno/releases/<release-id>`.
4. Store production configuration at `/etc/omniteckno/production.env` with restrictive permissions.
5. Install Python requirements, run `check --deploy`, migrations and `collectstatic`.
6. Build the frontend with `npm ci` and `npm run build`.
7. Install systemd Gunicorn and lease-timer units; enable both services.
8. Configure Nginx, obtain a certificate with Certbot, validate `nginx -t`, and reload.
9. Verify health, login/CSRF, static assets, PDFs, deep links, logs, backups and timer execution.

See [`docs/production-deployment.md`](../production-deployment.md) for the full command-level runbook. Never place secrets in `VITE_*` variables, URLs or source control.

## 9. Operations and recovery

- Monitor `systemctl status omniteckno.service`, Gunicorn logs and the lease timer journal.
- Use encrypted, restrictive `pg_dump` backups and test restores into a new database.
- Roll back application releases by changing the release pointer; prefer forward-compatible migrations.
- Do not reset or overwrite a production database as an automatic rollback strategy.

## 10. Known limitations and assumptions

- HSTS should be enabled only after real HTTPS verification.
- Shared rate limiting/cache is recommended for multi-worker or multi-host deployments.
- TLS certificate renewal, firewall behavior and restore drills must be validated on the target VPS.
- The application assumes PostgreSQL for production features such as lease-overlap constraints.

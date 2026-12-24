# OmniProperties technical interview pack

This folder summarizes the implemented OmniProperties system for a technical interview. It describes the current application and the prepared Linux VPS deployment path. It does not claim that a public deployment has occurred.

## Contents

- [System architecture](./system-architecture.md)
- [Backend APIs and business logic](./backend-apis-and-business-logic.md)
- [Authentication, authorization and security](./authentication-authorization-security.md)
- [Deployment talking points](./deployment-talking-points.md)
- [Architecture image](./omniteckno-architecture.svg)

## Interview opening

OmniProperties is a role-aware property-management platform. A React single-page application communicates with a Django REST Framework API using authenticated JSON requests. PostgreSQL is the system of record. The platform covers properties, units, listings, applications, tenants, leases, rent schedules and payments, security deposits, invoices, receipts, maintenance, availability, renewal alerts, occupancy reports and dashboard data.

The design keeps business rules and authorization on the server. The frontend improves usability and hides unavailable actions, but the API remains authoritative for property scope, tenant ownership, financial transitions, lease activation and maintenance workflows.

## One-minute architecture explanation

“In production, Nginx is the single public entry point. It serves the hashed React assets, redirects HTTP to HTTPS, applies a login rate limit and proxies `/api/` and `/admin/` to Gunicorn on a private loopback address. Gunicorn runs the Django WSGI application as a non-root service user. Django uses PostgreSQL through the ORM and transaction-safe services. A systemd timer runs lease processing daily to expire leases and synchronize unit occupancy. Refresh tokens stay in secure HTTP-only cookies, access tokens stay in frontend memory, and CSRF protection covers cookie-authenticated authentication operations.”

## Technology stack

| Layer | Technology | Responsibility |
| --- | --- | --- |
| Browser UI | React 19, React Router, Vite, Axios, lucide-react | Role-aware dashboards, forms, tables, reports and authenticated API calls |
| Edge/static hosting | Nginx template prepared in `deploy/nginx/` | TLS termination, HTTP redirect, SPA fallback, static assets, API proxy and login rate limit |
| Application server | Gunicorn 27, Django 5.2, Django REST Framework 3.18 | WSGI serving, REST endpoints, validation, services and authorization |
| Authentication | SimpleJWT 5.5.1, HttpOnly refresh cookie, in-memory access token | Short-lived access tokens, refresh rotation and blacklist support |
| Database | PostgreSQL 17 development image / PostgreSQL production target, psycopg 3 | Transactional source of truth and database constraints |
| Operations | systemd service/timer, `process_leases`, cron-equivalent scheduling | Process supervision, logs, daily lease lifecycle processing |
| Documents | ReportLab | Invoice and receipt PDF generation |

## Important boundary

The repository contains deployment templates and a rehearsal Docker setup, but no public server has been deployed from this workspace. Nginx syntax, TLS certificates, systemd startup and VPS firewall behavior must be validated on the target Linux host.

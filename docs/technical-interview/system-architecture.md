# System architecture

## Architecture diagram

The standalone image is [omniteckno-architecture.svg](./omniteckno-architecture.svg). The Mermaid version below is editable in documentation tools that support Mermaid.

```mermaid
flowchart LR
    B[Browser\nReact SPA + Axios] -->|HTTPS / JSON / CSRF| N[Nginx\nTLS + static files + rate limit]
    N -->|/api and /admin\nprivate loopback| G[Gunicorn\nDjango WSGI]
    N -->|hashed assets\nSPA fallback| B
    G --> A[Django REST API\nserializers + viewsets]
    A --> S[Domain services\nlease lifecycle, rent, deposits, billing, reports]
    A --> P[Authorization layer\nrole + object + property scope]
    S --> DB[(PostgreSQL\nmodels + constraints + transactions)]
    A --> DB
    S --> PDF[ReportLab\ninvoice and receipt PDFs]
    T[systemd timer\ndaily process_leases] --> C[Management command]
    C --> S
    DB --> BK[Backup and restore process\noperator controlled]

    subgraph VPS[Linux VPS]
      N
      G
      A
      S
      P
      PDF
      C
      DB
    end
```

## Runtime request flow

1. The browser loads React assets from Nginx. React uses the same-origin `/api/v1/` path in production, so the browser does not need a public API hostname or a Vite proxy.
2. Nginx terminates HTTPS, overwrites forwarding headers, limits login requests and sends `/api/` to Gunicorn on `127.0.0.1:8000`.
3. Django authenticates the access token, evaluates role and object permissions, validates serializer input, and invokes domain services where a workflow has side effects.
4. Services use PostgreSQL transactions, row locks and database constraints for lease occupancy, payments, deposits, invoices, receipts and rent schedules.
5. JSON or PDF output returns through Gunicorn and Nginx. API paths are proxied directly, so an API error is never replaced by `index.html`.

## Deployment topology

The prepared production topology is deliberately small:

```text
Internet
  |
  | 443/TLS and 80/redirect
  v
Nginx (public)
  |-- /assets, / -> frontend/dist
  |-- /static -> backend/staticfiles
  |-- /api, /admin -> 127.0.0.1:8000
  v
Gunicorn (systemd, non-root)
  |
  v
Django WSGI application
  |
  v
PostgreSQL (private host or private network)
```

The lease timer invokes `manage.py process_leases` daily at 00:05 UTC. It uses a lock to prevent overlapping runs. A database backup process is operator-controlled and is kept separate from request handling.

## Main data relationships

```text
Property 1--* Unit 1--* Listing 1--* Applicant
Applicant 1--0..1 Tenant
Tenant 1--* Lease *--1 Unit
Lease 1--0..1 Deposit 1--* DepositTransaction
Lease 1--* RentSchedule 1--* RentPayment
Lease 1--* Invoice 1--* Receipt
Unit 1--* MaintenanceRequest 1--* MaintenanceUpdate
```

The application preserves historical records. Tenant conversion copies approved applicant information on the server. Lease activation controls occupancy; draft leases do not occupy units. Deposit and rent-payment histories are separate financial domains.

## Technology choices to explain

- Nginx is the public boundary; Gunicorn is never directly exposed.
- Django REST Framework centralizes validation and authorization while services hold multi-step business workflows.
- PostgreSQL constraints protect invariants that should remain true even if multiple requests race.
- The React build uses same-origin API paths, making deployment simpler and avoiding a second public API origin.
- The systemd timer is intentionally idempotent: it can be rerun after downtime without creating duplicate schedules or losing payment history.

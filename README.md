# OmniProperties

OmniProperties is an OmniTeckno-branded property operations platform for administrators, owners, property managers and tenants. It covers the operational lifecycle from listing discovery and applications through leases, occupancy, rent, deposits, invoices, receipts, maintenance and reporting.

**Live application:** [https://omni-properties.172.191.108.54.nip.io](https://omni-properties.172.191.108.54.nip.io)
The HTTPS application and administrator dashboard were verified during the final submission review. Never commit or publish account credentials.

## Main features

- Role-scoped dashboards for administrators, owners, managers and tenants.
- Properties, units, availability calendar and published listing discovery.
- Application review, approved-applicant-to-tenant conversion and tenant lifecycle controls.
- Draft, scheduled, active, expired and terminated leases with occupancy-safe transitions.
- Rent schedules and immutable rent payments; security deposits with payment, refund and deduction history.
- Read-only invoices and receipts with authenticated PDF downloads.
- Maintenance requests, lease-renewal alerts, occupancy reports and dashboard summaries.
- Responsive React UI with OmniTeckno branding and server-enforced authorization.

## Technology stack

| Layer | Technology |
| --- | --- |
| Frontend | React 19, Vite, React Router, Axios, lucide-react |
| Backend | Python 3.12, Django 5.2, Django REST Framework |
| Authentication | SimpleJWT, rotating HTTP-only refresh cookies, CSRF protection |
| Database | PostgreSQL (production); psycopg 3 |
| Web serving | Nginx, Gunicorn, systemd |
| Documents | ReportLab for invoice and receipt PDFs |

## System architecture

In production, the browser reaches Nginx over HTTPS. Nginx serves the hashed Vite/React assets and proxies `/api/` and `/admin/` to Gunicorn on `127.0.0.1:8000`. Django REST Framework applies authentication, serializers and property/tenant-scoped permissions before domain services perform atomic state changes in PostgreSQL. A systemd timer runs the lease lifecycle processor daily.

```text
Browser --HTTPS--> Nginx --static files--> React/Vite build
                      |
                      +-- /api and /admin --> Gunicorn --> Django REST Framework
                                                            |         |
                                                            |         +--> services/transactions
                                                            +------------> PostgreSQL
systemd timer --> process_leases --> Django services
```

See the [architecture diagram](docs/technialDocs/architecture.svg) and the [full technical documentation](docs/technialDocs/technical-documentation.md).

## Local installation

### Prerequisites

- Python 3.12+
- Node.js 22+ and npm
- PostgreSQL 15+

### Backend

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Create an untracked `.env` in the repository root with the local PostgreSQL connection values. Use `.env.example` as the template; do not commit real secrets.

```powershell
python manage.py migrate
python manage.py check
python manage.py runserver 127.0.0.1:8000
```

### Frontend

```powershell
cd frontend
npm ci
npm.cmd run dev -- --host localhost
```

Open `http://localhost:5173`. The Vite development proxy forwards `/api/v1/` to the Django server, so the browser uses the same API paths as production.

## Database setup

Configure a PostgreSQL database and a least-privilege application role in the untracked environment file. Apply migrations with `python manage.py migrate`; migrations are additive and do not reset application data. For disposable authorization rehearsals, follow [Step 45.2.9 QA setup](docs/step-45.2.9-auth-qa.md), which isolates a separate database and fictional records.

## API overview

All JSON APIs are rooted at `/api/v1/` and require authentication unless noted otherwise.

- Authentication: `/auth/csrf/`, `/auth/login/`, `/auth/refresh/`, `/auth/logout/`, `/auth/me/`
- Portfolio: `/properties/`, `/units/`, `/listings/`, `/available-listings/`
- Leasing: `/applications/`, `/tenants/`, `/leases/`
- Finance: `/deposits/`, `/rent-schedules/`, `/invoices/`, `/receipts/`
- Operations: `/maintenance-requests/`, `/availability/`, `/renewal-alerts/`
- Reporting: `/dashboard/`, `/occupancy-reports/`, `/occupancy-reports/trends/`, `/occupancy-reports/export/`
- Health: `/health/`

The API is the source of truth for object access, property scope, lease transitions and financial validation. See the [API and business-logic reference](docs/technical-interview/backend-apis-and-business-logic.md) for workflow details.

## Production deployment

The repository includes reviewed templates in `deploy/` and `nginx/` for a Linux VPS or Azure Linux VM:

1. Provision PostgreSQL privately and create a restricted application role.
2. Store production values in `/etc/omniteckno/production.env` with restrictive permissions.
3. Install Python dependencies, run `check --deploy`, migrations and `collectstatic`.
4. Build the frontend with `npm ci` and `npm run build`.
5. Run Gunicorn under the supplied systemd unit and enable the lease-processing timer.
6. Configure Nginx, obtain a trusted TLS certificate, validate with `nginx -t`, and reload.

The command-level runbook is [production-deployment.md](docs/production-deployment.md). `deploy/nginx/omniteckno.conf` and the systemd files are templates: replace example domains and certificate paths for the target host. Do not place secrets in Git or `VITE_*` variables.

## Testing and verification

```powershell
cd backend
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test accounts properties

cd ..\frontend
npm.cmd run build
npm.cmd run lint
```

## Technical documentation

- [Technical documentation package](docs/technialDocs/README.md)
- [Architecture and data model](docs/technialDocs/technical-documentation.md)
- [Authentication, authorization and security](docs/authentication-security.md)
- [Production deployment runbook](docs/production-deployment.md)
- [Technical interview pack](docs/technical-interview/README.md)
- [Technical challenges and resolutions](docs/technialDocs/technical-challenges-and-resolutions.html)
- [Video demonstration transcript](docs/technialDocs/video-demo-transcript.html)

## Repository and security notes

Environment files, QA credential files, database dumps, certificates and local browser profiles are intentionally ignored. Before publishing the repository, verify that no ignored secret or temporary artifact has been force-added and rotate any credential that may have been exposed outside the protected environment.

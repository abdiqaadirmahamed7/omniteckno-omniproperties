# Deployment talking points

![Linux VPS deployment sequence](./deployment-sequence.svg)

## Files to show

| File | What it demonstrates |
| --- | --- |
| `deploy/production.env.example` | Production-only configuration with placeholders and secure defaults |
| `deploy/gunicorn.conf.py` | Private bind, worker count, timeout, logs and request recycling |
| `deploy/nginx/omniteckno.conf` | HTTPS, static hosting, API proxy, SPA fallback and login limiting |
| `deploy/systemd/omniteckno.service` | Non-root Gunicorn service and process hardening |
| `deploy/systemd/omniteckno-process-leases.timer` | Daily lease lifecycle scheduling |
| `docs/production-deployment.md` | VPS installation, migrations, backup, restore and rollback |

## Deployment sequence

1. Provision an Ubuntu LTS VPS and private PostgreSQL.
2. Create the restricted `omniteckno` operating-system user and PostgreSQL application role.
3. Copy a reviewed release and create the `/srv/omniteckno/current` symlink.
4. Create `/etc/omniteckno/production.env` with real secrets outside Git.
5. Create a Python virtual environment and install `requirements-production.txt`.
6. Run `check --deploy`, migrations and `collectstatic`.
7. Build the frontend with `npm ci && npm run build`.
8. Install and start the systemd service and lease timer.
9. Configure Nginx, obtain a certificate, run `nginx -t`, reload and verify HTTPS.
10. Verify health, login/CSRF, role scoping, PDFs, SPA deep links, API errors, logs, backups and the timer.

## Rollback answer

“I keep immutable releases and switch the `current` symlink back to a known release, then restart Gunicorn. I prefer forward-compatible migrations. If a schema cannot support the previous app, I stop writes and restore a verified backup into a new database, validate it and switch deliberately; I do not automatically overwrite the live database.”

## Practical interview demo path

1. Open the login and show CSRF initialization in the network panel.
2. Log in as a manager and show property-scoped listings/applications.
3. Approve an application and convert it to a tenant using only the application ID.
4. Create and activate a lease; show that activation, not draft creation, changes occupancy.
5. Open the generated rent schedule, record a payment and show invoice/receipt history.
6. Log in as a tenant and show the restricted read-only financial and maintenance experience.
7. Attempt a direct cross-property ID request and show the API denial.

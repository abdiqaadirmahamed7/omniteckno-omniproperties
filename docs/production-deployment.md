# OmniProperties Linux production deployment preparation

This guide prepares a single-VPS deployment. It has not been run on a Linux VPS, and no public deployment has been performed. Commands labelled **VPS-only** must be reviewed and run in the deployment environment.

## Recommended architecture

- Ubuntu LTS with Python 3.12 or newer, on a small VPS starting around 2 vCPU, 4 GiB RAM and 40 GiB SSD. Review actual traffic and PostgreSQL growth before sizing production.
- Nginx serves the Vite build and Django static files, terminates TLS, redirects HTTP and proxies `/api/` and `/admin/` to Gunicorn on `127.0.0.1:8000`.
- Gunicorn runs two synchronous workers under a dedicated non-root `omniteckno` account. PostgreSQL listens on loopback when colocated; do not expose port 5432 publicly.
- Releases live below `/srv/omniteckno/releases/<release-id>`; `/srv/omniteckno/current` points to the active release. The root-owned environment file lives outside the release at `/etc/omniteckno/production.env`.

The checked-in templates are in `deploy/`. The frontend defaults to the same-origin `/api/v1/` path. The Vite proxy exists only in development and is not needed in the Nginx deployment.

## 1. Ubuntu packages and service accounts (VPS-only)

Use an Ubuntu LTS image that provides Python 3.12+. Gunicorn 27.0.1 requires Python 3.12 or newer. Install the OS packages:

```bash
sudo apt update
sudo apt install --yes python3 python3-venv python3-dev build-essential libpq-dev postgresql postgresql-contrib nginx ufw certbot
```

`psycopg-binary` is already pinned in `backend/requirements.txt`; `libpq-dev` is available for a source-build fallback. Create a system account and release directories:

```bash
sudo useradd --system --home /srv/omniteckno --shell /usr/sbin/nologin omniteckno
sudo install -d -o root -g omniteckno -m 0750 /srv/omniteckno/releases
sudo install -d -o root -g omniteckno -m 0750 /etc/omniteckno
```

Use deployment automation or an authenticated SSH transfer to place a reviewed release under `releases/`. Do not deploy `.env`, `.env.qa`, `.qa-credentials.txt`, virtual environments, node_modules, or local database exports. Keep source readable by the service account and writable only by the release/deployment operator. Nginx needs read/traverse access to `frontend/dist` and `backend/staticfiles`; the templates assume the `www-data` group can read those trees.

After a release is copied, create/update the release pointer deliberately:

```bash
sudo ln -sfn /srv/omniteckno/releases/<release-id> /srv/omniteckno/current
```

## 2. PostgreSQL (VPS-only)

For a database on the same VPS, keep PostgreSQL bound to loopback and restrict `pg_hba.conf` to the application host and role. If PostgreSQL is on a separate host, use a private network, host firewall rules and TLS for the DB connection; never open it to all internet addresses.

Create a non-superuser application role and database. Set the password interactively so it is not placed in shell history:

```bash
sudo -u postgres psql
```

At the `psql` prompt:

```sql
CREATE ROLE omniteckno_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE;
\password omniteckno_app
CREATE DATABASE omniteckno_prod OWNER omniteckno_app;
\q
```

The lease-overlap migration installs PostgreSQL's `btree_gist` extension. Confirm it is available in the PostgreSQL package. The database owner role needs `CREATE` rights on its own database for migrations; if hosting policy requires an administrator to create extensions, have the DBA install `btree_gist` before migration rather than granting the application role superuser.

The application role owns its database so Django migrations can create/alter application tables. Do not grant superuser, role creation or database creation privileges. Never transfer the local development or QA database automatically. If fictional demo data is explicitly approved, create a reviewed, scrubbed dump and transfer it over SSH; verify it contains no local secrets or personal information before import.

## 3. Python environment and production configuration (VPS-only)

From the release root:

```bash
cd /srv/omniteckno/releases/<release-id>/backend
python3 -m venv venv
./venv/bin/python -m pip install --upgrade pip
./venv/bin/pip install -r requirements-production.txt
```

Create the environment file from `deploy/production.env.example`, replace every placeholder, and keep it outside the release:

```bash
sudo install -o root -g omniteckno -m 0640 deploy/production.env.example /etc/omniteckno/production.env
sudoedit /etc/omniteckno/production.env
```

Set a random Django key of at least 50 characters; do not reuse a local or QA key. Configure the actual domain in `DJANGO_ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, and `CORS_ALLOWED_ORIGINS`. `DJANGO_TRUST_PROXY_SSL_HEADER=True` is appropriate only with the provided Nginx template, which overwrites `X-Forwarded-Proto`. The production file has no QA database names or QA credentials. Do not set `OMNI_ENV_FILE` for production.

The production defaults use HTTPS redirects, secure session/CSRF/refresh cookies, a 60-second PostgreSQL connection age and health checks. HSTS stays disabled (`SECURE_HSTS_SECONDS=0`) until HTTPS is verified end to end. Do not enable subdomains or preload by default.

## 4. Database migration and static collection (VPS-only)

Before touching production, take a database backup and deploy a release whose schema changes have been reviewed for backward compatibility. Then, with the service stopped or in a controlled maintenance window:

```bash
cd /srv/omniteckno/current/backend
./venv/bin/python manage.py check --deploy
./venv/bin/python manage.py migrate --noinput
./venv/bin/python manage.py collectstatic --noinput
```

Migrations are additive in this prepared project. Still, review each migration before a live release; do not automatically reverse migrations as a rollback strategy. `STATIC_ROOT` is `backend/staticfiles` by default. Nginx serves Django admin assets from that directory. No media upload fields or media storage configuration were found in the reviewed models; if that changes, add an explicit persistent media volume and Nginx policy before release.

## 5. Frontend build (VPS-only)

Install the Node LTS version required by the lockfile, then build from the frontend directory:

```bash
cd /srv/omniteckno/current/frontend
npm ci
npm run build
```

Do not set a secret in a `VITE_*` variable; Vite embeds those values in public assets. Omit `VITE_API_URL` or set it to `/api/v1/` for this same-origin layout. The frontend will then use Nginx’s `/api/` proxy. The production bundle does not use the Vite dev server proxy.

## 6. Gunicorn and systemd (VPS-only)

Install `deploy/gunicorn.conf.py` as `/etc/omniteckno/gunicorn.conf.py`, then install the provided service and timer files:

```bash
sudo install -o root -g root -m 0644 deploy/gunicorn.conf.py /etc/omniteckno/gunicorn.conf.py
sudo install -o root -g root -m 0644 deploy/systemd/omniteckno.service /etc/systemd/system/omniteckno.service
sudo install -o root -g root -m 0644 deploy/systemd/omniteckno-process-leases.service /etc/systemd/system/omniteckno-process-leases.service
sudo install -o root -g root -m 0644 deploy/systemd/omniteckno-process-leases.timer /etc/systemd/system/omniteckno-process-leases.timer
sudo systemctl daemon-reload
sudo systemctl enable --now omniteckno.service
sudo systemctl enable --now omniteckno-process-leases.timer
```

Gunicorn binds only to loopback. Its two workers, 60-second request timeout, access/error output and restart behavior are sized for a small VPS. systemd runs it as a non-root account and applies a read-only filesystem sandbox. The lease timer calls the existing `process_leases` command daily at 00:05 UTC, is persistent across downtime, and uses `flock` to avoid overlapping command runs.

Operations:

```bash
sudo systemctl status omniteckno.service
sudo systemctl restart omniteckno.service
sudo systemctl stop omniteckno.service
sudo journalctl -u omniteckno.service -f
sudo systemctl list-timers omniteckno-process-leases.timer
sudo journalctl -u omniteckno-process-leases.service --since today
```

## 7. Nginx and HTTPS (VPS-only)

Install the rate-limit and proxy header snippets. Start with the HTTP-only bootstrap site so Nginx can serve the ACME challenge before certificate paths exist:

```bash
sudo install -o root -g root -m 0644 deploy/nginx/10-omniteckno-rate-limit.conf /etc/nginx/conf.d/10-omniteckno-rate-limit.conf
sudo install -d -o root -g root -m 0755 /etc/nginx/snippets
sudo install -o root -g root -m 0644 deploy/nginx/omniteckno-proxy-headers.conf /etc/nginx/snippets/omniteckno-proxy-headers.conf
sudo install -o root -g root -m 0644 deploy/nginx/omniteckno-http-bootstrap.conf /etc/nginx/sites-available/omniteckno
sudo ln -s /etc/nginx/sites-available/omniteckno /etc/nginx/sites-enabled/omniteckno
sudo nginx -t
sudo systemctl reload nginx
```

Create `/var/www/certbot`, then issue the certificate with the real domain:

```bash
sudo install -d -o root -g www-data -m 0755 /var/www/certbot
sudo certbot certonly --webroot -w /var/www/certbot -d <your-domain>
```

After certificate issuance, replace the bootstrap site with `deploy/nginx/omniteckno.conf`; update its domain, static paths and certificate paths first. The template overwrites `X-Forwarded-Proto` with Nginx’s `$scheme`, sets `X-Forwarded-For` to the socket peer address rather than trusting a client-provided chain, limits login requests at Nginx and preserves API errors by proxying `/api/` without an SPA error fallback. If a trusted load balancer sits in front of Nginx, configure Nginx's real-IP module with only that provider's current source ranges before using client addresses for rate limiting; do not trust arbitrary forwarding headers.

For first certificate issuance, use an HTTP-only bootstrap server block with the supplied ACME challenge path, check/reload that config, then obtain the certificate with Certbot webroot. After the certificate files exist, install the full template. Do not enable the HTTPS server block with placeholder or missing certificate files.

After substituting real paths, validate and reload on the VPS:

```bash
sudo nginx -t
sudo systemctl reload nginx
sudo certbot renew --dry-run
```

The checked-in template has **not** been validated by Nginx in this Windows workspace. Django and Nginx security headers should be checked after deployment. HSTS is not enabled in the template; after HTTPS verification, configure an initial HSTS duration in the production environment, restart the app, verify the response header and browser behavior, then consider subdomains or preload separately.

The application PDF logo is stored under `backend/properties/assets/branding/` and resolved relative to the Python module. Keep that directory in each release; no Windows absolute path or external runtime font fetch is required.

## 8. Firewall, backup and restore (VPS-only)

Allow SSH and public HTTP/HTTPS only. Do not open PostgreSQL or Gunicorn externally:

```bash
sudo ufw allow OpenSSH
sudo ufw allow 'Nginx Full'
sudo ufw enable
sudo ufw status verbose
```

Use a root-owned backup directory with restrictive permissions and a private `PGPASSFILE` (mode `0600`) or another approved secret manager. A custom-format backup can be made without owner/ACL metadata:

```bash
pg_dump --format=custom --no-owner --no-acl --file=/var/backups/omniteckno/omniteckno-$(date -u +%Y%m%dT%H%M%SZ).dump omniteckno_prod
chmod 0600 /var/backups/omniteckno/*.dump
```

Transfer backups encrypted to an off-host location and test restoration periodically. Restore into a **new, empty** database first, with the application stopped or pointed elsewhere:

```bash
createdb --owner=omniteckno_app omniteckno_restore_check
pg_restore --no-owner --no-acl --dbname=omniteckno_restore_check /var/backups/omniteckno/<backup>.dump
```

Verify counts and application behavior before any deliberate database switch. These commands do not drop or overwrite an existing database. Never commit backup files.

## 9. Deployment verification and rollback

After deployment, verify the service is active, `https://<domain>/api/v1/health/` reports healthy, static assets load, React deep links return the app, API errors remain JSON/API responses, secure cookies and CSRF work, login throttling returns the expected 429, authorized PDFs still render, and the lease timer has a recent successful run. Re-run `check --deploy` with the exact production environment. Keep HSTS off until the HTTPS checks are complete.

For rollback, point `/srv/omniteckno/current` to the prior release and restart Gunicorn. Prefer forward-compatible migrations so an older app can operate with the migrated schema. If a schema change cannot be rolled back safely, stop writes and restore the verified backup into a new database, validate it, then switch the environment file to that database; never overwrite the current DB as an automatic rollback. Preserve the failed release and logs for diagnosis.

## Local checks versus VPS-only work

Locally verified in this workspace:

- Django `check`: passed, no issues; `makemigrations --check --dry-run`: passed, no model changes.
- `test accounts properties`: 129 passed. Django destroyed its disposable test database afterward. A simultaneous duplicate invocation encountered that active test database and stopped at Django's prompt without responding or deleting it.
- `collectstatic --dry-run --noinput`: passed and discovered 154 static files without writing the output tree. WSGI import returned `WSGIHandler`.
- Frontend production build: passed, with Vite's main-chunk-size warning. Lint exited successfully with six existing hook warnings in `Applications.jsx` and `Listings.jsx`.
- The built API base path is relative `/api/v1/`. Three `http://localhost` strings come from React Router URL fallback helpers; no localhost/loopback API endpoint appears in the built bundle. The Vite proxy is development-only.
- Production-like `check --deploy`, using synthetic settings and a random non-persisted key: only `security.W004` remains because HSTS is intentionally disabled until HTTPS verification.
- Development counts and financial totals match the recorded baseline. QA's current counts are 3 properties/units/listings/applicants, and its financial sums match the most recent observed totals. The count difference from the older QA note remains unresolved and no records were changed.

The full current npm audit remains unavailable: the official npm registry request fails certificate-chain verification with TLS checks enabled; the system-CA retry did not return an audit result. `pip-audit` is not installed and no new tool was installed. Gunicorn is declared for production but was not installed or run in this Windows workspace. Nginx syntax, systemd startup, TLS certificates, PostgreSQL hardening, firewall behavior, backups/restores and browser behavior require the actual Linux VPS and were not claimed as tested.

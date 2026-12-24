# OmniProperties on an Azure Linux VM

This guide deploys OmniProperties on a real Linux virtual machine with Nginx, Gunicorn, Django and PostgreSQL. It is written as a beginner-friendly sequence and reuses the deployment templates already checked into this repository.

This guide has not been executed against an Azure subscription from this workspace. Treat every command as a deployment instruction, not as evidence that a public deployment already exists.

## 0. What Azure provides

New Azure accounts commonly receive a promotional credit and selected free services for a limited period. The exact offer, VM sizes, regions and billing verification requirements are shown in the Azure portal for the account. Verify the current offer before creating resources:

- [Azure free account](https://azure.microsoft.com/en-us/pricing/purchase-options/azure-account)
- [Azure VM free services](https://azure.microsoft.com/en-us/free/)

This deployment uses one small Ubuntu VM. The smallest free VM sizes have limited memory, so the deployment creates swap and runs a small Gunicorn configuration. It is appropriate for an interview/demo environment, not a production SLA.

## 1. Target architecture

```text
Browser
  |
  | HTTPS
  v
DuckDNS hostname (optional free DNS)
  |
  v
Azure Ubuntu VM
  |-- Nginx :80/:443
  |     |-- React files from frontend/dist
  |     |-- /static/ -> Django static files
  |     `-- /api/ and /admin/ -> 127.0.0.1:8000
  |-- Gunicorn -> Django REST API
  `-- PostgreSQL -> 127.0.0.1:5432

systemd timer -> process_leases management command
```

## 2. Before starting

Have these ready:

1. An Azure account with an active free credit or eligible free VM offer.
2. Access to this Git repository.
3. An SSH key pair. Never upload a private key to Git.
4. A hostname. You may use a domain you own or a free DuckDNS subdomain such as `omniprop-demo.duckdns.org`.
5. A safe place to store the production Django secret and PostgreSQL password.

Do not deploy these files:

```text
.env
.env.qa
.env.rehearsal
.qa-credentials.txt
database dumps
private keys
```

## 3. Create a budget alert first

Azure budgets do not automatically stop every resource, but they warn you before credit is consumed.

1. Open **Cost Management + Billing**.
2. Select the subscription used for the deployment.
3. Create a monthly budget below the available credit.
4. Add email alerts at 50%, 75%, 90% and 100%.
5. Check the **Cost analysis** page after every deployment change.

If you do not want any possible post-credit charge, delete the resource group before the credit expires and verify that no disks, public IPs or snapshots remain.

## 4. Create the Azure resource group

In the Azure Portal:

1. Open **Resource groups**.
2. Select **Create**.
3. Use:

```text
Resource group: omni-properties-rg
Region: a region where the portal marks the selected VM size as free/eligible
```

4. Select **Review + create**.
5. Select **Create**.

Keep all deployment resources in this group so they can be reviewed or deleted together.

## 5. Create the Linux VM

In the Azure Portal:

1. Open **Virtual machines**.
2. Select **Create -> Azure virtual machine**.
3. Select resource group `omni-properties-rg`.
4. Choose a unique VM name, for example:

```text
omni-properties-vm
```

5. Select an Ubuntu LTS image.
6. In **Size**, choose a size explicitly marked free/eligible in your account. Prefer an x86/AMD-compatible small size such as `B1s` when available, because it reduces Python package architecture surprises.
7. Set authentication to **SSH public key**.
8. Enter a Linux username, for example:

```text
azureadmin
```

9. Paste your public key, not your private key.
10. In inbound ports, allow:

```text
SSH (22)
HTTP (80)
HTTPS (443)
```

11. Leave PostgreSQL port `5432` and Gunicorn port `8000` closed.
12. Review the estimated cost and the free-service indicator before creating the VM.
13. Select **Review + create**, then **Create**.

Azure may create a virtual network, network interface, public IP and disk with the VM. Review each resource in the portal and confirm that its pricing is covered by the intended offer.

## 6. Record the public IP and connect

In the VM overview, copy the public IP address.

From PowerShell:

```powershell
ssh azureadmin@<AZURE_PUBLIC_IP>
```

Accept the host fingerprint only after checking that the IP belongs to the VM you created.

Update packages:

```bash
sudo apt update
sudo apt upgrade --yes
```

## 7. Add swap for the small VM

Small free VM sizes can run out of memory while installing Python or building React. Create swap:

```bash
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
free -h
```

## 8. Install operating-system packages

```bash
sudo apt install --yes \
  python3 python3-venv python3-dev build-essential libpq-dev \
  postgresql postgresql-contrib nginx ufw certbot
```

## 9. Create the application account and directories

```bash
sudo useradd --system --home /srv/omniteckno --shell /usr/sbin/nologin omniteckno
sudo install -d -o root -g omniteckno -m 0750 /srv/omniteckno/releases
sudo install -d -o root -g omniteckno -m 0750 /etc/omniteckno
```

## 10. Upload a reviewed release

Create a release directory:

```bash
export RELEASE_ID=release-001
sudo install -d -o root -g omniteckno -m 0750 "/srv/omniteckno/releases/$RELEASE_ID"
```

Copy the reviewed source into that directory using one of these safe methods:

- Clone a repository using a preconfigured SSH deploy key.
- Upload an archive with `scp` from PowerShell.
- Use your approved CI/CD transfer process.

Do not place a Git password or personal access token in a shell command.

After copying the source:

```bash
sudo chown -R omniteckno:www-data "/srv/omniteckno/releases/$RELEASE_ID"
sudo ln -sfn "/srv/omniteckno/releases/$RELEASE_ID" /srv/omniteckno/current
```

## 11. Create PostgreSQL database objects

```bash
sudo -u postgres psql
```

At the PostgreSQL prompt:

```sql
CREATE ROLE omniteckno_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE;
\password omniteckno_app
CREATE DATABASE omniteckno_prod OWNER omniteckno_app;
\q
```

The password is entered interactively and is not placed in shell history.

Do not open PostgreSQL to the internet. The application connects to `127.0.0.1`.

## 12. Create the production environment file

```bash
sudo install -o root -g omniteckno -m 0640 \
  /srv/omniteckno/current/deploy/production.env.example \
  /etc/omniteckno/production.env

sudoedit /etc/omniteckno/production.env
```

Replace every placeholder. The important values are:

```dotenv
DJANGO_ENV=production
DJANGO_DEBUG=False
DJANGO_SECRET_KEY=<new-random-secret-at-least-50-characters>

DJANGO_ALLOWED_HOSTS=omniprop-demo.duckdns.org
CORS_ALLOWED_ORIGINS=https://omniprop-demo.duckdns.org
CSRF_TRUSTED_ORIGINS=https://omniprop-demo.duckdns.org

DB_NAME=omniteckno_prod
DB_USER=omniteckno_app
DB_PASSWORD=<private-postgresql-password>
DB_HOST=127.0.0.1
DB_PORT=5432
DB_CONN_MAX_AGE=60
DB_CONN_HEALTH_CHECKS=True

AUTH_COOKIE_SECURE=True
AUTH_COOKIE_SAMESITE=Lax
SESSION_COOKIE_SECURE=True
CSRF_COOKIE_SECURE=True
SECURE_SSL_REDIRECT=True
DJANGO_TRUST_PROXY_SSL_HEADER=True
SECURE_HSTS_SECONDS=0
```

Generate a secret, then paste it into the file without committing it:

```bash
openssl rand -base64 64
```

## 13. Install Python dependencies

```bash
cd /srv/omniteckno/current/backend
sudo -u omniteckno python3 -m venv venv
sudo -u omniteckno ./venv/bin/python -m pip install --upgrade pip
sudo -u omniteckno ./venv/bin/pip install -r requirements-production.txt
```

## 14. Apply migrations and collect static files

```bash
cd /srv/omniteckno/current/backend
sudo -u omniteckno ./venv/bin/python manage.py check --deploy
sudo -u omniteckno ./venv/bin/python manage.py migrate --noinput
sudo -u omniteckno ./venv/bin/python manage.py collectstatic --noinput
```

## 15. Build the React frontend

The safest option on a small VM is to build locally, then upload the generated `frontend/dist` directory. From PowerShell on your development computer:

```powershell
Set-Location frontend
npm ci
npm run build
scp -r dist azureadmin@<AZURE_PUBLIC_IP>:/tmp/omniteckno-dist
```

On the VM, copy the uploaded build into the active release:

```bash
sudo rm -rf /srv/omniteckno/current/frontend/dist
sudo cp -a /tmp/omniteckno-dist /srv/omniteckno/current/frontend/dist
sudo chown -R omniteckno:www-data /srv/omniteckno/current/frontend/dist
```

If the VM has enough temporary memory, you can build on the VM instead. Install a current Node LTS release first; the Ubuntu repository version may be too old for the Vite version in this project:

```bash
sudo apt install --yes curl
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
sudo apt install --yes nodejs

cd /srv/omniteckno/current/frontend
npm ci
npm run build
```

Do not put secrets in `VITE_*` variables. The application should use the same-origin API path `/api/v1/`.

## 16. Install Gunicorn and systemd services

```bash
sudo install -o root -g root -m 0644 \
  /srv/omniteckno/current/deploy/gunicorn.conf.py \
  /etc/omniteckno/gunicorn.conf.py

sudo install -o root -g root -m 0644 \
  /srv/omniteckno/current/deploy/systemd/omniteckno.service \
  /etc/systemd/system/omniteckno.service

sudo install -o root -g root -m 0644 \
  /srv/omniteckno/current/deploy/systemd/omniteckno-process-leases.service \
  /etc/systemd/system/omniteckno-process-leases.service

sudo install -o root -g root -m 0644 \
  /srv/omniteckno/current/deploy/systemd/omniteckno-process-leases.timer \
  /etc/systemd/system/omniteckno-process-leases.timer

sudo systemctl daemon-reload
sudo systemctl enable --now omniteckno.service
sudo systemctl enable --now omniteckno-process-leases.timer
```

Check the services:

```bash
sudo systemctl status omniteckno.service
sudo systemctl status omniteckno-process-leases.timer
sudo journalctl -u omniteckno.service -n 100 --no-pager
```

Gunicorn must listen only on `127.0.0.1:8000`.

## 17. Configure DNS

Create a DuckDNS subdomain and point it to the Azure public IP:

```text
omniprop-demo.duckdns.org -> <AZURE_PUBLIC_IP>
```

From PowerShell, verify it:

```powershell
Resolve-DnsName omniprop-demo.duckdns.org
```

If the Azure public IP is dynamic, update DuckDNS whenever the VM is restarted or use a small approved DNS update service. A static public IP may have separate Azure pricing, so confirm the cost before reserving one.

## 18. Install the HTTP Nginx bootstrap configuration

```bash
sudo install -m 0644 \
  /srv/omniteckno/current/deploy/nginx/10-omniteckno-rate-limit.conf \
  /etc/nginx/conf.d/10-omniteckno-rate-limit.conf

sudo install -d -o root -g root -m 0755 /etc/nginx/snippets

sudo install -m 0644 \
  /srv/omniteckno/current/deploy/nginx/omniteckno-proxy-headers.conf \
  /etc/nginx/snippets/omniteckno-proxy-headers.conf

sudo install -d -o root -g www-data -m 0755 /var/www/certbot

sudo install -m 0644 \
  /srv/omniteckno/current/deploy/nginx/omniteckno-http-bootstrap.conf \
  /etc/nginx/sites-available/omniteckno

sudo ln -sfn /etc/nginx/sites-available/omniteckno \
  /etc/nginx/sites-enabled/omniteckno
```

Edit the bootstrap file and replace the placeholder `server_name` with:

```text
omniprop-demo.duckdns.org
```

Validate and reload:

```bash
sudo nginx -t
sudo systemctl reload nginx
```

## 19. Obtain the HTTPS certificate

The hostname must already resolve to the VM and TCP port 80 must be reachable.

```bash
sudo certbot certonly \
  --webroot \
  -w /var/www/certbot \
  -d omniprop-demo.duckdns.org
```

## 20. Install the full HTTPS Nginx configuration

```bash
sudo install -m 0644 \
  /srv/omniteckno/current/deploy/nginx/omniteckno.conf \
  /etc/nginx/sites-available/omniteckno

sudoedit /etc/nginx/sites-available/omniteckno
```

Replace all of these placeholders:

```text
properties.example.test
/srv/omniteckno/current
/etc/letsencrypt/live/properties.example.test/
```

Then validate:

```bash
sudo nginx -t
sudo systemctl reload nginx
sudo certbot renew --dry-run
```

## 21. Configure the Ubuntu firewall

```bash
sudo ufw allow OpenSSH
sudo ufw allow 'Nginx Full'
sudo ufw enable
sudo ufw status verbose
```

The only public ports should be 22, 80 and 443. PostgreSQL and Gunicorn stay on loopback.

## 22. Verify the deployment

From the VM:

```bash
curl -I https://omniprop-demo.duckdns.org/
curl https://omniprop-demo.duckdns.org/api/v1/health/
sudo nginx -t
sudo systemctl status omniteckno.service
sudo systemctl list-timers omniteckno-process-leases.timer
```

In a browser, verify:

1. The login page loads over HTTPS.
2. The CSRF cookie is created.
3. The refresh token is an HTTP-only secure cookie.
4. The access token is not stored in localStorage.
5. Login, refresh and logout work.
6. Role and property authorization still work.
7. PDFs download successfully.
8. React deep links work after a browser refresh.
9. API errors remain JSON rather than returning `index.html`.
10. The lease-processing timer has a successful journal entry.

## 23. Back up the database

Create a protected backup directory:

```bash
sudo install -d -o postgres -g postgres -m 0700 /var/backups/omniteckno
```

Create a custom-format backup:

```bash
sudo -u postgres pg_dump \
  --format=custom \
  --no-owner \
  --no-acl \
  --file=/var/backups/omniteckno/omniteckno-$(date -u +%Y%m%dT%H%M%SZ).dump \
  omniteckno_prod
```

Transfer encrypted backups off the VM and periodically test restoring into a new database. Do not overwrite the live database during a restore test.

## 24. Stop all Azure charges when finished

If this is only an interview/demo environment:

1. Take a verified database backup.
2. Stop and deallocate the VM.
3. Delete unused disks, snapshots and public IPs.
4. Delete the resource group when the project is no longer needed.
5. Confirm in **Cost Management -> Cost analysis** that no billable resources remain.

Do not assume that an Azure free credit protects every resource or every network configuration. Always verify the portal's current pricing and remaining credit.

## 25. Existing project references

Use these files as the source of truth for the checked-in deployment configuration:

- [`docs/production-deployment.md`](./production-deployment.md)
- [`deploy/production.env.example`](../deploy/production.env.example)
- [`deploy/gunicorn.conf.py`](../deploy/gunicorn.conf.py)
- [`deploy/nginx/omniteckno.conf`](../deploy/nginx/omniteckno.conf)
- [`deploy/systemd/omniteckno.service`](../deploy/systemd/omniteckno.service)
- [`deploy/systemd/omniteckno-process-leases.timer`](../deploy/systemd/omniteckno-process-leases.timer)

No public Azure deployment has been performed or verified from this repository. Nginx syntax, TLS, Azure billing eligibility, DNS, firewall behavior and browser authentication must be validated on the actual Azure VM.

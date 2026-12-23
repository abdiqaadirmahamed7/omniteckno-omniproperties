# Step 45.4.6 security remediation

## Production configuration

Set these in the deployment environment or a private production environment file; do not place real values in source control:

```text
DJANGO_ENV=production
DJANGO_DEBUG=False
DJANGO_SECRET_KEY=<at-least-50-random-characters>
DJANGO_ALLOWED_HOSTS=<exact-production-hostnames>
SECURE_SSL_REDIRECT=True
SESSION_COOKIE_SECURE=True
CSRF_COOKIE_SECURE=True
AUTH_COOKIE_SECURE=True
SECURE_HSTS_SECONDS=0
SECURE_HSTS_INCLUDE_SUBDOMAINS=False
SECURE_HSTS_PRELOAD=False
DJANGO_TRUST_PROXY_SSL_HEADER=False
```

Production startup rejects a missing or non-false `DJANGO_DEBUG`, a missing/short/placeholder secret, an absent host list, wildcard/localhost/loopback hosts, and the `.env.qa` selector. QA mode is accepted only when `DB_NAME` matches `QA_DATABASE_NAME` and differs from `QA_PROTECTED_DATABASE_NAME`. Development keeps local HTTP and the Vite proxy.

HTTPS redirect and all three secure-cookie settings default on in production and cannot be disabled for cookies. HSTS remains off until deployment operators have verified HTTPS. Do not enable `SECURE_HSTS_INCLUDE_SUBDOMAINS` or `SECURE_HSTS_PRELOAD` by default. See [authentication-security.md](authentication-security.md) for trusted proxy requirements and redirect-loop guidance. A reverse proxy may only be trusted for `X-Forwarded-Proto` when it overwrites that header on all inbound requests.

Before launch, set exact HTTPS CORS and CSRF origins, run `python manage.py check --deploy` with the production environment, verify HTTPS from outside and through the proxy, and then choose an HSTS duration deliberately. The W004 HSTS warning is expected while HSTS is disabled.

## Login throttling

DRF login throttling remains at the existing `LOGIN_RATE_LIMIT` and uses local-memory cache counters. It is per worker and resets on restart. Do not mistake it for distributed protection. Step 46 should add an Nginx request limit for `/api/v1/auth/login/`, retain the DRF limit, and overwrite proxy headers instead of trusting client-supplied forwarding headers. No cache service or proxy dependency was added here.

## QA credential ACLs

QA setup now uses Windows `icacls` to remove inherited permissions and grant access to the current Windows user, Local System, and local Administrators. It fails closed if ACL setup fails. The fixture command does not overwrite an existing `.qa-credentials.txt` file. The existing `.env`, `.env.qa`, and credential file ACLs were reviewed; inherited broad entries were removed from the two environment files. The current user retains full control. The credentials file already had only the current user entry.

Use the ACL verification procedure in [step-45.2.9-auth-qa.md](step-45.2.9-auth-qa.md). The files remain ignored by Git.

## Safe Git inspection before a future commit

Nothing was staged or committed for this remediation. Before a future commit:

```powershell
git status --short
git diff --check
git diff --cached --name-only
git ls-files --others --exclude-standard
git check-ignore -v .env .env.qa .qa-credentials.txt
```

Review every proposed path and staged diff without printing private environment contents. Confirm no environment files, QA credentials, private keys, database dumps/backups, `venv`, `node_modules`, or generated `dist` files are staged. `.gitignore` excludes these local files and artifacts; `.env.example` is the only environment template intentionally allowed.

## Dependency audit limitation

`npm audit` used `https://registry.npmjs.org/` with `strict-ssl=true`. It failed because this machine could not verify the registry certificate chain (`unable to verify the first certificate`). `cafile` is unset. The Node system-CA retry returned a non-diagnostic audit endpoint error. TLS verification was not disabled and no package was changed. A complete current npm audit remains unavailable until the host trust chain is corrected or a trusted CA bundle is supplied.

`pip-audit` is not installed in the project virtual environment. No new auditing package was installed. Existing installed package versions were reviewed against the advisories noted in the Step 45.4 audit, but that is not a complete Python dependency audit.

## QA database discrepancy

The QA database remains unchanged by this step. Read-only inspection found:

- The third property is named `Fictional Property A` and has no unit.
- The third unit (`QA-A102`) belongs to the first QA property, not that third property.
- The third listing (`QA Two-Bedroom Apartment`) belongs to `QA-A102` and is closed.
- The third application references that listing and is `under_review`; its timestamp is later than the two original fixture applications.

The listing/application pattern is consistent with an additional Browse Listings manual verification, but the stored records do not provide enough provenance to attribute it conclusively. In particular, the third property is unlinked from the unit/listing/application chain. No records were changed or removed.

## Verification record

- `python manage.py check`: passed, no issues.
- `python manage.py makemigrations --check --dry-run`: passed, no model changes detected.
- `python manage.py test accounts properties`: passed, 128 tests. Django destroyed the disposable test database afterward. The existing lease reconciliation warning for paid future rent schedules appeared during a test; it did not fail the suite.
- `npm.cmd run build`: passed. Vite retained its existing warning that the main minified chunk exceeds 500 kB.
- `npm.cmd run lint`: passed with six existing hook warnings in `Applications.jsx` and `Listings.jsx`; no frontend files were changed.
- Production-like `manage.py check --deploy` with a synthetic random key: only `security.W004` remains because HSTS is intentionally disabled pending verified HTTPS deployment. HTTPS redirect and secure cookie checks passed.
- The dev database still has counts `2/5/5/4/2/3/3/5/13/5/13/5/4/12` for Property, Unit, Listing, Applicant, Tenant, Lease, Deposit, DepositTransaction, RentSchedule, RentPayment, Invoice, Receipt, MaintenanceRequest and MaintenanceUpdate. Deposit transaction total is `750.00`, rent payments `562.90`, invoice originals `3000.00`, and receipt payments `562.90`.
- QA counts remain `3/3/3/3/2/2/2/2/8/2/8/2/2/2` in the same order; financial totals remain `200.00`, `200.00`, `6746.77` and `200.00`. QA still differs from an earlier note that recorded two properties, units, listings and applicants; no records were altered to reconcile that discrepancy.
- `npm audit` could not complete because of the local registry certificate-chain failure. No package changes were made.

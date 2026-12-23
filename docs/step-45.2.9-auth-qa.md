# Step 45.2.9 — disposable authorization QA environment

## Isolation and setup

The QA environment is explicitly `DJANGO_ENV=qa`; settings verify that `DB_NAME` matches `QA_DATABASE_NAME` and differs from `QA_PROTECTED_DATABASE_NAME`. A QA environment file cannot be selected while production mode is active.

The disposable PostgreSQL database is `omniteckno_auth_qa_1221`; the protected existing development database is `omni_db`. The active database was checked before creation, and the QA database was confirmed absent. Django’s settings accept `OMNI_ENV_FILE` so the QA process loads `.env.qa` instead of `.env`. The QA env file is ignored by Git and contains a generated local Django signing key plus the existing local PostgreSQL connection values, with only `DB_NAME` changed to the QA database. It is not a production credential store.

The management command `prepare_auth_qa` refuses to seed unless the selected database exactly equals `QA_DATABASE_NAME`, differs from `QA_PROTECTED_DATABASE_NAME`, and has no users, properties, or units. It seeds within a database transaction. It creates two unrelated property scopes and uses the lease activation, rent payment, deposit transaction, and tenant maintenance API paths to build valid operational fixtures. A second invocation refuses to proceed because the QA database is no longer empty.

## Fictional QA accounts

QA credentials are written without printing their values. On Windows, generation removes inherited ACL entries and grants full control only to the current Windows user, Local System, and local Administrators. Generation fails closed if ACL protection fails, and the fixture command refuses to overwrite an existing credentials file.

Verify the ACLs without displaying credential values:

```powershell
foreach ($path in @('.env', '.env.qa', '.qa-credentials.txt')) {
    if (Test-Path -LiteralPath $path) {
        icacls $path
        (Get-Acl -LiteralPath $path).Access |
            Format-Table IdentityReference, FileSystemRights, IsInherited -AutoSize
    }
}
```

To restrict existing files while retaining access for the current user:

```powershell
$currentUser = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
foreach ($path in @('.env', '.env.qa', '.qa-credentials.txt')) {
    if (Test-Path -LiteralPath $path) {
        icacls $path /inheritance:r /grant:r "${currentUser}:(F)" '*S-1-5-18:(F)' '*S-1-5-32-544:(F)'
        if ($LASTEXITCODE -ne 0) { throw "Could not protect $path" }
    }
}
```

The database contains `qa_admin`; owners `qa_owner_a` and `qa_owner_b`; managers `qa_manager_a` and `qa_manager_b`; and tenants `qa_tenant_a` and `qa_tenant_b`. Owner A owns Fictional Property A and assigns Manager A; Owner B owns Fictional Property B and assigns Manager B. Each property has one fictional unit (now occupied through its active lease), published listing, approved application, linked active tenant, generated rent schedules/invoices, a rent payment/receipt, a partially paid deposit, and a tenant maintenance request.

Passwords are separately generated and written to the ignored `.qa-credentials.txt` file. The command never prints them. To view them locally, run `Get-Content -LiteralPath .qa-credentials.txt` from the repository root. Keep that output private; remove the credentials file manually when it is no longer needed. The login throttle remains `5/minute`, so leave at least one minute between groups of five login attempts from the same browser/IP.

## First-time setup and backend startup (PowerShell)

The local database and `.env.qa` have already been prepared. For a fresh local checkout, after verifying the target does not exist and creating that database with the existing local PostgreSQL role, generate the ignored environment file from the existing `.env` without displaying database credentials:

```powershell
Set-Location 'C:\Users\Abdul Nasir\omniteckno-challenge'
& .\backend\venv\Scripts\python.exe .\backend\prepare_auth_qa_env.py
```

Then run migrations and seed once against the explicitly selected database:

```powershell
Set-Location 'C:\Users\Abdul Nasir\omniteckno-challenge\backend'
$env:OMNI_ENV_FILE = (Resolve-Path '..\.env.qa').Path
.\venv\Scripts\python.exe manage.py check
.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py prepare_auth_qa
```

The QA database is already migrated and seeded. For normal startup, use:

```powershell
Set-Location 'C:\Users\Abdul Nasir\omniteckno-challenge\backend'
$env:OMNI_ENV_FILE = (Resolve-Path '..\.env.qa').Path
.\venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

`prepare_auth_qa` was already run once for the prepared database. Do not rerun it against this populated database; it will intentionally refuse. The Vite development proxy forwards `/api/v1/` to `127.0.0.1:8000`; run the frontend separately with `npm.cmd run dev -- --host localhost` from the `frontend` folder and browse to `http://localhost:5173`. The credentials file is ignored by Git; on Windows, restrict its ACL before viewing it with `icacls .qa-credentials.txt /inheritance:r /grant:r "$($env:USERNAME):(F)"`.

## Browser authorization checklist

Use the temporary credentials locally, not in source code or shared logs.

1. **Administrator (`qa_admin`):** lands on Dashboard; sees both properties; dashboard and occupancy reports cover both scopes; can open PDFs for both properties.
2. **Owner A/B:** lands on Dashboard; sees only the corresponding property and its records; can open its invoice/receipt PDFs; direct detail access to the other property returns not found; cannot operate on the other property's leases or maintenance records.
3. **Manager A/B:** lands on Dashboard; sees only the assigned property, not properties owned by the other owner; authorized dashboard/report/PDF access works only within the assigned scope.
4. **Tenant A/B:** lands on Rent & Payments; sees only their linked lease, deposit, rent schedule, invoice, receipt, and maintenance request; can download only their own invoice/receipt PDFs; cannot open the other tenant’s records or use payment/deposit management actions.
5. **Tenant maintenance:** submit a maintenance request for the tenant’s own active lease and verify it appears in their history. Attempting another tenant’s unit/lease should be rejected. Manager workflow buttons/routes must remain unavailable to tenants.
6. **Role-only pages:** tenants should be denied Dashboard, Properties, Units, Availability, Listings, Renewal Alerts, and Occupancy Reports by direct URL, even if a link is typed manually.
7. **Authentication:** after one role signs out, sign in as another. Confirm the expected landing/sidebar changes and that a role switch does not retain the previous user’s visible records.

Backend authorization is authoritative; navigation visibility alone is not a security check. Browser checks have not been performed by this setup task.

## Restore the original development database

Stop the QA Django server with `Ctrl+C`. In the same PowerShell session, clear the selector before starting the original configuration:

```powershell
Remove-Item Env:OMNI_ENV_FILE -ErrorAction SilentlyContinue
.\venv\Scripts\python.exe manage.py check
.\venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Without `OMNI_ENV_FILE`, Django loads the existing root `.env` and returns to its original `DB_NAME`. The QA database is deliberately retained; this procedure does not drop or delete any database. To switch again, stop Django and set `OMNI_ENV_FILE` back to the QA file.

## Verified database boundary

The QA database was confirmed selected before its migrations and seed. The original database row counts matched the previously recorded local demo counts after preparation: Properties 2, Units 5, Listings 5, Applications 4, Tenants 2, Leases 3, Deposits 3, Deposit transactions 5, Rent schedules 13, Rent payments 5, Invoices 13, Receipts 5, Maintenance requests 4, and Maintenance updates 12. The disposable QA data resides in a different database.

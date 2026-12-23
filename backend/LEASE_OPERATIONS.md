# Lease lifecycle operations

Leases activated before their start date are stored as `active` scheduled leases. They do not change unit availability until the start date. The `process_leases` management command must run daily to expire leases whose end date has passed and mark units occupied for leases that have become effective. The command is idempotent and takes a row lock per unit.

## Linux deployment schedule

Run the command once daily after midnight in UTC. For a cron deployment, configure the service account's crontab with the deployed paths:

```cron
CRON_TZ=UTC
5 0 * * * cd /srv/omniteckno/backend && /srv/omniteckno/backend/venv/bin/python manage.py process_leases >> /var/log/omniteckno/process-leases.log 2>&1
```

Replace `/srv/omniteckno` with the deployment directory and ensure the service account can write the log file. Monitor the command output for maintenance conflicts; it leaves a maintenance unit unchanged and reports the conflict for follow-up.

Manual execution from the backend directory:

```powershell
.\venv\Scripts\python.exe manage.py process_leases
```

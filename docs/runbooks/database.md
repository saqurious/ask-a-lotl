# Runbook: the database

**Alerts:** `lotl-database-down`, `lotl-database-storage`. Also use this when `/v1/explorations` answers 503.

## Find the cause

In Application Insights, open **Logs**:

```kusto
traces | where timestamp > ago(1h) and message has "database" | order by timestamp desc | project timestamp, message
```

For the error behind "could not open the database", run `az webapp log tail --resource-group rg-ask-a-lotl-staging --name <app>`.

| What you see | Cause | Do this |
|---|---|---|
| The server shows **Stopped** in the portal | It was stopped to save money, or by the subscription | Start it. The app reconnects on the next request |
| Name not resolved, or a timeout | The app is not using the private network | Run `.\scripts\deploy.ps1 -AlertEmail you@example.com` again |
| Password or token authentication failed | The app's identity is not the server's Entra administrator | Run the deploy script again. A new web app has a new identity |
| Storage alert | The disk is more than 80% full | Storage grows by itself; check what is filling it |

## What users see meanwhile

The page loads, but new maps and saved explorations fail with a message. Nothing needs restarting once the database is back.

## Saving money

The server can be stopped in the portal when nobody is testing. Storage is still billed, and Azure starts it again after 7 days.

## Restoring

Backups are kept for 7 days. A restore creates a new server; point-in-time restore is under **Backup and restore** in the portal. A restored server needs the private network and the app's administrator entry before the app can use it.

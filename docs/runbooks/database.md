# Runbook: the database

**Alert:** `lotl-health` with problem "database unavailable". Also use this when `/v1/explorations` answers 503.

## Find the cause

Run `az webapp log tail --resource-group rg-ask-a-lotl-staging --name <app>`, then open `/v1/explorations`. The error is logged after "could not open the database".

| What you see | Cause | Do this |
|---|---|---|
| Error 40613, then it works | The database was paused and was waking | Nothing. The app retries for about 100 seconds |
| A message about the monthly free allowance; the database shows **Paused** | The month's 100,000 vCore-seconds are used up | Wait for the 1st, or switch the database to paid use in the portal (it then charges) |
| "Login failed for user '<token-identified principal>'" | The app's identity is not an administrator of the server | Server **Microsoft Entra ID** in the portal: the administrator is the group `sec-grp-ask-a-lotl-admins`. Check the web app is a member of the group. A new web app has a new identity; a full run of the deploy script adds it |
| "Client with IP address ... is not allowed" | The app's outgoing addresses changed, for example after a change of plan | Run `.\scripts\deploy.ps1 -AlertEmail you@example.com` again |
| "Can't open lib 'ODBC Driver 18 for SQL Server'" | The App Service image has no driver | Report it; PostgreSQL (`-Database postgresql -Sku B1`) does not need it |

## The free allowance

In the portal, the database's overview shows the free amount left. Anything that connects wakes it and uses some, including a query editor.

## What users see meanwhile

New maps and saved explorations fail with a message. The first request after a quiet spell takes a minute or two. Nothing needs restarting.

## Restoring

Point-in-time restore is under **Restore** on the database. A restore makes a new database, and only the one named `lotl` is used by the app.

## PostgreSQL, if used instead

Alerts `lotl-database-down` and `lotl-database-storage`. A **Stopped** server needs starting. A timeout means the app is not on the private network: run the deploy script again with `-Database postgresql -Sku B1`.

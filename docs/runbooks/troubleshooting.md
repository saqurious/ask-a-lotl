# Runbook: Azure troubleshooting

As of 24 December 2026. For more detail see `database.md`, `sign-in.md` and `admin.md`.

## Azure resources

| Resource | Name |
|---|---|
| Resource group | `rg-ask-a-lotl-staging` |
| Web app (Free F1, Belgium Central) | `app-lotl-staging-sxxje4oib25uq` |
| SQL server and database | `sql-lotl-...`, database `lotl` |
| Application Insights | `appi-lotl-staging` |
| Log Analytics workspace | `log-lotl-staging` |
| Alert rule | `lotl-health` |

## Links to check

| Question | Link | Good result |
|---|---|---|
| Is the app running? | https://app-lotl-staging-sxxje4oib25uq.azurewebsites.net/healthz | `"status":"ok"` (does not check the database) |
| Do sign-in and the database work? | https://app-lotl-staging-sxxje4oib25uq.azurewebsites.net/v1/me | Your name and `"admin":true` |
| How did the last deployment go? | https://app-lotl-staging-sxxje4oib25uq.scm.azurewebsites.net/api/deployments/latest | `"status":4` (3 = failed, 1 = building) |
| What is my public IP? | https://api.ipify.org | Your address, for access rules |

## Commands (PowerShell)

```powershell
# Deployment log
az webapp log deployment show -n app-lotl-staging-sxxje4oib25uq -g rg-ask-a-lotl-staging

# Live app log
az webapp log tail -n app-lotl-staging-sxxje4oib25uq -g rg-ask-a-lotl-staging

# Restart the app
az webapp restart -n app-lotl-staging-sxxje4oib25uq -g rg-ask-a-lotl-staging

# Deploy code changes only (from the project folder)
powershell -ExecutionPolicy Bypass -File .\scripts\deploy.ps1 -CodeOnly
```

## App errors

Application Insights, Logs (KQL mode):

```kusto
exceptions
| where timestamp > ago(1h)
| order by timestamp desc
| project timestamp, type, outerMessage, innermostMessage
| take 5
```

Log Analytics workspace, Logs:

```kusto
AppExceptions
| where TimeGenerated > ago(1h)
| order by TimeGenerated desc
| project TimeGenerated, ExceptionType, OuterMessage, InnermostMessage
| take 5
```

## Problems seen and their fixes

| What you see | Cause | Fix |
|---|---|---|
| "The database could not be opened", or "Login failed for user '<token-identified principal>'" | SQL does not accept the web app as its Microsoft Entra admin | SQL server, Microsoft Entra ID, Set admin: the web app. Save, then restart the web app |
| "Internal Server Error" at `/v1/me`; the page says "The API is not responding" | On 24 December: database sign-in failed after the app had started | Run the error query, then apply the fix above |
| `403 Ip Forbidden` from the log stream or a deployment | The `.scm` site blocks your IP address | Web app, Networking, Public network access, Advanced tool site. Untick "Use main site rules", add an Allow rule for your IP with `/32` |
| `HTTP_502` or `HTTP_504` from `az webapp deploy` | Azure stopped waiting for the reply; the build may carry on | The script now waits for the build. If it has already stopped, watch `/api/deployments/latest` and don't start another until it shows 4 or 3. Then run the script again, which restarts the app, checks sign-in and lifts the IP limit |
| "Failed to resolve ... 'exceptions'" | The query ran in the Log Analytics workspace | Use `AppExceptions` |
| Black cluster map | The computer is in dark mode | Fixed in the code on 24 December; needs a deployment |

Changing the SQL admin to browse tables cuts off the app. A group as admin can take hours to apply to it.

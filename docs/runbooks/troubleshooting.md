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

## Language model errors

The page says "Language model unavailable". The reason is logged as a trace, so the queries above do not show it. Run this in Application Insights, Logs (entries can take a few minutes to appear):

```kusto
traces
| where timestamp > ago(1h)
| where message startswith "model call failed" or message startswith "gap call"
| order by timestamp desc
| project timestamp, message
| take 5
```

In the Log Analytics workspace, use `AppTraces`, `TimeGenerated` and `Message`. For the live log, use `az webapp log tail` (above) and repeat the search. When running locally, read the terminal that runs the API.

| In the message | Check |
|---|---|
| `HTTP 401` or `403` | The API key is wrong, expired or belongs to another provider |
| `HTTP 404` | The model name or the base URL |
| `HTTP 429` | The provider's rate limit or credit |
| `Cannot reach the LLM endpoint` | The base URL. A `localhost` address does not work from Azure |
| `LLM_MODEL is not set` | Set the model on the Admin page, or in `.env` locally |

Remove any key before sharing a log line.

## Deployment refused with HTTP_403

`az webapp deploy` fails with `HTTP_403` and a page titled "Web App - Unavailable". The `.scm` site refused the upload, so the previous version keeps running.

1. Check that the app is `Running` and its usage is `Normal`:

   ```powershell
   az webapp show -n app-lotl-staging-sxxje4oib25uq -g rg-ask-a-lotl-staging --query "{state:state, usage:usageState}" -o table
   ```

2. Check the access rules against your IP address (`Invoke-RestMethod https://api.ipify.org`). While `scmIpSecurityRestrictionsUseMain` is `true`, the `.scm` rules listed are ignored and the main site's rules apply:

   ```powershell
   az webapp config access-restriction show -n app-lotl-staging-sxxje4oib25uq -g rg-ask-a-lotl-staging -o jsonc
   ```

3. Open `https://app-lotl-staging-sxxje4oib25uq.scm.azurewebsites.net/api/deployments/latest` in a browser. If it shows text starting with `{`, deploy again.
4. If it shows a 403 page, give the `.scm` site its own rules, check that they allow your IP address, wait a minute and deploy again. A full deploy sets this back to the main site's rules.

   ```powershell
   az webapp config access-restriction set -n app-lotl-staging-sxxje4oib25uq -g rg-ask-a-lotl-staging --use-same-restrictions-for-scm-site false
   ```

## Problems seen and their fixes

| What you see | Cause | Fix |
|---|---|---|
| "The database could not be opened", or "Login failed for user '<token-identified principal>'" | SQL's Microsoft Entra admin is not the group, or the web app is not a member of it | SQL server, Microsoft Entra ID: the admin is `sec-grp-ask-a-lotl-admins`. Microsoft Entra ID, Groups, the group, Members: the web app is listed. Then restart the web app. A new member can take up to a day |
| "Something went wrong in the API" | A fault that is not the database | Run the error query and read the newest entry |
| `403 Ip Forbidden` from the log stream or a deployment | The `.scm` site blocks your IP address | Web app, Networking, Public network access, Advanced tool site. Untick "Use main site rules", add an Allow rule for your IP with `/32` |
| `HTTP_502` or `HTTP_504` from `az webapp deploy` | Azure stopped waiting for the reply; the build may carry on | The script now waits for the build. If it has already stopped, watch `/api/deployments/latest` and don't start another until it shows 4 or 3. Then run the script again, which restarts the app, checks sign-in and lifts the IP limit |
| "Failed to resolve ... 'exceptions'" | The query ran in the Log Analytics workspace | Use `AppExceptions` |
| Black cluster map | The computer is in dark mode | Fixed in the code on 24 December; needs a deployment |

The SQL admin is the group `sec-grp-ask-a-lotl-admins`, which the deploy script sets on every full run. To browse tables, add your account to the group rather than changing the admin, which cuts off the app.

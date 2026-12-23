# Ask-a-Lotl: low-cost plan (3 users)

23 December 2026. Status: step 1 done; steps 2 and 3 ready to deploy. Prices are list-price estimates in USD (mostly East US); Belgium Central was not confirmed.

## Cost

| Item | Before step 1 | Planned |
|---|---|---|
| App Service plan | P0v3, ~$60 | F1 Free, $0 |
| Database | none deployed | Azure SQL Database free offer, $0 |
| Log alerts | ~$6.50 (five rules) | ~$0.50-0.70 (one rule, every 15 minutes) |
| Key Vault, Application Insights, logs | ~$0 | ~$0 (within 5 GB of logs) |
| Model (OpenAI) | under $1 | under $1 |
| **Month** | **~$66** | **about $1** |

With B1 in place of F1, add ~$13. Model cost assumes a few hundred maps a month at about $0.003 each.

## The free database

- 100,000 vCore-seconds, 32 GB of data and 32 GB of backups a month, with no end date.
- While awake it uses at least about 0.68 vCores, so the allowance is about 40 hours awake a month.
- It pauses when idle. Microsoft's page says after 15 minutes; recent deployment reports say Azure applies 60. At 60, the allowance covers about 40 separate visits a month; at 15, about 160. Check the delay in the portal after deploying.
- Set to pause at the limit, it is never billed. It is then unavailable until the next month.

## Step 1: free plan and one alert (no code)

Run from the project folder, signed in with `az login`:

    powershell -ExecutionPolicy Bypass -File .\scripts\ramp-down.ps1

It lists what exists, asks before changing anything, creates the `lotl-health` alert, deletes the five old rules and moves the app to F1. It never deletes a database.

- If Azure refuses F1, run it with `-Sku B1` (~$13 a month).
- `-RemoveAlerts` deletes every log alert, to pause the project at about $0. Running the script again without it brings the alert back (add `-AlertEmail` if it asks).

## Step 2: Azure SQL and low-cost defaults

Run from the project folder, signed in with `az login` (needs uv and Node.js):

    powershell -ExecutionPolicy Bypass -File .\scripts\deploy.ps1 -AlertEmail you@example.com

It shows what it will create and asks first. Then it creates the free database, builds the web app, deploys it with the API and checks both.

- The API serves the web app, so there is one free host and one address. Only the IP address allowed at deployment gets in.

- Plan F1 (B1 is kept if already in use), no private network, budget 10 a month, model spending cap $0.50 a day.
- Belgium Central does not offer the free database to this subscription, so the script picks a nearby EU region for the SQL server. The app stays in Belgium Central. `-SqlLocation` overrides the choice.
- If the build runs out of time on F1, run with `-Sku B1`, then `ramp-down.ps1`.
- PostgreSQL only if asked for: `-Database postgresql -Sku B1`.

Local development stays on SQLite.

## Step 3: let the three users in

Run the step 2 command once with `-SignIn`:

    powershell -ExecutionPolicy Bypass -File .\scripts\deploy.ps1 -AlertEmail you@example.com -SignIn

- Open the app and sign in first, then share the link. Anyone with it can sign in with a Microsoft account; the first three accounts get a place, and the first is the owner, who can remove the others.
- App Service built-in sign-in with Microsoft Entra: $0. Its client secret is kept in Key Vault; reading it costs a fraction of a cent.
- Saved topics are kept per signed-in person.
- The single-IP restriction is removed once sign-in is seen to work.
- Details and problems: `docs/runbooks/sign-in.md`.

This replaces Entra External ID in the design for the beta. Sign-in has not run on Azure yet.

## What we give up

- **F1:** 60 CPU minutes a day, a slow first request after idle time, no SLA, no deployment slots.
- **Private database network:** F1 cannot join one. The database has a public address, limited by its firewall and Entra sign-in.
- **Speed after a pause:** the first request waits while the database wakes.

## Risks to check

- SQL Server could not be run in the build environment, so the first real test is on Azure.
- The free offer may not be available to every subscription or region.
- The pause delay (above) decides how far the free allowance goes.

## Sources

- Free plan limits: https://azure.microsoft.com/en-us/pricing/details/app-service/linux/
- Log alert prices: https://www.usage.ai/blogs/azure/monitor-pricing/
- Azure SQL free offer: https://learn.microsoft.com/en-us/azure/azure-sql/database/free-offer
- Free offer FAQ: https://learn.microsoft.com/en-us/azure/azure-sql/database/free-offer-faq
- Billing while awake: https://fastero.com/blog/azure-sql-database-pricing
- Azure SQL free tier limits: https://github.com/MicrosoftDocs/sql-docs/blob/live/azure-sql/database/free-tier.md
- Pause delay refused other than default: https://github.com/david-acm/hoss/pull/42
- ODBC driver in the App Service Python image: https://github.com/microsoft/Oryx/blob/main/images/runtime/python/install-dependencies.sh

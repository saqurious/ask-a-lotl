# Runbook: the Admin page

The owner changes the app's settings in the app itself: choose **Admin** in the menu. Nobody else sees it, and the API refuses everyone else. The owner is the first account that signed in. On your own machine, without sign-in, you are the owner.

## What you can change

| Group | Settings |
|---|---|
| Language model | Address, name, reasoning effort, context size, calls at once, API key |
| Spending | Daily limit, price per million input and output tokens |
| Paper search | Earliest publication year, OpenAlex key |
| People | Number of places |
| Alerts | Pause email alerts |

The database address, sign-in and monitoring settings are not on the page. A wrong value there would lock everyone out or let everyone in.

## Where a change is kept

`.env` on your machine, and the app settings on Azure, give the **defaults**. What you save on the page is stored in the database and replaces the default, with no restart. The page does not edit `.env`, and a new deployment does not undo your changes. **Use default** removes one.

## Pausing alerts

The switch pauses the `lotl-health` alert rule in Azure Monitor, and applies at once. Budget warnings are not affected. It stays paused until you switch it back, also through a new deployment. Most problems that happen while it is paused are not reported later, because each check looks back 20 minutes (token use: a day). The workbook still shows them.

It needs one full run of `deploy.ps1`, which lets the app change that rule. On your own machine there are no alerts, so the switch is greyed out.

## Keys

- A key can be replaced, never read back.
- A new model address needs its key, entered at the same time, so that a key is never sent to the wrong provider.
- The OpenAlex key is tried with OpenAlex before it is saved. The model key is not tried: make a map after changing it.
- On Azure a new key is stored in Key Vault (`llm-api-key`, `openalex-api-key`). The app may write those two secrets and no others. A full run of `deploy.ps1` sets this up; `-CodeOnly` does not.
- On your machine a key saved on the page is stored in the local database (`.cache/lotl.db`), unencrypted, like `.env`.
- If you changed the model address on the page, choose **Use default** there before you run `deploy.ps1 -UpdateSecrets`. Otherwise the key that script asks for is sent to the address you chose.

## Problems

| What you see | Cause and action |
|---|---|
| No **Admin** in the menu | You are not the owner: check which account you are signed in with. |
| "Keys cannot be changed here yet" | Run `deploy.ps1` without `-CodeOnly`. |
| "Key Vault refused the request" | The permission is new and can take a few minutes. Save again, with the keys. |
| "Language model unavailable" after a change | Check the model name, address and key, or choose **Use default**. |
| The daily limit is reached too soon or too late | The two prices do not match the model. |

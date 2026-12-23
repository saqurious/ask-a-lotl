# Runbook: sign-in

App Service signs people in with Microsoft Entra before a request reaches the app. Only people assigned to the application may sign in. `scripts/deploy.ps1` sets this up.

## Add someone

    powershell -ExecutionPolicy Bypass -File .\scripts\deploy.ps1 -AlertEmail you@example.com -Users new.person@example.com

Someone outside your tenant gets an invitation email from Microsoft and must accept it first. Check the junk folder.

## Remove someone

Entra admin center (https://entra.microsoft.com), Enterprise applications, "Ask-a-Lotl rg-ask-a-lotl-staging", Users and groups. Select them and choose Remove. A session already open lasts until it expires; restart the web app to end it sooner. Their saved topics stay in the database.

## Problems

| What you see | Cause and action |
|---|---|
| AADSTS50105, not assigned to a role | The account is not on the list. Add it with `-Users`, and check they signed in with that account. |
| AADSTS50020, account does not exist in tenant | The invitation was not accepted, or another account is signed in. Try a private window. |
| "Need admin approval" | Consent is missing. Run `deploy.ps1` again. |
| AADSTS700213 or 70021, no matching federated identity | The new trust can take a few minutes. Try again; if it stays, run `deploy.ps1` again. |
| Microsoft asks for the Authenticator app | Your tenant's security defaults require it. |
| "Sign-in is switched off on this server" | Authentication was turned off on the web app. Run `deploy.ps1` again. |
| "You are signed out" | The session ended. Reload the page. |

## How it is protected

- The application requires assignment, so other accounts in the tenant are refused by Entra.
- The API refuses requests without the identity headers App Service adds, and all of them if App Service says sign-in is off.
- `/healthz` answers without signing in.
- There is no client secret. The app proves itself to Entra with a user-assigned managed identity.
- While a deployment runs, the app is limited to your IP address; the script lifts this only after an anonymous request is refused.

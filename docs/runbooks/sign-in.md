# Runbook: sign-in

App Service signs people in with Microsoft before a request reaches the app. Any Microsoft account, work or personal, can sign in. The app has three places; the first accounts to sign in take them.

## Turn it on

    powershell -ExecutionPolicy Bypass -File .\scripts\deploy.ps1 -AlertEmail you@example.com -SignIn

Then open the app and sign in **before** you share the link: the first account in is the owner. Later runs keep sign-in on without `-SignIn`.

## Invite someone

Send them the link. They sign in with their own Microsoft account and accept what Microsoft asks (name and email address). Someone with no Microsoft account can make one for any email address on that screen.

## Remove someone, or let them back in

Sign in as the owner. Under your name, open **People**, then choose **Remove** or **Let back in**. Removing takes effect at their next action and frees their place. Their saved topics are kept.

A removed account cannot take a place again. The owner cannot be removed. If a stranger takes a place, remove them.

Each account is a separate place, so someone who signs in with a work account and then a personal one uses two.

## Change the number of places

Sign in as the owner and change **Places** on the Admin page (`admin.md`). The starting value is `maxUsers` in `infra/params/staging.bicepparam`.

## The secret

The app proves itself to Entra with a client secret in Key Vault (`sign-in-secret`) that lasts a year. A full deploy in its last two months renews it. After it has expired, sign-in fails until you run the deploy script again. Note the date the script prints when it stores one.

## Problems

| What you see | Cause and action |
|---|---|
| "No place is free" | Three accounts have places, or the owner removed this one. |
| AADSTS7000215 or 7000222, invalid or expired secret | Run `deploy.ps1` again. If it says nothing about a secret, add `-UpdateSecrets` (it asks for the API keys too; see `admin.md` first if you changed the model address there). |
| AADSTS50020, account does not exist in tenant | The application still accepts your tenant only. Run `deploy.ps1` again. |
| "Need admin approval" | The person's school or company does not let them accept apps from unverified publishers. Use a personal Microsoft account, or ask their administrator. |
| "Sign-in is switched off on this server" | Authentication was turned off on the web app. Run `deploy.ps1` again. |
| "You are signed out" | The session ended. Reload the page. |

## How it is protected

- Without a place, the API refuses every request that reads, changes or generates anything.
- The API refuses requests without the identity headers App Service adds, and all of them if App Service says sign-in is off.
- The app stores each person's sign-in name, so the owner can tell who holds a place.
- `/healthz` answers without signing in.
- While a deployment runs, the app is limited to your IP address; the script lifts this only after an anonymous request is refused.

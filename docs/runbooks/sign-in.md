# Runbook: sign-in

App Service signs people in with Microsoft, and with Google once you add it. Any Microsoft account, work or personal, and any Google account can sign in. The app has three places, shared between both; the first accounts to sign in take them.

## Turn it on

    powershell -ExecutionPolicy Bypass -File .\scripts\deploy.ps1 -AlertEmail you@example.com -SignIn

Then open the app and sign in **before** you share the link: the first account in is the owner. Later runs keep sign-in on without `-SignIn`.

## Add Google

First, in [Google Cloud Console](https://console.cloud.google.com/):

1. Create a project, for example `ask-a-lotl`.
2. Open **Google Auth Platform** and get started: app name, your support email, audience **External**, your contact email.
3. Under **Data access**, add the scopes `openid`, `.../auth/userinfo.email` and `.../auth/userinfo.profile`, and nothing else.
4. Under **Clients**, create a client of type **Web application**:
   - Authorised JavaScript origin: the app's address, for example `https://<app-name>.azurewebsites.net`
   - Authorised redirect URI: the same address followed by `/.auth/login/google/callback`
5. Copy the **Client ID** and the **Client secret**. Google shows the secret in full only when it is created.
6. Under **Audience**, choose **Publish app**. While it is in testing, only the test users you list can sign in.

Then deploy with the client ID. The script asks for the secret and keeps it in Key Vault:

    powershell -ExecutionPolicy Bypass -File .\scripts\deploy.ps1 -AlertEmail you@example.com -SignIn -GoogleClientId <client id>

Later runs keep Google on without `-GoogleClientId`. `-NoGoogle` turns it off. People who signed in with Google can then no longer get in, but keep their places until the owner removes them under **People**. Don't turn it off if the owner signed in with Google.

To replace the secret, create a new one in Google Cloud Console and run the script with `-UpdateSecrets`.

## Invite someone

Send them the link. They choose **Continue with Google** or **Continue with Microsoft** and accept what the provider asks (name and email address). Without Google set up, they go straight to Microsoft.

## Remove someone, or let them back in

Sign in as the owner. Under your name, open **People**, then choose **Remove** or **Let back in**. Removing takes effect at their next action and frees their place. Their saved topics are kept.

A removed account cannot take a place again. The owner cannot be removed. If a stranger takes a place, remove them.

Each account is a separate place, so someone who signs in with Google and then with Microsoft, or with a work account and then a personal one, uses two. Use the same account every time; as the owner, this matters most.

## Delete someone's data

When someone asks to have their data deleted, first remove them under **People** if they should not come back. Deleting also forgets that they were removed, so if they still have the link and a place is free, they can sign in again as new.

Then, in the Azure portal, open the `lotl` database, then **Query editor**, and run this with their sign-in name:

    DELETE FROM candidates WHERE user_id IN (SELECT id FROM users WHERE email = N'someone@example.com');
    DELETE FROM explorations WHERE user_id IN (SELECT id FROM users WHERE email = N'someone@example.com');
    DELETE FROM users WHERE email = N'someone@example.com';

## Privacy notice

People read it at `/privacy.html`, without signing in. Its text is in `web/public/privacy.html`. Update it when what the app stores, or the services it sends data to, change (for example, a different model provider).

## After signing out

"Sign out" lands on `/signed-out.html` (`web/public/signed-out.html`), which is open without sign-in. It ends the app's session only; on a shared computer, people also sign out of their Google or Microsoft account.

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
| "You are signed out", or "Sign in to use the app" | The session ended. Reload the page. |
| Google shows `redirect_uri_mismatch` | The redirect URI in Google Cloud Console must be exactly the app's address followed by `/.auth/login/google/callback`. |
| Google says access is blocked, or the app is in testing | Publish the app under **Audience**, or add the person as a test user. |
| Google sign-in fails after choosing an account | The secret does not belong to the client ID. Run the script with `-UpdateSecrets`. |

## How it is protected

- Without a place, the API refuses every request that reads, changes or generates anything.
- The API refuses requests without the identity headers App Service adds, and all of them if App Service says sign-in is off.
- With Google on, App Service lets requests from people who have not signed in reach the app, so that the app can show the two buttons. Only the web page's files and `/healthz` answer them. Strangers' visits use a little of the free plan's daily CPU minutes.
- The app stores each person's sign-in name, so the owner can tell who holds a place.
- `/healthz` answers without signing in.
- While a deployment runs, the app is limited to your IP address; the script lifts this only after an unsigned request is refused and, with Google on, after requests with made-up identity headers are refused too.

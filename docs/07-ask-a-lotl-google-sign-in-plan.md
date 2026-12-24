# Plan: sign in with Google

Status: proposed, 23 December 2026. Nothing in this plan is built yet.

## Goal

People who get the link can sign in with **Google or Microsoft**. Everything else stays as it is: three places, the first account is the owner, and the owner can remove people.

## Approach

Use App Service's built-in authentication, which already handles the Microsoft sign-in, and add Google as a second provider. No sign-in library in the app, no tokens in the browser, no extra Azure cost.

| Option | Verdict |
|---|---|
| Add Google to App Service authentication | **Recommended.** Small change to what exists |
| Microsoft Entra External ID with Google as a social provider (the original design, D6 and D7) | More to set up: a separate external tenant and user flows. Worth it only for email sign-in or many users |
| Google's button in the web app, token checked by the API | Most code, and the app would have to handle tokens and sessions itself |

## How it works

1. A visitor who is not signed in sees a screen with two buttons: **Continue with Google** (`/.auth/login/google`) and **Continue with Microsoft** (`/.auth/login/aad`).
2. App Service signs them in and adds the headers that say who they are and which provider they used.
3. The API accepts `aad` or `google`, stores the person as `entra:<id>` or `google:<id>`, and applies the same three-place limit.

To offer a choice of two providers, App Service must let unsigned requests through to the app ("allow anonymous"). The API then does the refusing. It already refuses every request without the identity headers, and App Service does not let callers set them. The deploy script must prove both before it opens the app (see step 5).

## Your part, in Google Cloud Console

The app has to be deployed first, so that you know its address.

1. Create a project.
2. Under **Google Auth Platform**, set the app name and support email, and choose the **External** audience.
3. Ask only for `openid`, `email` and `profile`. These need no app verification. Brand verification is needed only to show your name and logo.
4. Create a client of type **Web application**:
   - Authorized JavaScript origin: `https://<app-name>.azurewebsites.net`
   - Authorized redirect URI: `https://<app-name>.azurewebsites.net/.auth/login/google/callback`
5. Copy the client ID and the client secret when they are shown.
6. Publish the app (**In production**).

## Build steps

| Step | Change | Done when |
|---|---|---|
| 1. API | `current_user.py` accepts `google`; `engine.py` counts and lists both kinds of account | Tests show a mix of Google and Microsoft accounts shares the three places |
| 2. Web | A sign-in screen when `/v1/me` answers 401 | Screen tests pass, on desktop and phone widths |
| 3. Infrastructure | `app-service.bicep`: Google provider, allow anonymous; `googleClientId` in `staging.bicepparam` (not secret) | Bicep compiles |
| 4. Script | `deploy.ps1` asks once for the Google secret and keeps it in Key Vault | A second run does not ask again |
| 5. Safety check | Before lifting the IP limit, the script confirms that `/v1/me` answers 401 both with no headers and with made-up identity headers | A failed check leaves the app limited to your address |
| 6. Documents | Design, decision log, cost plan, sign-in runbook | They describe both providers |

## Test on Azure

- You sign in first and see **People**.
- A second person signs in with Google and gets a place.
- A fourth account sees "No place is free".
- Removing and letting back in works for a Google account.
- Signing out returns to the two buttons.

## Things to know

- **Accounts are not merged.** Someone who uses Google once and Microsoft once takes two places. Matching them by email address is not safe enough to do automatically.
- **Owner.** The first account to sign in is the owner, whichever provider it uses. Use the same one every time.
- **Privacy notice.** `docs/privacy-notice.md` is empty, and the app stores sign-in email addresses. Write it before you share the link.
- **Order.** Get Microsoft sign-in working on Azure before adding Google, so a failure has one possible cause.

## To decide

Google **as well as** Microsoft (this plan), or Google **instead of** Microsoft? Google only is simpler: no sign-in screen, no anonymous access, and no Microsoft application or yearly secret. The cost is that people without a Google account would need to create one.

## Sources

- https://learn.microsoft.com/en-us/azure/app-service/configure-authentication-provider-google
- https://learn.microsoft.com/en-us/azure/app-service/overview-authentication-authorization
- https://learn.microsoft.com/azure/app-service/configure-authentication-user-identities
- https://developers.google.com/identity/protocols/oauth2/production-readiness/overview

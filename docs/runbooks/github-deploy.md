# Deploy from GitHub to Azure

One-time setup so that a **Run workflow** button on GitHub deploys the code to staging.

| Decision | Choice |
| --- | --- |
| Repository | `saqurious/ask-a-lotl`, public |
| Deploy | By button, from `main` |
| Azure sign-in | OpenID Connect. No Azure password is stored on GitHub |
| Scope | Code only. Infrastructure changes still use `scripts/deploy.ps1` on your laptop |

The workflows are `.github/workflows/ci.yml` (checks) and `deploy-staging.yml` (deploy).

Run the PowerShell blocks in one window, so the variables carry over:

```powershell
$rg   = 'rg-ask-a-lotl-staging'
$app  = 'app-lotl-staging-sxxje4oib25uq'
$id   = 'id-lotl-github'
$repo = 'saqurious/ask-a-lotl'
az login
```

## 1. Before the repository is public

Everything in the history becomes visible, not only the current files.

- `web/public/privacy.html` holds your name and contact email.
- Your commits carry your email address. To hide it in future commits, turn on **Keep my email addresses private** in GitHub's email settings and set `git config user.email` to the address GitHub shows you. Older commits keep the old one.
- The documents name your Azure resources and admin group. These are not passwords.
- `eval/fixtures` and `eval/reports` hold paper details and your review notes. Commit only what you are happy to publish.
- No file named `.env` or `client_secret*.json` was found in the history on 29 December 2026. That check looked at file names only.

Then, on GitHub:

1. **Settings → General → Danger Zone → Change repository visibility → Public.**
2. **Settings → Code security** (or **Advanced Security**): check that secret scanning and push protection are on. If an alert appears, replace that key at its provider. Deleting the file is not enough.
3. **Settings → Actions → General:** set workflow permissions to read-only, and require approval for workflows from all external contributors.

## 2. Create an identity for GitHub in Azure

It may deploy to this web app and nothing else.

```powershell
az identity create -g $rg -n $id -l belgiumcentral

$appId     = az webapp show -g $rg -n $app --query id -o tsv
$principal = az identity show -g $rg -n $id --query principalId -o tsv
az role assignment create --assignee-object-id $principal --assignee-principal-type ServicePrincipal --role "Website Contributor" --scope $appId
```

## 3. Let Azure trust the repository

Azure accepts a GitHub sign-in only if its "subject" matches exactly. Repositories created after 15 July 2026 include the owner and repository ID numbers in it. This works out the right form. It needs the repository to be public.

```powershell
$r = Invoke-RestMethod "https://api.github.com/repos/$repo"
$subject = "repo:$($r.owner.login)@$($r.owner.id)/$($r.name)@$($r.id):environment:staging"
if ([datetime]$r.created_at -lt [datetime]'2026-07-15') { $subject = "repo:$($r.full_name):environment:staging" }
$subject

az identity federated-credential create --name github-staging --identity-name $id -g $rg --issuer https://token.actions.githubusercontent.com --subject $subject --audiences api://AzureADTokenExchange
```

## 4. Create the `staging` environment on GitHub

1. **Settings → Environments → New environment**, named `staging`.
2. **Deployment branches and tags → Selected branches and tags**, add `main`.
3. Optional: add yourself as a **Required reviewer**, to confirm each deploy. Leave **Prevent self-review** off.
4. Add these to the environment. Get the values with the commands below.

| Kind | Name | Value |
| --- | --- | --- |
| Secret | `AZURE_CLIENT_ID` | The identity's client ID |
| Secret | `AZURE_TENANT_ID` | Your tenant ID |
| Secret | `AZURE_SUBSCRIPTION_ID` | Your subscription ID |
| Variable | `AZURE_RESOURCE_GROUP` | `rg-ask-a-lotl-staging` |
| Variable | `AZURE_WEBAPP_NAME` | `app-lotl-staging-sxxje4oib25uq` |

```powershell
az identity show -g $rg -n $id --query clientId -o tsv
az account show --query "{tenant:tenantId, subscription:id}" -o table
```

Do not add the model key, the OpenAlex key or the Google client secret. They stay in Key Vault.

## 5. Let GitHub reach the deployment site

GitHub's build machines have changing IP addresses, so the `.scm` site cannot be limited to yours. Uploads still need an Azure sign-in, because password publishing is off.

```powershell
az webapp config access-restriction set -g $rg -n $app --use-same-restrictions-for-scm-site true
az webapp config access-restriction set -g $rg -n $app --scm-default-action Allow
az webapp config access-restriction show -g $rg -n $app -o json
```

Expect the main rules to allow `Any`, and `scmIpSecurityRestrictionsDefaultAction` to be `Allow`. If `scmIpSecurityRestrictions` still lists your own address or **Deny all**, remove the address rule. On 30 December 2026 the old rules blocked the deploy although `scmIpSecurityRestrictionsUseMain` was `true`.

```powershell
az webapp config access-restriction remove -g $rg -n $app --rule-name myip --scm-site true
```

## 6. Deploy

1. Merge or push your change to `main`.
2. **Actions → deploy-staging → Run workflow**, branch `main`.
3. The run repeats the checks, deploys, then confirms that `/healthz` answers and unsigned requests are refused.
4. When it is green, open the app, sign in and run one search.

A change under `infra/` is not applied by this button. Run `deploy.ps1` from your laptop for that.

**To go back:** `git revert` the bad commit, push, and run the workflow again. `deploy.ps1 -CodeOnly` from your laptop still works.

**To remove GitHub's access:**

```powershell
az identity federated-credential delete --name github-staging --identity-name $id -g $rg --yes
```

## If it fails

| What you see | Cause and fix |
| --- | --- |
| `AADSTS700213` or "No matching federated identity record" | The subject differs. Copy the subject shown in the error, then run `az identity federated-credential update` with the same settings as step 3 and that subject |
| "Unable to get ACTIONS_ID_TOKEN_REQUEST_URL" | The job lacks `permissions: id-token: write` |
| "Branch is not allowed to deploy to staging" | Run the workflow from `main` |
| "An unsigned request got 200" | Sign-in is off or misconfigured. Run `deploy.ps1 -SignIn` from your laptop |
| `AuthorizationFailed` | The role from step 2 is missing. A new one can take a few minutes |
| `HTTP_403`, "Web App - Unavailable" | Repeat step 5, including removing any old `.scm` rule. During a full `deploy.ps1` run, access is limited to your address until its sign-in check passes |

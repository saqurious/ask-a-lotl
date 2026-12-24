<#
.SYNOPSIS
  Creates the low-cost Azure resources for Ask-a-Lotl, with its database, and deploys the API
  and the web app.
.DESCRIPTION
  Safe to run again. Needs the Azure CLI (az), signed in with 'az login', uv and Node.js.
  Your account needs Owner, or Contributor plus User Access Administrator, because
  the script gives the app permission to read Key Vault. For Microsoft sign-in it also needs
  to register an application in your Microsoft Entra tenant.
.PARAMETER AlertEmail
  Where alerts and budget warnings are sent. Needed unless -CodeOnly is used.
.PARAMETER SignIn
  Turn Microsoft sign-in on. Anyone with the link can sign in with their own Microsoft account;
  the first three accounts to do so get a place (maxUsers in infra/params). Only needed the
  first time: sign-in stays on in later runs.
.PARAMETER GoogleClientId
  Offer Google sign-in as well as Microsoft, with this OAuth client ID from Google Cloud. The
  script asks for the client secret. Only needed the first time, and needs sign-in on.
.PARAMETER NoGoogle
  Turn Google sign-in off again. Microsoft sign-in stays.
.PARAMETER AllowedIp
  The only address that gets in without sign-in, and while a deployment runs with it.
  Default: this machine's public address.
.PARAMETER Sku
  App Service plan size. Default: F1 (free), or B1 if the plan is already B1.
.PARAMETER Database
  azuresql (default, Azure's free offer) or postgresql (costs money, needs -Sku B1 or larger).
.PARAMETER SqlLocation
  Region for the Azure SQL server. Default: where the database already is, else the first
  nearby EU region that offers the free database to your subscription. Belgium Central,
  where the app runs, may not offer it.
.PARAMETER DatabaseSku
  PostgreSQL only: its size, for example Standard_B1ms or Standard_B2ats_v2. Default: the size
  the server already has, or the cheapest of those two that the region lists.
.PARAMETER SqlAdminGroup
  Azure SQL only: the Microsoft Entra group that administers the SQL server. The web app is
  added to it if it is not already a member. Default: sec-grp-ask-a-lotl-admins.
.PARAMETER NoAdminGroup
  Makes the web app itself the SQL server's administrator, with no group.
.PARAMETER Budget
  Monthly budget in your billing currency. A budget warns; it does not stop anything.
.PARAMETER UpdateSecrets
  Ask for the API keys again. The keys can also be replaced on the app's Admin page.
.PARAMETER CodeOnly
  Deploy the code only, leaving the infrastructure as it is.
.PARAMETER Yes
  Do not ask before creating resources.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\deploy.ps1 -AlertEmail you@example.com
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\deploy.ps1 -AlertEmail you@example.com -SignIn
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\deploy.ps1 -CodeOnly
#>
[CmdletBinding()]
param(
    [string]$AlertEmail,
    [switch]$SignIn,
    [string]$GoogleClientId,
    [switch]$NoGoogle,
    [string]$AllowedIp,
    [string]$ResourceGroup = 'rg-ask-a-lotl-staging',
    [string]$Sku,
    [ValidateSet('azuresql', 'postgresql')]
    [string]$Database = 'azuresql',
    [string]$SqlLocation,
    [string]$DatabaseSku,
    [string]$SqlAdminGroup = 'sec-grp-ask-a-lotl-admins',
    [switch]$NoAdminGroup,
    [int]$Budget = 10,
    [switch]$UpdateSecrets,
    [switch]$CodeOnly,
    [switch]$Yes
)

$ErrorActionPreference = 'Stop'
$Location = 'belgiumcentral'
$LocationName = 'Belgium Central'
$Deployment = 'ask-a-lotl'
$root = Split-Path $PSScriptRoot -Parent

function Invoke-Az([string[]]$Arguments) {
    & az @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "'az $($Arguments[0]) $($Arguments[1])' failed. The reason is printed above."
    }
}

function Get-AzJson([string[]]$Arguments) {
    $text = Invoke-Az ($Arguments + @('-o', 'json'))
    ($text -join "`n") | ConvertFrom-Json
}

# The HTTP status of an anonymous request, without following redirects. 0: no answer.
function Get-Status([string]$Address, [hashtable]$Headers = @{}) {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $request = [System.Net.WebRequest]::Create($Address)
    $request.AllowAutoRedirect = $false
    foreach ($name in $Headers.Keys) { $request.Headers.Add($name, $Headers[$name]) }
    $request.Timeout = 60000
    try { $response = $request.GetResponse() }
    catch {
        $failure = $_.Exception
        while ($failure -and -not ($failure -is [System.Net.WebException])) { $failure = $failure.InnerException }
        if (-not $failure -or -not $failure.Response) { return 0 }
        $response = $failure.Response
    }
    try { return [int]$response.StatusCode } finally { $response.Close() }
}

function Get-Deployments([string]$Site) {
    @((Get-AzJson @('rest', '--method', 'get', '--url', "$Site/deployments?api-version=2023-12-01")).value)
}

# Follows a deployment whose reply got lost. True once one that was not in $Before has succeeded.
function Wait-Deployment([string]$Site, [string[]]$Before) {
    for ($try = 1; $try -le 80; $try++) {
        try {
            $new = @(Get-Deployments $Site | Where-Object { $Before -notcontains $_.name })
            $states = @($new | ForEach-Object { [int]$_.properties.status })
            if ($states -contains 4) { return $true }
            # 3 is failed. Nothing new after two minutes means it never started.
            if ($states.Count -gt 0 -and @($states | Where-Object { $_ -ne 3 }).Count -eq 0) { return $false }
            if ($states.Count -eq 0 -and $try -ge 8) { return $false }
        } catch { Write-Host 'Azure did not answer. Asking again...' }
        Write-Host "  still building ($([int]($try / 4)) min)"
        Start-Sleep -Seconds 15
    }
    return $false
}

# Entra can take a minute to see something it has just made.
function Invoke-AzAgain([string[]]$Arguments) {
    for ($try = 1; ; $try++) {
        try { Invoke-Az $Arguments; return }
        catch {
            if ($try -ge 6) { throw }
            Write-Host 'Waiting for Microsoft Entra...'
            Start-Sleep -Seconds 10
        }
    }
}

# Entra sets up sign-in with four things: who may use the application (any Microsoft account),
# where it returns to, and the secret the app proves itself with, kept in Key Vault.
function Set-SignIn([string]$ClientId, [string]$Url, [string]$Vault, [bool]$NewSecret) {
    $object = "$(Invoke-AzAgain @('ad', 'app', 'show', '--id', $ClientId, '--query', 'id', '-o', 'tsv'))".Trim()
    # The body goes through a file, because az.cmd mangles quotes.
    $file = [IO.Path]::GetTempFileName()
    try {
        [IO.File]::WriteAllText($file, (@{
            signInAudience = 'AzureADandPersonalMicrosoftAccount'
            api = @{ requestedAccessTokenVersion = 2 }
            web = @{
                redirectUris = @("$Url/.auth/login/aad/callback")
                implicitGrantSettings = @{ enableIdTokenIssuance = $true }
            }
        } | ConvertTo-Json -Depth 5))
        Invoke-AzAgain @('rest', '--method', 'patch', '--url',
                         "https://graph.microsoft.com/v1.0/applications/$object",
                         '--headers', 'Content-Type=application/json', '--body', "@$file", '-o', 'none')
    } finally {
        Remove-Item -LiteralPath $file -Force
    }

    $principal = @((Get-AzJson @('ad', 'sp', 'list', '--filter', "appId eq '$ClientId'")) | Where-Object { $_.id })
    if ($principal.Count -eq 0) {
        Invoke-AzAgain @('ad', 'sp', 'create', '--id', $ClientId, '-o', 'none')
    }
    # Nobody has to be listed in Entra: the app counts the places itself.
    Invoke-AzAgain @('ad', 'sp', 'update', '--id', $ClientId, '--set', 'appRoleAssignmentRequired=false')

    # The secret lasts a year. A run in its last two months, or -UpdateSecrets, renews it.
    $stored = @((Get-AzJson @('keyvault', 'secret', 'list', '--vault-name', $Vault)) |
        Where-Object { $_.name -eq 'sign-in-secret' })
    $usable = $stored.Count -eq 1 -and $stored[0].tags.app -eq $ClientId -and $stored[0].attributes.expires -and
        ([datetime]$stored[0].attributes.expires) -gt (Get-Date).AddDays(60)
    if ($usable -and -not $NewSecret) { return }

    $expires = [datetime]::UtcNow.AddYears(1).AddDays(-1).ToString(
        "yyyy-MM-dd'T'HH:mm:ss'Z'", [Globalization.CultureInfo]::InvariantCulture)
    $secret = "$(Invoke-AzAgain @('ad', 'app', 'credential', 'reset', '--id', $ClientId,
        '--display-name', 'app-service', '--years', '1', '--query', 'password', '-o', 'tsv'))".Trim()
    if (-not $secret) { throw 'Entra gave no secret for sign-in. Run the script again.' }
    $file = [IO.Path]::GetTempFileName()
    try {
        [IO.File]::WriteAllText($file, $secret)
        Invoke-Az @('keyvault', 'secret', 'set', '--vault-name', $Vault, '--name', 'sign-in-secret',
                    '--file', $file, '--tags', "app=$ClientId", '--expires', $expires, '-o', 'none')
    } finally {
        Remove-Item -LiteralPath $file -Force
    }
    Write-Host "Sign-in secret stored in Key Vault. It expires on $($expires.Substring(0, 10))."
}

foreach ($tool in 'az', 'uv', 'npm') {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        throw ("'$tool' was not found. Install it, then open a new terminal. Azure CLI: winget install " +
               "Microsoft.AzureCLI. Node.js: winget install OpenJS.NodeJS.LTS")
    }
}
if (-not $CodeOnly -and -not $AlertEmail) { throw 'Pass -AlertEmail so alerts and budget warnings reach you.' }
if ($CodeOnly -and $SignIn) { throw '-SignIn changes the setup. Run without -CodeOnly.' }
if ($CodeOnly -and ($GoogleClientId -or $NoGoogle)) {
    throw '-GoogleClientId and -NoGoogle change the setup. Run without -CodeOnly.'
}
if ($GoogleClientId -and $GoogleClientId -notmatch '^[\w-]+\.apps\.googleusercontent\.com$') {
    throw 'That is not a Google client ID. It ends in .apps.googleusercontent.com.'
}
if ($NoGoogle) { $GoogleClientId = '' }
$signInClientId = ''
$signInName = "Ask-a-Lotl $ResourceGroup"

$account = Get-AzJson @('account', 'show')
Write-Host "Subscription: $($account.name) ($($account.id))"

if (-not $CodeOnly) {
    if (-not $AllowedIp) {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $AllowedIp = "$(Invoke-RestMethod -Uri 'https://api.ipify.org' -TimeoutSec 20)".Trim()
    }
    if ($AllowedIp -notmatch '^\d{1,3}(\.\d{1,3}){3}$') {
        throw "'$AllowedIp' is not an IPv4 address. Pass -AllowedIp."
    }

    $exists = "$(Invoke-Az @('group', 'exists', '--name', $ResourceGroup))".Trim() -eq 'true'
    if (-not $Sku) {
        $Sku = 'F1'
        if ($exists) {
            $current = "$(Invoke-Az @('appservice', 'plan', 'list', '--resource-group', $ResourceGroup,
                '--query', '[0].sku.name', '-o', 'tsv'))".Trim()
            if ($current -eq 'B1') { $Sku = 'B1' }
        }
    }
    $Sku = $Sku.ToUpper()
    if ($Database -eq 'postgresql' -and $Sku -in 'F1', 'D1') {
        throw 'PostgreSQL is on a private network, which the Free plan cannot join. Pass -Sku B1.'
    }
    try {
        $places = Get-AzJson @('appservice', 'list-locations', '--sku', $Sku, '--linux-workers-enabled')
        if (@($places.name) -notcontains $LocationName) {
            Write-Warning "$Sku on Linux is not listed for $LocationName. Try -Sku B1 if creation fails."
        }
    } catch { Write-Warning "Could not check where $Sku is available. Continuing." }

    # A PostgreSQL server left from before is never deleted here, and it keeps costing money.
    $postgres = @()
    if ($exists) {
        try {
            $postgres = @((Get-AzJson @('postgres', 'flexible-server', 'list', '--resource-group', $ResourceGroup)) |
                Where-Object { $_.name })
        } catch { Write-Warning 'Could not look for an existing PostgreSQL server.' }
    }

    if ($Database -eq 'postgresql' -and -not $DatabaseSku) {
        # Keep the size of a server that exists, so running again never resizes it.
        if ($postgres.Count -gt 0) { $DatabaseSku = $postgres[0].sku.name }
    }
    if ($Database -eq 'postgresql' -and -not $DatabaseSku) {
        $offered = ''
        try {
            $offered = (Invoke-Az @('postgres', 'flexible-server', 'list-skus', '--location', $Location,
                                    '-o', 'json')) -join "`n"
        } catch { Write-Warning "Could not check which database sizes $LocationName offers." }
        $DatabaseSku = 'Standard_B1ms'
        if ($offered -notmatch '"Standard_B1ms"' -and $offered -match '"Standard_B2ats_v2"') {
            $DatabaseSku = 'Standard_B2ats_v2'
        }
    }

    if ($Database -eq 'azuresql' -and -not $SqlLocation -and $exists) {
        # A database that exists stays where it is.
        $databases = @((Get-AzJson @('resource', 'list', '--resource-group', $ResourceGroup,
            '--resource-type', 'Microsoft.Sql/servers/databases')) | Where-Object { $_.name -like '*/lotl' })
        if ($databases.Count -gt 0) { $SqlLocation = $databases[0].location }
    }
    if ($Database -eq 'azuresql' -and -not $SqlLocation) {
        Write-Host 'Looking for a region that offers the free database to your subscription...'
        $freeQuery = "supportedServerVersions[].supportedEditions[?name=='GeneralPurpose'][]" +
            ".supportedServiceLevelObjectives[?name=='GP_S_Gen5_2'][]" +
            ".supportedFreeLimitExhaustionBehaviors[?status!='Disabled'][].exhaustionBehaviorType"
        foreach ($candidate in 'francecentral', 'germanywestcentral', 'swedencentral', 'northeurope', 'westeurope') {
            $free = ''
            try {
                $free = "$(Invoke-Az @('rest', '--method', 'get', '--url',
                    "https://management.azure.com/subscriptions/$($account.id)/providers/Microsoft.Sql/locations/$candidate/capabilities",
                    '--url-parameters', 'api-version=2023-08-01', 'include=supportedEditions',
                    '--query', $freeQuery, '-o', 'tsv'))".Trim()
            } catch { Write-Warning "Could not ask what $candidate offers." }
            if ($free) { $SqlLocation = $candidate; break }
        }
        if (-not $SqlLocation) {
            $SqlLocation = 'francecentral'
            Write-Warning 'Azure did not say which region offers it. Trying France Central.'
        }
    }

    $planCost = switch ($Sku) {
        'F1' { 'free' }
        'B1' { 'about $13 a month' }
        default { 'check the price before you continue' }
    }
    # An application registered before means sign-in stays on.
    $registered = @((Get-AzJson @('ad', 'app', 'list', '--display-name', $signInName)) |
        Where-Object { $_.displayName -eq $signInName })
    if ($registered.Count -gt 1) {
        throw "Two applications are named '$signInName'. Delete one in the Entra admin center."
    }
    $useSignIn = $SignIn -or $registered.Count -eq 1

    # Google, like Microsoft, stays on in later runs: the web app remembers its client ID.
    if ($useSignIn -and $exists -and -not $GoogleClientId -and -not $NoGoogle) {
        $webApp = "$(Invoke-Az @('webapp', 'list', '--resource-group', $ResourceGroup, '--query', '[0].name',
                                 '-o', 'tsv'))".Trim()
        if ($webApp) {
            $settings = Get-AzJson @('webapp', 'config', 'appsettings', 'list', '--resource-group',
                                     $ResourceGroup, '--name', $webApp)
            $GoogleClientId = "$(@($settings | Where-Object { $_.name -eq 'GOOGLE_CLIENT_ID' }).value)".Trim()
        }
    }
    if ($GoogleClientId -and -not $useSignIn) { throw 'Google is offered next to Microsoft. Pass -SignIn too.' }

    Write-Host "Resource group: $ResourceGroup in $LocationName"
    if ($useSignIn) {
        Write-Host "Microsoft sign-in: anyone with the link can sign in, and the first three accounts that do"
        Write-Host "get a place. Until sign-in is checked, and while deploying, only $AllowedIp gets in."
    } else {
        Write-Host "Only $AllowedIp will get in. To add Microsoft sign-in, pass -SignIn."
    }
    if ($GoogleClientId) {
        Write-Host "Google accounts can sign in too. The same three places are shared."
    }
    Write-Host "This creates or changes:"
    Write-Host "  App Service plan ${Sku}: $planCost."
    if ($useSignIn) {
        Write-Host "  Microsoft Entra: an application for sign-in, free."
    }
    if ($Database -eq 'azuresql') {
        Write-Host "  Azure SQL in ${SqlLocation}: free offer. It pauses when idle, and until next month"
        Write-Host "  if the free allowance is used up. It does not charge."
    } else {
        $databaseCost = switch ($DatabaseSku) {
            'Standard_B1ms' { 'about $15-25 a month. Azure starts moving this size to a newer one in January 2027.' }
            'Standard_B2ats_v2' { 'perhaps $40-50 a month (estimated from West Europe prices). This size is in preview.' }
            default { 'check the price before you continue.' }
        }
        Write-Host "  PostgreSQL $DatabaseSku, $databaseCost"
    }
    Write-Host "  One alert rule: about `$0.50-0.70 a month. Model use: capped at `$0.50 a day."
    if ($Database -eq 'azuresql' -and $postgres.Count -gt 0) {
        Write-Warning "A PostgreSQL server exists and keeps costing money. Its saved explorations are"
        Write-Warning "not copied to Azure SQL. To delete it, after this script:"
        Write-Warning "  az postgres flexible-server delete --resource-group $ResourceGroup --name $($postgres[0].name)"
    }
    if (-not $Yes -and (Read-Host 'Continue? (y/n)') -ne 'y') { return }

    Invoke-Az @('group', 'create', '--name', $ResourceGroup, '--location', $Location, '-o', 'none')

    if ($useSignIn) {
        if ($registered.Count -eq 1) {
            $signInClientId = $registered[0].appId
        } else {
            try {
                $signInClientId = (Get-AzJson @('ad', 'app', 'create', '--display-name', $signInName,
                    '--sign-in-audience', 'AzureADandPersonalMicrosoftAccount',
                    '--requested-access-token-version', '2', '--enable-id-token-issuance', 'true')).appId
            } catch {
                throw ('Could not register the application for sign-in. Your account may not be allowed ' +
                       'to in this Microsoft Entra tenant; its administrator can allow it.')
            }
        }
    }

    # A budget's start date cannot change. A new one starts this month; an existing one keeps
    # its date and only gets the new amount, after the deployment.
    $budgetStart = ''
    $oldStart = ''
    try {
        $url = "https://management.azure.com/subscriptions/$($account.id)/resourceGroups/$ResourceGroup" +
               '/providers/Microsoft.Consumption/budgets?api-version=2023-11-01'
        $budgets = Get-AzJson @('rest', '--method', 'get', '--url', $url)
        $found = @($budgets.value | Where-Object { $_.name -eq 'budget-lotl' })
        if ($found.Count -eq 0) {
            $budgetStart = [datetime]::UtcNow.ToString('yyyy-MM-01', [Globalization.CultureInfo]::InvariantCulture)
        } elseif ([int]$found[0].properties.amount -ne $Budget) {
            $oldStart = ([datetime]$found[0].properties.timePeriod.startDate).ToUniversalTime().ToString(
                'yyyy-MM-dd', [Globalization.CultureInfo]::InvariantCulture)
        }
    } catch {
        Write-Warning 'This subscription did not allow reading budgets. Create one in the portal under Cost Management.'
    }

    # Alerts paused on the Admin page stay paused: the template would switch them on again.
    $alertsEnabled = 'true'
    try {
        $url = "https://management.azure.com/subscriptions/$($account.id)/resourceGroups/$ResourceGroup" +
               '/providers/Microsoft.Insights/scheduledQueryRules?api-version=2023-12-01'
        $rules = Get-AzJson @('rest', '--method', 'get', '--url', $url)
        if (@($rules.value | Where-Object { $_.name -eq 'lotl-health' -and $_.properties.enabled -eq $false }).Count -gt 0) {
            $alertsEnabled = 'false'
            Write-Host 'Alerts are paused on the Admin page, and stay paused.'
        }
    } catch {
        Write-Warning 'Could not read whether alerts are paused. This run switches them on.'
    }

    # The group that administers the SQL server. The app reaches the database as a member of it.
    $adminGroupId = ''
    if ($Database -eq 'azuresql' -and -not $NoAdminGroup) {
        try {
            $adminGroupId = "$(Invoke-Az @('ad', 'group', 'show', '--group', $SqlAdminGroup, '--query', 'id', '-o', 'tsv'))".Trim()
        } catch {
            throw ("Could not find the group '$SqlAdminGroup' in Microsoft Entra ID. Create it and add yourself, " +
                   'name another with -SqlAdminGroup, or pass -NoAdminGroup to make the web app the administrator.')
        }
        $env:LOTL_SQL_ADMIN_GROUP = $SqlAdminGroup
        $env:LOTL_SQL_ADMIN_GROUP_ID = $adminGroupId
    }

    $env:LOTL_SKU = $Sku
    $env:LOTL_ALERTS_ENABLED = $alertsEnabled
    $env:LOTL_DATABASE = $Database
    if ($SqlLocation) { $env:LOTL_SQL_LOCATION = $SqlLocation }
    if ($DatabaseSku) { $env:LOTL_DB_SKU = $DatabaseSku }
    $env:LOTL_BUDGET = "$Budget"
    $env:LOTL_ALLOWED_IP = $AllowedIp
    $env:LOTL_SIGNIN_CLIENT_ID = $signInClientId
    $env:LOTL_GOOGLE_CLIENT_ID = $GoogleClientId
    $env:LOTL_ALERT_EMAIL = $AlertEmail
    $env:LOTL_BUDGET_START = $budgetStart
    $env:LOTL_DEPLOYER_ID = (Invoke-Az @('ad', 'signed-in-user', 'show', '--query', 'id', '-o', 'tsv'))
    try {
        $params = Join-Path $root 'infra\params\staging.bicepparam'
        Write-Host 'Creating resources. This takes several minutes.'
        Invoke-Az @('deployment', 'group', 'create', '--resource-group', $ResourceGroup,
                    '--name', $Deployment, '--parameters', $params, '-o', 'none')
    } catch {
        if ($Database -eq 'azuresql') {
            Write-Warning "If the error says this region cannot create a SQL server or free database, run"
            $other = @('francecentral', 'germanywestcentral', 'swedencentral') |
                Where-Object { $_ -ne $SqlLocation } | Select-Object -First 1
            Write-Warning "again with another region, for example -SqlLocation $other."
        } else {
            Write-Warning "If the error is about the database size or capacity, delete any failed PostgreSQL"
            Write-Warning "server in the portal, then run again with -DatabaseSku Standard_B2ats_v2 (or B1ms)."
        }
        throw
    } finally {
        Remove-Item Env:LOTL_* -ErrorAction SilentlyContinue
    }

    if ($oldStart) {
        try {
            Invoke-Az @('deployment', 'group', 'create', '--resource-group', $ResourceGroup, '--name', 'lotl-budget',
                        '--template-file', (Join-Path $root 'infra\modules\budget.bicep'), '--parameters',
                        "amount=$Budget", "startDate=$oldStart", "alertEmail=$AlertEmail", '-o', 'none')
            Write-Host "Budget set to $Budget a month."
        } catch {
            Write-Warning "The budget kept its old amount. Set it to $Budget in the portal under Cost Management."
        }
    }
}

$outputs = Get-AzJson @('deployment', 'group', 'show', '--resource-group', $ResourceGroup,
                        '--name', $Deployment, '--query', 'properties.outputs')
$app = $outputs.appName.value
$url = $outputs.url.value
$vault = $outputs.keyVaultName.value

if (-not $CodeOnly -or $UpdateSecrets) {
    # A new permission can take a few minutes to start working.
    $names = $null
    for ($try = 1; $null -eq $names; $try++) {
        try {
            $kept = @(Get-AzJson @('keyvault', 'secret', 'list', '--vault-name', $vault))
            $names = @($kept | ForEach-Object { $_.name })
        } catch {
            if ($try -ge 10) { throw }
            Write-Host 'Waiting for access to Key Vault...'
            Start-Sleep -Seconds 30
        }
    }
    $wanted = @(
        @{ Name = 'llm-api-key'; Prompt = 'OpenAI API key' },
        @{ Name = 'openalex-api-key'; Prompt = 'OpenAlex API key' }
    )
    if ($GoogleClientId) {
        $wanted += @{ Name = 'google-client-secret'; Prompt = 'Google client secret' }
        # A secret belongs to one client, so a new client ID needs its own.
        $old = @($kept | Where-Object { $_.name -eq 'google-client-secret' -and $_.tags.client -ne $GoogleClientId })
        if ($old.Count -gt 0) { $names = @($names | Where-Object { $_ -ne 'google-client-secret' }) }
    }
    foreach ($secret in $wanted) {
        if (-not $UpdateSecrets -and $names -contains $secret.Name) { continue }
        $secure = Read-Host $secret.Prompt -AsSecureString
        $plain = (New-Object System.Net.NetworkCredential('', $secure)).Password.Trim()
        # In the older PowerShell window, Ctrl+V types one control character instead of pasting.
        if ($plain.Length -lt 10 -or $plain -match '\p{C}') {
            throw "That does not look like a key for $($secret.Name). Paste with a right-click."
        }
        if ($secret.Name -eq 'openalex-api-key') {
            try {
                Invoke-RestMethod -Uri 'https://api.openalex.org/works?per_page=1&select=id' `
                    -Headers @{ Authorization = "Bearer $plain" } -TimeoutSec 30 | Out-Null
            } catch { throw "OpenAlex did not accept that key: $($_.Exception.Message)" }
        }
        $file = [IO.Path]::GetTempFileName()
        try {
            [IO.File]::WriteAllText($file, $plain)
            $set = @('keyvault', 'secret', 'set', '--vault-name', $vault, '--name', $secret.Name,
                     '--file', $file, '-o', 'none')
            if ($secret.Name -eq 'google-client-secret') { $set += @('--tags', "client=$GoogleClientId") }
            Invoke-Az $set
        } finally {
            Remove-Item -LiteralPath $file -Force
        }
    }
}

if (-not $CodeOnly) {
    # So that the Admin page can replace the two keys, and nothing else in the vault.
    $principal = "$(Invoke-Az @('webapp', 'identity', 'show', '--resource-group', $ResourceGroup, '--name', $app,
                               '--query', 'principalId', '-o', 'tsv'))".Trim()
    Invoke-Az @('deployment', 'group', 'create', '--resource-group', $ResourceGroup, '--name', 'lotl-secret-write',
                '--template-file', (Join-Path $root 'infra\modules\secret-write.bicep'), '--parameters',
                "keyVaultName=$vault", "principalId=$principal", '-o', 'none')

    # A new web app has a new identity, which is not in the group yet.
    if ($adminGroupId) {
        try {
            $member = "$(Invoke-Az @('ad', 'group', 'member', 'check', '--group', $adminGroupId,
                                    '--member-id', $principal, '--query', 'value', '-o', 'tsv'))".Trim()
            if ($member -ne 'true') {
                Invoke-Az @('ad', 'group', 'member', 'add', '--group', $adminGroupId, '--member-id', $principal)
                Write-Warning "Added the web app to '$SqlAdminGroup'. Azure can take up to a day to see a new member."
            }
        } catch {
            Write-Warning "Could not make sure the web app is in '$SqlAdminGroup'. Without that it cannot use the"
            Write-Warning "database. In the portal: Microsoft Entra ID, Groups, $SqlAdminGroup, Members: add $app."
        }
    }
}

if ($signInClientId) {
    Write-Host 'Setting up sign-in...'
    Set-SignIn $signInClientId $url $vault $UpdateSecrets.IsPresent
}

Write-Host 'Packaging...'
& uv run --project (Join-Path $root 'api') python (Join-Path $root 'scripts\package_api.py')
if ($LASTEXITCODE -ne 0) { throw 'Packaging failed.' }

Write-Host 'Deploying. The first build on Azure takes several minutes, longer on the Free plan.'
$site = "https://management.azure.com/subscriptions/$($account.id)/resourceGroups/$ResourceGroup/providers/Microsoft.Web/sites/$app"
$before = $null
try { $before = @(Get-Deployments $site | ForEach-Object { "$($_.name)" }) } catch {}
try {
    Invoke-Az @('webapp', 'deploy', '--resource-group', $ResourceGroup, '--name', $app,
                '--src-path', (Join-Path $root 'build\api.zip'), '--type', 'zip', '-o', 'none')
} catch {
    # A 502 or 504 means Azure stopped waiting, while the build may well carry on.
    Write-Warning 'Azure did not confirm the deployment. Checking whether it is still building...'
    if ($null -eq $before -or -not (Wait-Deployment $site $before)) {
        Write-Warning 'The deployment did not succeed. See why with:'
        Write-Warning "az webapp log deployment show --resource-group $ResourceGroup --name $app"
        Write-Warning 'On the Free plan a build can run out of time or daily CPU minutes. If so, run again'
        Write-Warning 'with -Sku B1, then scripts\ramp-down.ps1 to return to F1.'
        throw
    }
    Write-Host 'The build succeeded after all.' -ForegroundColor Green
}
# Make the app read the current Key Vault values now, not at its next daily check.
Invoke-Az @('rest', '--method', 'post', '--url',
            "$site/config/configreferences/appsettings/refresh?api-version=2022-03-01", '-o', 'none')
Invoke-Az @('webapp', 'restart', '--resource-group', $ResourceGroup, '--name', $app, '-o', 'none')

$healthy = $false
for ($try = 1; $try -le 30 -and -not $healthy; $try++) {
    try { $healthy = (Invoke-RestMethod -Uri "$url/healthz" -TimeoutSec 20).status -eq 'ok' }
    catch { Start-Sleep -Seconds 10 }
}
if (-not $healthy) {
    Write-Warning "$url/healthz did not answer. A 403 means your IP address changed: run this again."
    Write-Warning "Logs: az webapp log tail --resource-group $ResourceGroup --name $app"
    exit 1
}

try {
    $references = Get-AzJson @('rest', '--method', 'get', '--url',
        "$site/config/configreferences/appsettings?api-version=2023-12-01")
    foreach ($reference in $references.value) {
        if ($reference.properties.status -ne 'Resolved') {
            Write-Warning "$($reference.name) has not been read from Key Vault yet ($($reference.properties.status))."
        }
    }
} catch { Write-Warning 'Could not check the Key Vault references.' }

# With sign-in, anonymous requests are sent to Microsoft (302) or refused (401). Only then is
# the app safe to open beyond one address.
$status = 0
for ($try = 1; $try -le 20; $try++) {
    $status = Get-Status "$url/v1/me"
    # With Google on, unsigned requests reach the app, which must answer 401 itself.
    if (-not $signInClientId -or $status -eq 401 -or ($status -eq 302 -and -not $GoogleClientId)) { break }
    Start-Sleep -Seconds 15
}
$signedIn = $status -in 302, 401
if ($GoogleClientId) {
    $signedIn = $status -eq 401
    # So made-up identity headers must not get in either.
    foreach ($provider in 'aad', 'google') {
        if (-not $signedIn) { break }
        $status = Get-Status "$url/v1/me" @{ 'X-MS-CLIENT-PRINCIPAL-ID' = 'made-up'
                                            'X-MS-CLIENT-PRINCIPAL-IDP' = $provider }
        $signedIn = $status -eq 401
    }
}

if ($signInClientId -and -not $signedIn) {
    Write-Warning "$url answered an unsigned request with $status, so sign-in is not working yet."
    Write-Warning "It stays limited to $AllowedIp. Run this script again in a few minutes."
    exit 1
}
if ($signInClientId) {
    Write-Host 'Sign-in works. Removing the IP address limit...'
    $file = [IO.Path]::GetTempFileName()
    try {
        [IO.File]::WriteAllText($file, (@{ properties = @{
            ipSecurityRestrictions = @(@{ ipAddress = 'Any'; action = 'Allow'; priority = 2147483647
                                          name = 'Allow all' })
            ipSecurityRestrictionsDefaultAction = 'Allow'
        } } | ConvertTo-Json -Depth 4))
        Invoke-Az @('rest', '--method', 'patch', '--url', "$site/config/web?api-version=2023-12-01",
                    '--headers', 'Content-Type=application/json', '--body', "@$file", '-o', 'none')
    } finally {
        Remove-Item -LiteralPath $file -Force
    }
    $config = Get-AzJson @('rest', '--method', 'get', '--url', "$site/config/web?api-version=2023-12-01")
    if (@($config.properties.ipSecurityRestrictions | Where-Object { $_.name -eq 'developer' }).Count -gt 0) {
        Write-Warning 'The IP address limit is still there, so others cannot get in yet. Remove it in the'
        Write-Warning 'portal: the web app, Networking, Access restrictions.'
    }
}

if (-not $signedIn) {
    # /healthz does not touch the database, so read something that does. A paused or new free
    # database takes a minute or two to answer.
    Write-Host 'Checking the database...'
    $stored = $false
    for ($try = 1; $try -le 4 -and -not $stored; $try++) {
        try { Invoke-RestMethod -Uri "$url/v1/explorations" -TimeoutSec 180 | Out-Null; $stored = $true }
        catch { Start-Sleep -Seconds 20 }
    }
    if ($stored) { Write-Host 'The database answers.' }
    else {
        Write-Warning "The API runs but cannot use its database. Open $url/v1/explorations in a few minutes."
        Write-Warning "If it still fails, see docs\runbooks\database.md, and:"
        Write-Warning "az webapp log tail --resource-group $ResourceGroup --name $app"
    }

    try {
        $page = (Invoke-WebRequest -Uri "$url/" -UseBasicParsing -TimeoutSec 60).Content
        if ($page -notmatch 'Ask-a-Lotl') { throw 'unexpected page' }
    } catch { Write-Warning "The web app did not load from $url. The API may still work: $url/docs" }
}

Write-Host ''
Write-Host "Running at $url" -ForegroundColor Green
if (Select-String -LiteralPath (Join-Path $root 'web\public\privacy.html') -SimpleMatch '[YOUR' -Quiet) {
    Write-Warning 'The privacy notice still has [YOUR NAME] or [YOUR EMAIL]. Fill them in, in'
    Write-Warning 'web\public\privacy.html, and deploy again before you share the link.'
}
if ($signedIn) {
    Write-Host 'Open it and sign in now, before you share the link: the first account in is'
    Write-Host 'the owner, who can remove people. Then open Saved topics: if it lists without an error, the'
    Write-Host 'database works. The first time can take a minute or two.'
} else {
    Write-Host "Open it in your browser. Only your current IP address gets in."
    Write-Host "Try it: uv run --project api python eval\try_api.py --url $url --interests `"sleep, social media`""
}

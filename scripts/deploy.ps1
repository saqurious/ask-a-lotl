<#
.SYNOPSIS
  Creates the Azure resources for Ask-a-Lotl, with its database, and deploys the API.
.DESCRIPTION
  Safe to run again. Needs the Azure CLI (az), signed in with 'az login', and uv.
  Your account needs Owner, or Contributor plus User Access Administrator, because
  the script gives the app permission to read Key Vault.
.PARAMETER AlertEmail
  Where budget warnings are sent. Needed unless -CodeOnly is used.
.PARAMETER AllowedIp
  The only address that may call the API. Default: this machine's public address.
.PARAMETER Sku
  App Service plan size. P0v3 as designed. B1 is cheaper but has no deployment slots.
.PARAMETER DatabaseSku
  PostgreSQL size, for example Standard_B1ms or Standard_B2ats_v2. Default: the size the
  database already has, or the cheapest of those two that the region lists.
.PARAMETER UpdateSecrets
  Ask for the API keys again.
.PARAMETER CodeOnly
  Deploy the code only, leaving the infrastructure as it is.
.PARAMETER Yes
  Do not ask before creating resources.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\deploy.ps1 -AlertEmail you@example.com
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\deploy.ps1 -CodeOnly
#>
[CmdletBinding()]
param(
    [string]$AlertEmail,
    [string]$AllowedIp,
    [string]$ResourceGroup = 'rg-ask-a-lotl-staging',
    [string]$Sku = 'P0v3',
    [string]$DatabaseSku,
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

foreach ($tool in 'az', 'uv') {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        throw "'$tool' was not found. Azure CLI: winget install Microsoft.AzureCLI, then open a new terminal."
    }
}
if (-not $CodeOnly -and -not $AlertEmail) { throw 'Pass -AlertEmail so budget warnings reach you.' }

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

    try {
        $places = Get-AzJson @('appservice', 'list-locations', '--sku', $Sku.ToUpper(), '--linux-workers-enabled')
        if (@($places.name) -notcontains $LocationName) {
            Write-Warning "$Sku on Linux is not listed for $LocationName. Try -Sku P1v3 or -Sku B1 if creation fails."
        }
    } catch { Write-Warning "Could not check where $Sku is available. Continuing." }

    if (-not $DatabaseSku) {
        # Keep the size of a database that exists, so running again never resizes it.
        if ("$(Invoke-Az @('group', 'exists', '--name', $ResourceGroup))".Trim() -eq 'true') {
            try {
                $DatabaseSku = "$(Invoke-Az @('postgres', 'flexible-server', 'list', '--resource-group',
                    $ResourceGroup, '--query', '[0].sku.name', '-o', 'tsv'))".Trim()
            } catch { Write-Warning 'Could not look for an existing database.' }
        }
    }
    if (-not $DatabaseSku) {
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
    $databaseCost = switch ($DatabaseSku) {
        'Standard_B1ms' { 'about $15-25 a month. Azure starts moving this size to a newer one in January 2027.' }
        'Standard_B2ats_v2' { 'perhaps $40-50 a month (estimated from West Europe prices). This size is in preview.' }
        default { 'check the price before you continue.' }
    }

    Write-Host "Resource group: $ResourceGroup in $LocationName"
    Write-Host "Only $AllowedIp will be able to call the API."
    Write-Host "This creates resources that cost money from now on:"
    Write-Host "  App Service plan $Sku, the larger part."
    Write-Host "  PostgreSQL $DatabaseSku, $databaseCost"
    Write-Host "  Prices: https://azure.microsoft.com/pricing/details/postgresql/flexible-server/"
    if (-not $Yes -and (Read-Host 'Continue? (y/n)') -ne 'y') { return }

    Invoke-Az @('group', 'create', '--name', $ResourceGroup, '--location', $Location, '-o', 'none')

    # A budget's start date cannot change, so it is only created when missing.
    $budgetStart = ''
    try {
        $url = "https://management.azure.com/subscriptions/$($account.id)/resourceGroups/$ResourceGroup" +
               '/providers/Microsoft.Consumption/budgets?api-version=2023-11-01'
        $budgets = Get-AzJson @('rest', '--method', 'get', '--url', $url)
        if (@($budgets.value | Where-Object { $_.name -eq 'budget-lotl' }).Count -eq 0) {
            $budgetStart = [datetime]::UtcNow.ToString('yyyy-MM-01', [Globalization.CultureInfo]::InvariantCulture)
        }
    } catch {
        Write-Warning 'This subscription did not allow reading budgets. Create one in the portal under Cost Management.'
    }

    $env:LOTL_SKU = $Sku
    $env:LOTL_DB_SKU = $DatabaseSku
    $env:LOTL_ALLOWED_IP = $AllowedIp
    $env:LOTL_ALERT_EMAIL = $AlertEmail
    $env:LOTL_BUDGET_START = $budgetStart
    $env:LOTL_DEPLOYER_ID = (Invoke-Az @('ad', 'signed-in-user', 'show', '--query', 'id', '-o', 'tsv'))
    try {
        $params = Join-Path $root 'infra\params\staging.bicepparam'
        Write-Host 'Creating resources. A new database takes several minutes.'
        Invoke-Az @('deployment', 'group', 'create', '--resource-group', $ResourceGroup,
                    '--name', $Deployment, '--parameters', $params, '-o', 'none')
    } catch {
        Write-Warning "If the error is about the database size or capacity, delete any failed PostgreSQL"
        Write-Warning "server in the portal, then run again with -DatabaseSku Standard_B2ats_v2 (or B1ms)."
        throw
    } finally {
        Remove-Item Env:LOTL_* -ErrorAction SilentlyContinue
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
            $names = @((Get-AzJson @('keyvault', 'secret', 'list', '--vault-name', $vault)) | ForEach-Object { $_.name })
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
            Invoke-Az @('keyvault', 'secret', 'set', '--vault-name', $vault, '--name', $secret.Name,
                        '--file', $file, '-o', 'none')
        } finally {
            Remove-Item -LiteralPath $file -Force
        }
    }
}

Write-Host 'Packaging...'
& uv run --project (Join-Path $root 'api') python (Join-Path $root 'scripts\package_api.py')
if ($LASTEXITCODE -ne 0) { throw 'Packaging failed.' }

Write-Host 'Deploying. The first build on Azure takes several minutes.'
Invoke-Az @('webapp', 'deploy', '--resource-group', $ResourceGroup, '--name', $app,
            '--src-path', (Join-Path $root 'build\api.zip'), '--type', 'zip', '-o', 'none')
# Make the app read the current Key Vault values now, not at its next daily check.
$site = "https://management.azure.com/subscriptions/$($account.id)/resourceGroups/$ResourceGroup/providers/Microsoft.Web/sites/$app"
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

# /healthz does not touch the database, so read something that does.
$stored = $false
for ($try = 1; $try -le 6 -and -not $stored; $try++) {
    try { Invoke-RestMethod -Uri "$url/v1/explorations" -TimeoutSec 40 | Out-Null; $stored = $true }
    catch { Start-Sleep -Seconds 20 }
}
if ($stored) { Write-Host 'The database answers.' }
else {
    Write-Warning "The API runs but cannot use its database. Open $url/v1/explorations in a few minutes."
    Write-Warning "If it still fails: az webapp log tail --resource-group $ResourceGroup --name $app"
}

Write-Host ''
Write-Host "Running at $url" -ForegroundColor Green
Write-Host "Try it: uv run --project api python eval\try_api.py --url $url --interests `"sleep, social media`""

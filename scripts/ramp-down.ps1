<#
.SYNOPSIS
  Cuts the running cost of Ask-a-Lotl in Azure: moves the app to the free App Service
  plan and replaces the five log alerts with one that runs every 15 minutes.
.DESCRIPTION
  Step 1 of docs/06-ask-a-lotl-cost-plan.md. Safe to run again. It never deletes a
  database. Needs the Azure CLI (az), signed in with 'az login'.
  scripts/deploy.ps1 then adds the free database and keeps these savings.
.PARAMETER Sku
  F1 is free. B1 (about $13 a month) is for when Azure refuses F1.
.PARAMETER AlertEmail
  Where alerts are sent. Default: the address the alerts use now.
.PARAMETER RemoveAlerts
  Delete all the log alerts instead, for example while the project is paused.
.PARAMETER Yes
  Do not ask before changing anything.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\ramp-down.ps1
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\ramp-down.ps1 -Sku B1
#>
[CmdletBinding()]
param(
    [ValidateSet('F1', 'B1')][string]$Sku = 'F1',
    [string]$ResourceGroup = 'rg-ask-a-lotl-staging',
    [string]$PlanName = 'plan-lotl-staging',
    [string]$AlertEmail,
    [switch]$RemoveAlerts,
    [switch]$Yes
)

$ErrorActionPreference = 'Stop'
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

if (-not (Get-Command az -ErrorAction SilentlyContinue)) {
    throw "'az' was not found. Install it with: winget install Microsoft.AzureCLI, then open a new terminal."
}

$account = Get-AzJson @('account', 'show')
Write-Host "Subscription: $($account.name) ($($account.id))"

# Look first, so that nothing changes before you have seen it.
$resources = Get-AzJson @('resource', 'list', '--resource-group', $ResourceGroup)
Write-Host "`nIn $ResourceGroup now:"
$resources | Sort-Object type, name | ForEach-Object { Write-Host "  $($_.name)  [$($_.type)]" }

$oldNames = 'slow-maps', 'failed-explorations', 'model-errors', 'openalex-errors', 'token-use' |
    ForEach-Object { "lotl-$_" }
$rules = @($resources | Where-Object { $_.type -eq 'Microsoft.Insights/scheduledQueryRules' })
$hasCombined = @($rules | Where-Object { $_.name -eq 'lotl-health' }).Count -gt 0
$createAlert = -not $RemoveAlerts -and -not $hasCombined
$toDelete = @($rules | Where-Object {
        $oldNames -contains $_.name -or ($RemoveAlerts -and $_.name -eq 'lotl-health') })
$databases = @($resources | Where-Object { $_.type -eq 'Microsoft.DBforPostgreSQL/flexibleServers' })
$site = $resources | Where-Object { $_.type -eq 'Microsoft.Web/sites' } | Select-Object -First 1
if (-not $site) { throw "No web app was found in $ResourceGroup." }

$app = Get-AzJson @('webapp', 'show', '--resource-group', $ResourceGroup, '--name', $site.name)
$plan = Get-AzJson @('appservice', 'plan', 'show', '--resource-group', $ResourceGroup, '--name', $PlanName)
$currentSku = $plan.sku.name

# Everything the new alert needs is found before anything changes.
if ($createAlert) {
    $insights = $resources | Where-Object { $_.type -eq 'Microsoft.Insights/components' } |
        Select-Object -First 1
    if (-not $insights) { throw "No Application Insights was found in $ResourceGroup." }
    if (-not $AlertEmail -and ($resources | Where-Object { $_.name -eq 'ag-lotl' })) {
        $group = Get-AzJson @('resource', 'show', '--resource-group', $ResourceGroup, '--resource-type',
            'Microsoft.Insights/actionGroups', '--name', 'ag-lotl')
        $AlertEmail = $group.properties.emailReceivers[0].emailAddress
    }
    if (-not $AlertEmail) { throw 'Pass -AlertEmail so alerts reach you.' }
}

# The free plan cannot use a private network, which is the only way to the database.
$changePlan = $currentSku -ne $Sku
if ($databases -and $Sku -eq 'F1') {
    $changePlan = $false
    Write-Warning "A PostgreSQL server exists. It costs money, and the free plan cannot reach it."
    Write-Warning "The plan will be left at $currentSku. To delete the server AND ITS DATA:"
    foreach ($server in $databases) {
        Write-Host "  az postgres flexible-server delete --resource-group $ResourceGroup --name $($server.name)"
    }
    Write-Warning "Then run this script again. To keep the server, run it with -Sku B1."
} elseif ($databases) {
    Write-Warning "A PostgreSQL server exists and still costs money: $($databases.name -join ', ')"
}

Write-Host "`nThis will:"
if ($createAlert) { Write-Host "  create one alert, run every 15 minutes, that emails $AlertEmail" }
if ($toDelete) { Write-Host "  delete $($toDelete.Count) log alert rules" }
if ($RemoveAlerts -and $toDelete) { Write-Host "  (you will get no more failure emails)" }
if ($changePlan) { Write-Host "  move the app service plan from $currentSku to $Sku" }
if (-not $createAlert -and -not $toDelete -and -not $changePlan) {
    Write-Host "  change nothing."
    return
}
if (-not $Yes -and (Read-Host 'Continue? (y/n)') -ne 'y') { return }

# The new alert comes first, so there is never a time without one.
if ($createAlert) {
    $values = @{
        location          = @{ value = $insights.location }
        appInsightsId     = @{ value = $insights.id }
        alertEmail        = @{ value = $AlertEmail }
        tokenAlertPerDay  = @{ value = 1000000 }
        tags              = @{ value = @{ app = 'ask-a-lotl'; environment = 'staging' } }
    }
    $file = [IO.Path]::GetTempFileName()
    try {
        $json = @{
            '$schema'      = 'https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#'
            contentVersion = '1.0.0.0'
            parameters     = $values
        } | ConvertTo-Json -Depth 6
        [IO.File]::WriteAllText($file, $json)
        Invoke-Az @('deployment', 'group', 'create', '--resource-group', $ResourceGroup,
            '--name', 'lotl-alerts', '--template-file', (Join-Path $root 'infra\modules\alerts.bicep'),
            '--parameters', "@$file", '-o', 'none')
    } finally {
        Remove-Item -LiteralPath $file -Force
    }
    Write-Host "Created lotl-health"
}

foreach ($alert in $toDelete) {
    Invoke-Az @('resource', 'delete', '--resource-group', $ResourceGroup, '--resource-type',
        'Microsoft.Insights/scheduledQueryRules', '--name', $alert.name, '-o', 'none')
    Write-Host "Deleted $($alert.name)"
}

if ($changePlan) {
    $target = @('--resource-group', $ResourceGroup, '--name', $site.name)
    if ($Sku -eq 'F1') {
        # The free plan allows neither of these.
        if ($app.virtualNetworkSubnetId) {
            Invoke-Az (@('webapp', 'vnet-integration', 'remove') + $target + @('-o', 'none'))
        }
        Invoke-Az (@('webapp', 'config', 'set') + $target + @('--always-on', 'false', '-o', 'none'))
    }
    try {
        Invoke-Az @('appservice', 'plan', 'update', '--resource-group', $ResourceGroup,
            '--name', $PlanName, '--sku', $Sku, '-o', 'none')
    } catch {
        if ($Sku -eq 'F1') {
            Invoke-Az (@('webapp', 'config', 'set') + $target + @('--always-on', 'true', '-o', 'none'))
            throw "Azure refused the free plan (reason above). The plan is still $currentSku. Run again with -Sku B1."
        }
        throw
    }
    Write-Host "The plan is now $Sku."
}

$url = "https://$($app.defaultHostName)"
Write-Host "`nChecking $url/healthz (the first start can take a few minutes)..."
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$healthy = $false
foreach ($attempt in 1..6) {
    try {
        Invoke-RestMethod -Uri "$url/healthz" -TimeoutSec 100 | Out-Null
        $healthy = $true
        break
    } catch { Start-Sleep -Seconds 15 }
}
if ($healthy) {
    Write-Host "The app answers."
} else {
    Write-Warning "The app did not answer. If your IP address has changed, that is expected."
    Write-Warning "Otherwise look at: az webapp log tail --resource-group $ResourceGroup --name $($site.name)"
}
Write-Host "Next: scripts\deploy.ps1 adds the free database and keeps these savings."

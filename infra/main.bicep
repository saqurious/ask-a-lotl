// The API, its database, secrets, monitoring and a budget alert.
// Deploy with scripts/deploy.ps1.
targetScope = 'resourceGroup'

param location string
@allowed([ 'staging', 'prod' ])
param environmentName string
@description('The only address that gets in, without /32. With sign-in, the script lifts this afterwards.')
param allowedIp string
@description('Object ID of the person deploying, who needs to write the secrets.')
param deployerObjectId string
param appServiceSku string = 'F1'
@description('azuresql is free. postgresql costs money and needs a plan of B1 or larger.')
@allowed([ 'azuresql', 'postgresql' ])
param database string = 'azuresql'
@description('Region of the Azure SQL server, if the app region cannot have one.')
param sqlLocation string = location
@description('PostgreSQL compute size in the Burstable tier. Ignored for Azure SQL.')
param databaseSku string = 'Standard_B1ms'
@description('No new model calls once a day costs this much, in US dollars.')
param dailySpendCapUsd string = '0.5'
param llmBaseUrl string
param llmModel string
param llmReasoningEffort string
param budgetAmount int
@description('Empty skips the budget, which cannot be redeployed with a new start date.')
param budgetStartDate string = ''
param alertEmail string
@description('Client ID of the Entra app registration people sign in to. Empty: no sign-in.')
param signInClientId string = ''
@description('OAuth client ID from Google Cloud. Empty: Microsoft sign-in only.')
param googleClientId string = ''
@description('With sign-in, the first accounts to sign in get a place, up to this many.')
param maxUsers int = 3
@description('Azure SQL only: the Entra group that administers the server. Empty: the web app does.')
param sqlAdminGroup string = ''
param sqlAdminGroupId string = ''
@description('Email a warning when the model uses more tokens than this in a day.')
param tokenAlertPerDay int = 1000000
@description('False keeps the alert rule paused, as the owner left it on the Admin page.')
param alertsEnabled bool = true

var suffix = uniqueString(resourceGroup().id)
var appName = 'app-lotl-${environmentName}-${suffix}'
var usePostgres = database == 'postgresql'
var databaseServerName = 'psql-lotl-${environmentName}-${suffix}'
// The region is part of the name: a server cannot move, and one may exist where the
// database was refused.
var sqlServerName = 'sql-lotl-${environmentName}-${uniqueString(resourceGroup().id, sqlLocation)}'
var databaseName = 'lotl'
// The app signs in with its own identity. No password in either address.
var databaseUrl = usePostgres
  ? 'postgresql+asyncpg://${appName}@${databaseServerName}.postgres.database.azure.com:5432/${databaseName}'
  : 'mssql+aioodbc://${sqlServerName}${environment().suffixes.sqlServerHostname}:1433/${databaseName}?driver=ODBC+Driver+18+for+SQL+Server'
var tags = {
  app: 'ask-a-lotl'
  environment: environmentName
}

module monitoring 'modules/monitoring.bicep' = {
  name: 'monitoring'
  params: {
    location: location
    name: 'lotl-${environmentName}'
    tags: tags
  }
}

module alerts 'modules/alerts.bicep' = {
  name: 'alerts'
  params: {
    location: location
    appInsightsId: monitoring.outputs.appInsightsId
    alertEmail: alertEmail
    tokenAlertPerDay: tokenAlertPerDay
    enabled: alertsEnabled
    tags: tags
  }
}

module alertPause 'modules/alert-pause.bicep' = {
  name: 'alert-pause'
  params: {
    ruleName: 'lotl-health'
    actionGroupName: 'ag-lotl'
    appInsightsName: monitoring.outputs.appInsightsName
    principalId: api.outputs.principalId
  }
  dependsOn: [ alerts ]
}

module workbook 'modules/workbook.bicep' = {
  name: 'workbook'
  params: {
    location: location
    appInsightsId: monitoring.outputs.appInsightsId
    tags: tags
  }
}

module keyVault 'modules/keyvault.bicep' = {
  name: 'keyvault'
  params: {
    location: location
    name: 'kv-lotl-${suffix}'
    deployerObjectId: deployerObjectId
    tags: tags
  }
}

module api 'modules/app-service.bicep' = {
  name: 'app-service'
  params: {
    location: location
    planName: 'plan-lotl-${environmentName}'
    appName: appName
    subnetId: usePostgres ? network!.outputs.appSubnetId : ''
    databaseUrl: databaseUrl
    dailySpendCapUsd: dailySpendCapUsd
    signInClientId: signInClientId
    googleClientId: googleClientId
    maxUsers: maxUsers
    sku: appServiceSku
    allowedIp: allowedIp
    keyVaultName: keyVault.outputs.name
    appInsightsConnectionString: monitoring.outputs.connectionString
    llmBaseUrl: llmBaseUrl
    llmModel: llmModel
    llmReasoningEffort: llmReasoningEffort
    alertRuleId: resourceId('Microsoft.Insights/scheduledQueryRules', 'lotl-health')
    tags: tags
  }
}

module network 'modules/network.bicep' = if (usePostgres) {
  name: 'network'
  params: {
    location: location
    name: 'lotl-${environmentName}'
    tags: tags
  }
}

module postgres 'modules/database.bicep' = if (usePostgres) {
  name: 'database'
  params: {
    location: location
    serverName: databaseServerName
    databaseName: databaseName
    sku: databaseSku
    subnetId: network!.outputs.databaseSubnetId
    dnsZoneId: network!.outputs.dnsZoneId
    appName: appName
    appPrincipalId: api.outputs.principalId
    actionGroupId: alerts.outputs.actionGroupId
    tags: tags
  }
}

module sql 'modules/sql.bicep' = if (!usePostgres) {
  name: 'sql'
  params: {
    location: sqlLocation
    serverName: sqlServerName
    databaseName: databaseName
    appName: appName
    appClientId: api.outputs.clientId
    adminGroupName: sqlAdminGroup
    adminGroupId: sqlAdminGroupId
    appAddresses: split(api.outputs.outboundAddresses, ',')
    tags: tags
  }
}

module budget 'modules/budget.bicep' = if (!empty(budgetStartDate)) {
  name: 'budget'
  params: {
    amount: budgetAmount
    startDate: budgetStartDate
    alertEmail: alertEmail
  }
}

output appName string = api.outputs.name
output url string = api.outputs.url
output keyVaultName string = keyVault.outputs.name

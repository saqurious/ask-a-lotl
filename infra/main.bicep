// The API, its database, secrets, monitoring and a budget alert.
// Deploy with scripts/deploy.ps1. Sign-in and the web app come later.
targetScope = 'resourceGroup'

param location string
@allowed([ 'staging', 'prod' ])
param environmentName string
@description('The only address that may call the API, without /32.')
param allowedIp string
@description('Object ID of the person deploying, who needs to write the secrets.')
param deployerObjectId string
param appServiceSku string = 'P0v3'
@description('PostgreSQL compute size in the Burstable tier.')
param databaseSku string
param llmBaseUrl string
param llmModel string
param llmReasoningEffort string
param budgetAmount int
@description('Empty skips the budget, which cannot be redeployed with a new start date.')
param budgetStartDate string = ''
param alertEmail string
@description('Email a warning when the model uses more tokens than this in a day.')
param tokenAlertPerDay int = 1000000

var suffix = uniqueString(resourceGroup().id)
var appName = 'app-lotl-${environmentName}-${suffix}'
var databaseServerName = 'psql-lotl-${environmentName}-${suffix}'
var databaseName = 'lotl'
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
    tags: tags
  }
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
    subnetId: network.outputs.appSubnetId
    databaseServerName: databaseServerName
    databaseName: databaseName
    sku: appServiceSku
    allowedIp: allowedIp
    keyVaultName: keyVault.outputs.name
    appInsightsConnectionString: monitoring.outputs.connectionString
    llmBaseUrl: llmBaseUrl
    llmModel: llmModel
    llmReasoningEffort: llmReasoningEffort
    tags: tags
  }
}

module network 'modules/network.bicep' = {
  name: 'network'
  params: {
    location: location
    name: 'lotl-${environmentName}'
    tags: tags
  }
}

module database 'modules/database.bicep' = {
  name: 'database'
  params: {
    location: location
    serverName: databaseServerName
    databaseName: databaseName
    sku: databaseSku
    subnetId: network.outputs.databaseSubnetId
    dnsZoneId: network.outputs.dnsZoneId
    appName: appName
    appPrincipalId: api.outputs.principalId
    actionGroupId: alerts.outputs.actionGroupId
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

// Settings for staging. Nothing secret or personal belongs here:
// scripts/deploy.ps1 passes those in through environment variables.
using '../main.bicep'

param environmentName = 'staging'
param location = 'belgiumcentral'
param appServiceSku = readEnvironmentVariable('LOTL_SKU', 'P0v3')
param databaseSku = readEnvironmentVariable('LOTL_DB_SKU', 'Standard_B1ms')
param llmBaseUrl = 'https://api.openai.com/v1'
param llmModel = 'gpt-6-luna'
param llmReasoningEffort = 'none'
param budgetAmount = 100 // in your subscription's billing currency, per month

param allowedIp = readEnvironmentVariable('LOTL_ALLOWED_IP')
param deployerObjectId = readEnvironmentVariable('LOTL_DEPLOYER_ID')
param alertEmail = readEnvironmentVariable('LOTL_ALERT_EMAIL')
param budgetStartDate = readEnvironmentVariable('LOTL_BUDGET_START', '')

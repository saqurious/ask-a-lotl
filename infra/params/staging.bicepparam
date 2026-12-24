// Settings for staging. Nothing secret or personal belongs here:
// scripts/deploy.ps1 passes those in through environment variables.
using '../main.bicep'

param environmentName = 'staging'
param location = 'belgiumcentral'
param appServiceSku = readEnvironmentVariable('LOTL_SKU', 'F1')
param database = readEnvironmentVariable('LOTL_DATABASE', 'azuresql')
param sqlLocation = readEnvironmentVariable('LOTL_SQL_LOCATION', 'belgiumcentral')
param databaseSku = readEnvironmentVariable('LOTL_DB_SKU', 'Standard_B1ms') // PostgreSQL only
param dailySpendCapUsd = '0.5' // US dollars of model use a day
param maxUsers = 3 // with sign-in, the first this many accounts to sign in may use the app
param llmBaseUrl = 'https://api.openai.com/v1'
param llmModel = 'gpt-6-luna'
param llmReasoningEffort = 'none'
// False while alerts are paused on the Admin page; the script reads that from Azure.
param alertsEnabled = bool(readEnvironmentVariable('LOTL_ALERTS_ENABLED', 'true'))
param budgetAmount = int(readEnvironmentVariable('LOTL_BUDGET', '10')) // billing currency, a month

param allowedIp = readEnvironmentVariable('LOTL_ALLOWED_IP')
param signInClientId = readEnvironmentVariable('LOTL_SIGNIN_CLIENT_ID', '') // empty: no sign-in
param googleClientId = readEnvironmentVariable('LOTL_GOOGLE_CLIENT_ID', '') // empty: no Google
param sqlAdminGroup = readEnvironmentVariable('LOTL_SQL_ADMIN_GROUP', '') // empty: the web app
param sqlAdminGroupId = readEnvironmentVariable('LOTL_SQL_ADMIN_GROUP_ID', '')

param deployerObjectId = readEnvironmentVariable('LOTL_DEPLOYER_ID')
param alertEmail = readEnvironmentVariable('LOTL_ALERT_EMAIL')
param budgetStartDate = readEnvironmentVariable('LOTL_BUDGET_START', '')

// The API and web app on Linux App Service, reachable from one IP address only. With sign-in,
// scripts/deploy.ps1 lifts that limit once it has seen that anonymous requests are refused.
// With PostgreSQL it reaches the database through the private network.
param location string
param planName string
param appName string
param sku string
param allowedIp string
param keyVaultName string
@secure()
param appInsightsConnectionString string
param llmBaseUrl string
param llmModel string
param llmReasoningEffort string
@description('Subnet for private network integration. Empty for none.')
param subnetId string
param databaseUrl string
param dailySpendCapUsd string
@description('Client ID of the Entra app registration people sign in to. Empty: no sign-in.')
param signInClientId string = ''
param signInIdentityName string
param tags object

// Built-in role "Key Vault Secrets User".
var secretsUser = '4633458b-17de-408a-b874-0445c86b69e6'
// The Free and Shared plans stop idle apps and have no health check or private network.
var freePlan = sku == 'F1' || sku == 'D1'
var signIn = !empty(signInClientId)

resource vault 'Microsoft.KeyVault/vaults@2023-07-01' existing = {
  name: keyVaultName
}

resource plan 'Microsoft.Web/serverfarms@2023-12-01' = {
  name: planName
  location: location
  tags: tags
  kind: 'linux'
  sku: {
    name: sku
    capacity: 1
  }
  properties: {
    reserved: true // required for Linux
  }
}

// Sign-in proves who the app is to Entra with this identity, so there is no client secret to
// keep or renew. It is used for nothing else.
resource signInIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = if (signIn) {
  name: signInIdentityName
  location: location
  tags: tags
}

resource app 'Microsoft.Web/sites@2023-12-01' = {
  name: appName
  location: location
  tags: tags
  kind: 'app,linux'
  identity: signIn
    ? {
        type: 'SystemAssigned, UserAssigned'
        userAssignedIdentities: {
          '${signInIdentity.id}': {}
        }
      }
    : {
        type: 'SystemAssigned'
      }
  properties: {
    serverFarmId: plan.id
    httpsOnly: true
    virtualNetworkSubnetId: empty(subnetId) ? null : subnetId
    siteConfig: {
      linuxFxVersion: 'PYTHON|3.12'
      appCommandLine: 'python -m uvicorn app.main:app --host 0.0.0.0 --port 8000'
      alwaysOn: !freePlan
      healthCheckPath: freePlan ? null : '/healthz'
      minTlsVersion: '1.2'
      ftpsState: 'Disabled'
      // Without sign-in, only one address gets in. With it, the script lifts this afterwards.
      ipSecurityRestrictionsDefaultAction: 'Deny'
      ipSecurityRestrictions: [
        {
          name: 'developer'
          action: 'Allow'
          priority: 100
          ipAddress: '${allowedIp}/32'
        }
      ]
      scmIpSecurityRestrictionsUseMain: true
      appSettings: concat([
        { name: 'SCM_DO_BUILD_DURING_DEPLOYMENT', value: 'true' }
        { name: 'LLM_BASE_URL', value: llmBaseUrl }
        { name: 'LLM_MODEL', value: llmModel }
        { name: 'LLM_REASONING_EFFORT', value: llmReasoningEffort }
        { name: 'LLM_API_KEY', value: '@Microsoft.KeyVault(VaultName=${keyVaultName};SecretName=llm-api-key)' }
        { name: 'OPENALEX_API_KEY', value: '@Microsoft.KeyVault(VaultName=${keyVaultName};SecretName=openalex-api-key)' }
        { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: appInsightsConnectionString }
        { name: 'OTEL_SERVICE_NAME', value: 'ask-a-lotl-api' }
        { name: 'OTEL_PYTHON_FASTAPI_EXCLUDED_URLS', value: 'healthz' } // probes are not traffic
        { name: 'RETRIEVAL_CACHE_DIR', value: '/home/data/retrieval-cache' }
        { name: 'DATABASE_URL', value: databaseUrl }
        { name: 'DATABASE_AUTH', value: 'entra' }
        { name: 'DAILY_SPEND_CAP_USD', value: dailySpendCapUsd }
        { name: 'AUTH_MODE', value: signIn ? 'appservice' : 'none' }
      ], signIn ? [
        { name: 'OVERRIDE_USE_MI_FIC_ASSERTION_CLIENTID', value: signInIdentity!.properties.clientId }
      ] : [])
    }
  }
}

// App Service signs people in before a request reaches the app. Who may sign in is set on the
// Entra application (assignment required), which the script manages.
resource signInSettings 'Microsoft.Web/sites/config@2023-12-01' = if (signIn) {
  parent: app
  name: 'authsettingsV2'
  properties: {
    platform: {
      enabled: true
      runtimeVersion: '~1'
    }
    globalValidation: {
      requireAuthentication: true
      unauthenticatedClientAction: 'RedirectToLoginPage'
      redirectToProvider: 'azureactivedirectory'
      excludedPaths: [ '/healthz' ] // answers without a sign-in, and says only that the app runs
    }
    identityProviders: {
      azureActiveDirectory: {
        enabled: true
        registration: {
          openIdIssuer: '${environment().authentication.loginEndpoint}${tenant().tenantId}/v2.0'
          clientId: signInClientId
          clientSecretSettingName: 'OVERRIDE_USE_MI_FIC_ASSERTION_CLIENTID'
        }
      }
    }
    login: {
      tokenStore: {
        enabled: true
      }
    }
    httpSettings: {
      requireHttps: true
    }
  }
}

// Deployments sign in with Microsoft Entra, so passwords for publishing are off.
resource noScmPassword 'Microsoft.Web/sites/basicPublishingCredentialsPolicies@2023-12-01' = {
  parent: app
  name: 'scm'
  properties: {
    allow: false
  }
}

resource noFtpPassword 'Microsoft.Web/sites/basicPublishingCredentialsPolicies@2023-12-01' = {
  parent: app
  name: 'ftp'
  properties: {
    allow: false
  }
}

resource appCanReadSecrets 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(vault.id, app.id, secretsUser)
  scope: vault
  properties: {
    principalId: app.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', secretsUser)
  }
}

// The client ID of the app's own identity, which Azure SQL needs.
resource identity 'Microsoft.ManagedIdentity/identities@2023-01-31' existing = {
  scope: app
  name: 'default'
}

output name string = app.name
output signInPrincipalId string = signIn ? signInIdentity!.properties.principalId : ''
output clientId string = identity.properties.clientId
output outboundAddresses string = app.properties.possibleOutboundIpAddresses
output principalId string = app.identity.principalId
output url string = 'https://${app.properties.defaultHostName}'

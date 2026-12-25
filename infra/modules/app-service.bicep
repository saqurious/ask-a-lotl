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
@description('OAuth client ID from Google Cloud, to offer Google as well as Microsoft. Not a secret.')
param googleClientId string = ''
@description('With sign-in, the first accounts to sign in get a place, up to this many.')
param maxUsers int
@description('Resource ID of the alert rule the Admin page can pause.')
param alertRuleId string
param tags object

// Built-in role "Key Vault Secrets User".
var secretsUser = '4633458b-17de-408a-b874-0445c86b69e6'
// The Free and Shared plans stop idle apps and have no health check or private network.
var freePlan = sku == 'F1' || sku == 'D1'
var signIn = !empty(signInClientId)
var google = signIn && !empty(googleClientId)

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

resource app 'Microsoft.Web/sites@2023-12-01' = {
  name: appName
  location: location
  tags: tags
  kind: 'app,linux'
  identity: {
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
        { name: 'MAX_USERS', value: string(maxUsers) }
        { name: 'ALERT_RULE_ID', value: alertRuleId }
        // Where the Admin page stores a new API key. See secret-write.bicep for the permission.
        { name: 'KEY_VAULT_URL', value: 'https://${keyVaultName}${environment().suffixes.keyvaultDns}' }
      ], signIn ? [
        // The script stores this secret and renews it.
        { name: 'MICROSOFT_PROVIDER_AUTHENTICATION_SECRET', value: '@Microsoft.KeyVault(VaultName=${keyVaultName};SecretName=sign-in-secret)' }
      ] : [], google ? [
        { name: 'GOOGLE_CLIENT_ID', value: googleClientId } // the script reads it on later runs
        { name: 'GOOGLE_PROVIDER_AUTHENTICATION_SECRET', value: '@Microsoft.KeyVault(VaultName=${keyVaultName};SecretName=google-client-secret)' }
      ] : [])
    }
  }
}

// App Service signs people in. Any Microsoft account can, work or personal, and with Google on
// any Google account; the API decides who has one of the places.
// With Microsoft alone, nothing unsigned reaches the app. To offer a choice, App Service has to
// let unsigned requests through to the app's own sign-in screen, and the API refuses them.
resource signInSettings 'Microsoft.Web/sites/config@2023-12-01' = if (signIn) {
  parent: app
  name: 'authsettingsV2'
  properties: {
    platform: {
      enabled: true
      runtimeVersion: '~1'
    }
    globalValidation: google ? {
      requireAuthentication: false
      unauthenticatedClientAction: 'AllowAnonymous'
    } : {
      requireAuthentication: true
      unauthenticatedClientAction: 'RedirectToLoginPage'
      redirectToProvider: 'azureactivedirectory'
      // Public: says only that the app runs, the privacy notice, how the app works, and the page shown after
      // signing out, with its pictures, and Google's proof that the site is ours.
      excludedPaths: [ '/healthz', '/privacy.html', '/how-it-works.html', '/signed-out.html', '/logo.png', '/logout.png', '/favicon.png', '/googled5143cab1b20fb49.html' ]
    }
    identityProviders: union({
      azureActiveDirectory: {
        enabled: true
        registration: {
          // 'common' accepts accounts from any directory and personal Microsoft accounts.
          openIdIssuer: '${environment().authentication.loginEndpoint}common/v2.0'
          clientId: signInClientId
          clientSecretSettingName: 'MICROSOFT_PROVIDER_AUTHENTICATION_SECRET'
        }
        login: {
          loginParameters: [ 'prompt=select_account' ] // lets someone switch accounts
        }
      }
    }, google ? {
      google: {
        enabled: true
        registration: {
          clientId: googleClientId
          clientSecretSettingName: 'GOOGLE_PROVIDER_AUTHENTICATION_SECRET'
        }
      }
    } : {})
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
output clientId string = identity.properties.clientId
output outboundAddresses string = app.properties.possibleOutboundIpAddresses
output principalId string = app.identity.principalId
output url string = 'https://${app.properties.defaultHostName}'

// Lets the app replace the two API keys from its Admin page. The role is granted on those two
// secrets only, not the vault, so the app cannot change the sign-in secret. scripts/deploy.ps1
// runs this after it has stored the keys, because a secret must exist to be granted.
param keyVaultName string
@description('Principal ID of the web app\'s managed identity.')
param principalId string

// Built-in role "Key Vault Secrets Officer".
var secretsOfficer = 'b86a8fe4-44ce-4948-aee5-eccb2c155cd7'
var secretNames = [ 'llm-api-key', 'openalex-api-key' ]

resource vault 'Microsoft.KeyVault/vaults@2023-07-01' existing = {
  name: keyVaultName
}

resource secrets 'Microsoft.KeyVault/vaults/secrets@2023-07-01' existing = [for name in secretNames: {
  parent: vault
  name: name
}]

resource appCanReplace 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for (name, i) in secretNames: {
  name: guid(vault.id, name, principalId, secretsOfficer)
  scope: secrets[i]
  properties: {
    principalId: principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', secretsOfficer)
  }
}]

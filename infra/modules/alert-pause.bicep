// Lets the app pause and resume its alert rule from the Admin page. It may change that rule
// only. Azure also asks to read what a rule watches and notifies, so it may read those two.
param ruleName string
param actionGroupName string
param appInsightsName string
@description('Principal ID of the web app\'s managed identity.')
param principalId string

var contributor = '749f88d5-cbae-40b8-bcfc-e573ddc772fa' // Monitoring Contributor
var reader = '43d0d8ad-25c7-4714-9337-8ba259a9fe05' // Monitoring Reader

resource rule 'Microsoft.Insights/scheduledQueryRules@2023-12-01' existing = {
  name: ruleName
}

resource actionGroup 'Microsoft.Insights/actionGroups@2023-01-01' existing = {
  name: actionGroupName
}

resource appInsights 'Microsoft.Insights/components@2020-02-02' existing = {
  name: appInsightsName
}

resource appCanPause 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(rule.id, principalId, contributor)
  scope: rule
  properties: {
    principalId: principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', contributor)
  }
}

resource appCanReadGroup 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(actionGroup.id, principalId, reader)
  scope: actionGroup
  properties: {
    principalId: principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', reader)
  }
}

resource appCanReadInsights 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(appInsights.id, principalId, reader)
  scope: appInsights
  properties: {
    principalId: principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', reader)
  }
}

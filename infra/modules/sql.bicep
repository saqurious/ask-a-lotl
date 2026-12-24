// Azure SQL on the free offer, for saved explorations and daily spend: 100,000 vCore
// seconds and 32 GB a month at no cost. It pauses when idle, and if the month's allowance
// runs out it stays paused until the next month instead of charging.
// No passwords: only Microsoft Entra sign-in. The administrator is an Entra group that holds
// the API's identity, or else that identity itself.
param location string
param serverName string
param databaseName string
param appName string
@description('Client ID of the app identity. SQL recognises an app by this, not its object ID.')
param appClientId string
@description('The addresses the app calls from. The Free plan has no private network.')
param appAddresses array
@description('Entra group that administers the server. The app must be a member. Empty: the app itself is the administrator.')
param adminGroupName string = ''
@description('Object ID of that group.')
param adminGroupId string = ''
param tags object

resource server 'Microsoft.Sql/servers@2023-08-01' = {
  name: serverName
  location: location
  tags: tags
  properties: {
    minimalTlsVersion: '1.2'
    publicNetworkAccess: 'Enabled' // closed to everyone but the addresses below
    // The app creates and changes its own tables, so it administers this one-app server,
    // itself or through the group. Every deployment writes this again.
    administrators: {
      administratorType: 'ActiveDirectory'
      azureADOnlyAuthentication: true
      principalType: empty(adminGroupId) ? 'Application' : 'Group'
      login: empty(adminGroupId) ? appName : adminGroupName
      sid: empty(adminGroupId) ? appClientId : adminGroupId
      tenantId: subscription().tenantId
    }
  }
}

resource database 'Microsoft.Sql/servers/databases@2023-08-01' = {
  parent: server
  name: databaseName
  location: location
  tags: tags
  sku: {
    name: 'GP_S_Gen5' // serverless
    tier: 'GeneralPurpose'
    family: 'Gen5'
    capacity: 2
  }
  properties: {
    useFreeLimit: true
    freeLimitExhaustionBehavior: 'AutoPause' // never 'BillOverUsage'
    maxSizeBytes: 34359738368 // 32 GB, the free size
    requestedBackupStorageRedundancy: 'Local'
    // autoPauseDelay is left to Azure: it refuses other values for a free database.
  }
}

// The server refuses changes made at the same time.
@batchSize(1)
resource appRules 'Microsoft.Sql/servers/firewallRules@2023-08-01' = [
  for (address, i) in appAddresses: {
    parent: server
    name: 'app-${i}'
    properties: {
      startIpAddress: address
      endIpAddress: address
    }
    dependsOn: [ database ]
  }
]

// The operations dashboard. Edit the queries in workbooks/operations.json.
param location string
param appInsightsId string
param tags object

resource workbook 'Microsoft.Insights/workbooks@2023-06-01' = {
  name: guid(resourceGroup().id, 'lotl-operations')
  location: location
  tags: tags
  kind: 'shared'
  properties: {
    displayName: 'Ask-a-Lotl operations'
    category: 'workbook'
    sourceId: appInsightsId
    serializedData: loadTextContent('../workbooks/operations.json')
  }
}

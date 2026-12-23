// Email alerts on the API's traces and metrics (design, section 10).
// Each query returns a row only when something is wrong. The budget alert is in budget.bicep.
param location string
param appInsightsId string
param alertEmail string
param tokenAlertPerDay int
param tags object

var alerts = [
  {
    name: 'slow-maps'
    description: '95% of maps should finish within 12 seconds. Open the workbook and see which step is slow.'
    window: 'PT15M'
    every: 'PT5M'
    severity: 2
    query: 'dependencies | where name == "exploration" and success == true | summarize runs = sum(itemCount), p95 = percentile(duration, 95) | where runs >= 3 and p95 > 12000'
  }
  {
    name: 'failed-explorations'
    description: 'An exploration ended with an error. See docs/runbooks.'
    window: 'PT10M'
    every: 'PT5M'
    severity: 2
    query: 'customMetrics | where name == "map.failed" | where tostring(customDimensions.reason) != "No papers found" | summarize failures = sum(valueSum) | where failures > 0'
  }
  {
    name: 'model-errors'
    description: 'More than 5% of model calls are failing. See docs/runbooks/llm-throttling.md.'
    window: 'PT10M'
    every: 'PT5M'
    severity: 2
    query: 'dependencies | where name startswith "llm." | summarize calls = sum(itemCount), bad = sumif(itemCount, success == false) | where bad >= 2 and bad * 100.0 / calls > 5'
  }
  {
    name: 'openalex-errors'
    description: 'More than 10% of OpenAlex searches are failing. See docs/runbooks/openalex-outage.md.'
    window: 'PT10M'
    every: 'PT5M'
    severity: 2
    query: 'dependencies | where name == "openalex.search" | summarize calls = sum(itemCount), bad = sumif(itemCount, success == false) | where bad >= 2 and bad * 100.0 / calls > 10'
  }
  {
    name: 'token-use'
    description: 'The model has used more tokens in the last day than expected.'
    window: 'P1D'
    every: 'PT1H'
    severity: 3
    query: 'customMetrics | where name in ("llm.input_tokens", "llm.output_tokens") | summarize tokens = sum(valueSum) | where tokens > ${tokenAlertPerDay}'
  }
]

resource email 'Microsoft.Insights/actionGroups@2023-01-01' = {
  name: 'ag-lotl'
  location: 'global'
  tags: tags
  properties: {
    groupShortName: 'lotl'
    enabled: true
    emailReceivers: [
      {
        name: 'developer'
        emailAddress: alertEmail
        useCommonAlertSchema: true
      }
    ]
  }
}

resource rules 'Microsoft.Insights/scheduledQueryRules@2023-12-01' = [
  for alert in alerts: {
    name: 'lotl-${alert.name}'
    location: location
    tags: tags
    properties: {
      displayName: 'lotl-${alert.name}'
      description: alert.description
      severity: alert.severity
      enabled: true
      scopes: [ appInsightsId ]
      evaluationFrequency: alert.every
      windowSize: alert.window
      criteria: {
        allOf: [
          {
            query: alert.query
            timeAggregation: 'Count'
            operator: 'GreaterThan'
            threshold: 0
            failingPeriods: {
              numberOfEvaluationPeriods: 1
              minFailingPeriodsToAlert: 1
            }
          }
        ]
      }
      actions: {
        actionGroups: [ email.id ]
      }
    }
  }
]

output actionGroupId string = email.id

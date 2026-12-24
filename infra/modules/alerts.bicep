// One email alert on the API's traces and metrics (design, section 10). One rule costs
// less than one per check. The budget alert is in budget.bicep.
param location string
param appInsightsId string
param alertEmail string
param tokenAlertPerDay int
@description('False while the owner has paused alerts on the Admin page. The deploy script passes it.')
param enabled bool = true
param tags object

// One row for each check that fails, so nothing is returned when all is well. The look back
// is longer than the 15 minutes between runs, so late telemetry is not missed.
var query = '''
union
  (dependencies | where timestamp > ago(20m) and name == "exploration" and success == true
    | summarize runs = sum(itemCount), p95 = percentile(duration, 95)
    | where runs >= 3 and p95 > 12000 | project problem = "slow maps"),
  (customMetrics | where timestamp > ago(20m) and name == "map.failed" and tostring(customDimensions.reason) != "No papers found"
    | summarize failures = sum(valueSum) | where failures > 0 | project problem = "failed explorations"),
  (dependencies | where timestamp > ago(20m) and name startswith "llm."
    | summarize calls = sum(itemCount), bad = sumif(itemCount, success == false)
    | where bad >= 2 and bad * 100.0 / calls > 5 | project problem = "model errors"),
  (dependencies | where timestamp > ago(20m) and name == "openalex.search"
    | summarize calls = sum(itemCount), bad = sumif(itemCount, success == false)
    | where bad >= 2 and bad * 100.0 / calls > 10 | project problem = "search errors"),
  (customMetrics | where timestamp > ago(1d) and name in ("llm.input_tokens", "llm.output_tokens")
    | summarize tokens = sum(valueSum) | where tokens > __TOKENS__ | project problem = "high token use"),
  (requests | where timestamp > ago(20m) and resultCode == "503"
    | summarize refused = sum(itemCount) | where refused > 0 | project problem = "database unavailable")
'''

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

resource health 'Microsoft.Insights/scheduledQueryRules@2023-12-01' = {
  name: 'lotl-health'
  location: location
  tags: tags
  properties: {
    displayName: 'lotl-health'
    description: 'Ask-a-Lotl has a problem. The email names it under "problem"; see docs/runbooks.'
    severity: 2
    enabled: enabled
    scopes: [ appInsightsId ]
    evaluationFrequency: 'PT15M'
    windowSize: 'P1D' // the token check needs a day; the others filter to 20 minutes
    criteria: {
      allOf: [
        {
          query: replace(query, '__TOKENS__', string(tokenAlertPerDay))
          timeAggregation: 'Count'
          operator: 'GreaterThan'
          threshold: 0
          // Each problem alerts on its own, so one that is open does not hide the next.
          dimensions: [
            { name: 'problem', operator: 'Include', values: [ '*' ] }
          ]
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

output actionGroupId string = email.id

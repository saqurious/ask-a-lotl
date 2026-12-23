# Runbook: OpenAlex searches are failing

**Alert:** `lotl-health` with problem "search errors", or explorations ending in "Literature search failed".

## Find the cause

In Application Insights, open **Logs**:

```kusto
traces | where timestamp > ago(1h) and message has "failed" | order by timestamp desc | project timestamp, message
```

| The log says | Cause | Do this |
|---|---|---|
| `HTTP 401` or `403` | The key is wrong or missing | Set the secret `openalex-api-key` in Key Vault, then run `.\scripts\deploy.ps1 -CodeOnly` |
| `budget is used up` or `HTTP 429` | Today's OpenAlex allowance is spent | Wait for the next day, or add credit to the OpenAlex account |
| `HTTP 5xx` or `network error` | OpenAlex or the network is down | Wait, and check again |
| `HTTP 400` | A query OpenAlex cannot read | A fault in `build_queries`; note which interests caused it |

## What users see meanwhile

Terms searched in the last 7 days still work, from the retrieval cache. If every search fails and an older cache entry exists, it is used and marked as stale. Other terms end with an error.

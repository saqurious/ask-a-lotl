# Runbook: model calls are failing or throttled

**Alert:** `lotl-health` with problem "model errors", or explorations ending in "Language model unavailable".

## Find the cause

In Application Insights, open **Logs**:

```kusto
traces | where timestamp > ago(1h) and message has "model" | order by timestamp desc | project timestamp, message
```

| The log says | Cause | Do this |
|---|---|---|
| `HTTP 401` or `403` | The key is wrong or lacks access to the model | Set the secret `llm-api-key` in Key Vault, then run `.\scripts\deploy.ps1 -CodeOnly` |
| `HTTP 429` | Rate limit or no credit left | Check usage and billing with the provider; lower `LLM_MAX_PARALLEL` for a rate limit |
| `HTTP 404` | The model name is wrong or was withdrawn | Change `llmModel` in `infra/params/staging.bicepparam` and deploy again |
| `HTTP 5xx`, `Cannot reach` or `interrupted` | The provider or the network is down | Wait, and check the provider's status page |

## What users see meanwhile

Papers are still listed. If the call for the themes fails, the exploration ends with an error. If one gap call fails, that theme shows a note and the others appear. There is no cache of generated maps yet.

# Ask-a-Lotl Curiosity Explorer: Technical Design (Beta v1.0)

**Status:** Draft for review, revised 23 December 2026
**Companion documents:** Business Requirement Document (BRD) and Functional Requirement Document (FRD), Beta v1.0
**Purpose:** Turn the agreed design decisions into an implementable architecture. This is also the design basis for the Azure portfolio project, with AI and operations/monitoring as the showcase areas.

---

## 1. Summary

Ask-a-Lotl turns a vague research interest into a set of candidate research gaps. A user enters interests, the system retrieves scholarly papers from OpenAlex, builds a concept graph from the papers' topic tags, and asks a language model, through an OpenAI-compatible API, to turn that graph into clusters and then one gap statement per cluster. Every gap links back to the papers that support it. Users sign in with email, Google, or Microsoft, and saved explorations are stored server-side as snapshots.

The beta is hosted on Azure in an EU region. Where model processing happens depends on the LLM endpoint (see section 9).

---

## 2. Decision Log

IDs match `04-ask-a-lotl-design-decisions.md`, which is the master record.

| ID | Area | Decision | Rationale |
|---|---|---|---|
| D1 | Grounding | Literature-grounded generation: retrieve papers first, then generate clusters and gaps from them | Reduces the risk of suggesting gaps that have already been published |
| D2 | Gap verification | Topic-pair count across OpenAlex plus embedding similarity against the pool. Matches get a plain notice, not silent removal | No extra LLM call; keeps the user informed |
| D3 | Retrieval source | OpenAlex | Covers all disciplines, with abstracts and topic tags |
| D4 | Graph | GraphRAG-style concept graph with OpenAlex topics as nodes (no LLM entity extraction) | Fast and free to build |
| D5 | Persistence | Accounts with server-side storage (PostgreSQL) | Returning sessions and cross-device access |
| D6, D7 | Sign-in | Microsoft Entra External ID: email, Google, Microsoft | Managed, free to 50,000 MAU; institutional SSO deferred |
| D8 | Saved explorations | Versioned snapshots; regenerate only on `Generate New Sparks`; candidates reference stable gap IDs | Fast reopening and reliable candidates |
| D9 | Unsaved work | Maps are stored as server drafts; typed input and unsent edits are cached in `localStorage` | FRD state persistence requirement |
| D10 | LLM | OpenAI-compatible API with a configurable URL; local endpoint for development; streaming | Developer's choice of provider; no code change to switch |
| D12, D13 | Hosting | Microsoft Azure, EU region (Belgium Central or West Europe) | Portfolio goal; stored data stays in the EU |
| D16 | Vector search | No Azure AI Search in the beta. Similarity runs in memory over the pool | About $70 a month for no user-facing benefit at this pool size |
| D31 | Python tooling | uv, with a committed lock file | Repeatable installs |
| D32 | Cluster map | React Flow | HTML nodes make keyboard access easier |
| D33 | Link weights | Each work with both topics counts 1 | Second and third topic scores are often near zero; rank weighting is deferred |
| D34 | Gap ordering | Pairs that cross two search terms are listed first | Matches the goal of finding intersections |
| D35 | Search scope | Title and abstract search; retracted works, Zenodo and figshare uploads and records without a page excluded; optional minimum year, off by default | Keeps results on topic, drops unreviewed sources and dead ends, and keeps older work |
| D36 | Gap citations | At least 2 papers, all from those supplied to that call; the model may answer that there is no gap | Avoids invented sources and forced connections |
| D37 | Streaming | Server-sent events on the `POST` response; errors after the stream starts are `error` events | Shows clusters before gaps without a job queue |

---

## 3. Architecture

```
                 ┌──────────────────────────────┐
  User browser ──┤ Azure Front Door (optional)  │
  (React SPA)    └──────────────┬───────────────┘
        │                       │
        │ OIDC (PKCE)           │ HTTPS / SSE
        ▼                       ▼
┌────────────────────┐   ┌────────────────────────────────────┐
│ Entra External ID  │   │ API (App Service, FastAPI)         │
│ email, Google, MS  │   │  - JWT validation (JWKS)           │
└────────────────────┘   │  - Generation pipeline             │
                         │  - Graph builder (in-memory)       │
                         │  - Similarity check (in-memory)    │
                         └──┬──────────────┬─────────────┬────┘
                            │              │             │
             ┌──────────────┘              │             └──────────────┐
             ▼                             ▼                            ▼
┌────────────────────┐        ┌────────────────────┐        ┌───────────────────┐
│ PostgreSQL Flex.   │        │ Key Vault          │        │ Blob Storage      │
│ users, explorations│        │ API keys           │        │ exports           │
│ candidates, papers │        │ (managed identity) │        │                   │
└────────────────────┘        └────────────────────┘        └───────────────────┘

External services called by the API:
┌────────────────────┐        ┌────────────────────┐        ┌───────────────────┐
│ OpenAlex API       │        │ Azure OpenAI       │        │ LLM endpoint      │
│ works, topics      │        │ embeddings         │        │ clusters and gaps │
└────────────────────┘        └────────────────────┘        └───────────────────┘

Observability: Application Insights (OpenTelemetry), Log Analytics, Azure Monitor alerts
Delivery: GitHub Actions (OIDC to Azure), Bicep templates, staging and production slots
```

**Frontend hosting:** the React app is served from Azure Static Web Apps (Free tier). The API accepts cross-origin requests from that origin only.

**Azure services in scope:** Entra External ID, Static Web Apps, App Service, Azure Database for PostgreSQL Flexible Server, Azure OpenAI (embeddings), Key Vault, Blob Storage, Application Insights, Log Analytics, Azure Monitor, Cost Management, GitHub Actions with OIDC federation.

**Hosting choice:** the beta uses App Service for the API, on a tier that supports deployment slots (Premium v3 P0v3; Basic does not support slots). Azure Container Apps, which can scale to zero, is evaluated in v2 (see R5).

---

## Technology Stack and Tooling

| Area | Choice |
|---|---|
| Python | 3.12, packages managed with **uv** (`api/pyproject.toml`, `api/uv.lock`) |
| API | FastAPI, Uvicorn, pydantic-settings |
| Data | SQLAlchemy (async), asyncpg, Alembic |
| External calls | `openai` client for the LLM and embeddings, httpx for OpenAlex |
| Graph and similarity | igraph (Leiden, betweenness), NumPy |
| Auth | PyJWT in the API, MSAL in the web app |
| Export | markdown-it-py, python-docx, fpdf2 |
| Web | React, Vite, React Flow (`@xyflow/react`); npm packages |
| Quality | pytest, pytest-asyncio, respx, Ruff, mypy, Vitest, Testing Library |

`scripts/install-deps.ps1` installs both sets of dependencies. Lock files (`uv.lock`, `package-lock.json`) are committed.

---

## LLM Provider

The API talks to the model through an **OpenAI-compatible API**. The endpoint and model are configuration, so changing provider needs no code change.

| Setting | Purpose | Local example |
|---|---|---|
| `LLM_BASE_URL` | Endpoint root | `http://localhost:11434/v1` |
| `LLM_API_KEY` | Key, or a dummy value if the local server ignores it | `local` |
| `LLM_MODEL` | Model name as the server lists it | your local model |
| `LLM_CONTEXT_TOKENS` | Context size the server is set to | `16384` |
| `LLM_MAX_PARALLEL` | Gap calls sent at once | `1` |
| `LLM_REASONING_EFFORT` | Reasoning models only; empty means not sent | empty |

**Local development and prototype:** `LLM_BASE_URL` points to a server on the developer's machine.

**Staging and production:** App Service cannot reach `localhost` on your machine, so these need an endpoint it can reach. This is open (O17). Azure OpenAI is the suggested option, as it keeps the calls in Azure and offers EU processing. Do not expose a laptop to the internet for this.

**Compatibility checks, per server and model:**
- Streaming works, and token usage is reported.
- Ask for JSON schema output where supported. Always validate the response in the API and retry once.
- Reasoning models count reasoning tokens against the output limit, so a reply can be cut off or empty. Start with `LLM_REASONING_EFFORT=none`. With a higher effort the client adds 4,000 tokens to each limit.
- The client switches to `max_completion_tokens` or drops `temperature` when a server rejects them.
- Set the context size explicitly and check prompt length before sending, because some local servers cut long prompts without an error.
- Some local servers process one request at a time, so parallel gap calls may save no time.

The URL and key are server-side settings only. Users can never supply them.

---

## 4. Generation Pipeline

Each generation runs in the steps below. Timings are design budgets, not measurements.

| Step | What happens | Budget | Failure behavior |
|---|---|---|---|
| 1. Normalize | Clean seed terms (at most 4), compute a keyword-set hash | <10 ms | Reject empty input |
| 2. Retrieve | Search OpenAlex titles and abstracts for each term and each pair of terms, in parallel (at most 10 searches), excluding retracted works, Zenodo and figshare uploads, and records with neither a page address nor a DOI. Each paper links to its primary location's page, else its DOI. A minimum publication year can be set (`RETRIEVAL_MIN_YEAR`); it is off by default. Merge, remove duplicates and keep up to 60 works, taking pair results first. Rebuild abstracts from the inverted index and keep authors. Cache by keyword hash (7-day TTL; a local folder until the database exists) | 1–1.5 s (cache hit: ~0) | Retry with backoff on 429; on failure, return the most recent cached result, if any |
| 3. Build graph | Nodes = OpenAlex topics; link weight = number of works with both topics; Leiden communities, each named after its largest topic; bridge topics via betweenness; candidate gaps as below | <300 ms | Below 15 works, skip the graph and use plain retrieval, with a notice in the UI |
| 4a. Generate clusters | One LLM call using titles and topics: hub and clusters (ID, label, short summary, node IDs), streamed | First cluster at about 3–5 s from the start | On invalid JSON, retry once; then show an error with the retrieved papers |
| 4b. Generate gaps | One LLM call per cluster, in parallel (`LLM_MAX_PARALLEL`, default 4), using up to 12 abstracts of 150 words for its topic pair: title, gap text, 2–4 source work IDs. The model may answer that there is no gap | See latency note | Retry once per cluster; a failed cluster does not block the others |
| 5. Validate | Drop any gap citing a work that was not supplied to its call; re-check the node pair against the graph; count works combining the two topics across all of OpenAlex; compare the gap text with pool abstracts (Azure OpenAI embeddings) | <1 s | Notices never block output |
| 6. Persist | Save a new snapshot version with `generated_at`, model, prompt version and pool hash | <100 ms | Show the result, but warn that the save failed |

The server assigns gap IDs. The domain tag comes from the OpenAlex field or subfield of the source works.

**Candidate details:** when a user adds a gap, one further LLM call writes the problem statement, scope, key question, focus summary and proposed questions. The card appears immediately and the details fill in. If the call fails, the candidate is kept and can be retried. This keeps the map output small.

**Latency (not yet verified):** the target is first clusters in 3–5 s and a full map in 6–10 s. Speed now depends on the chosen model and hardware. Map output is limited to about 1,100 tokens (clusters 300, each gap 200), so meeting the target needs roughly 160–220 tokens per second if calls run one after another. Run a latency test before build. If it misses, use a smaller or faster model, or revise the target.

**First measurement (23 December):** `claude-sonnet-5-5` through a hosted gateway gave a first token in about 1.2–1.3 s and about 118 tokens per second, and two simultaneous requests ran in parallel. The check script's rough full-map estimate is 17 s with calls one after another. With gap calls in parallel it is about 9 s, but four or more parallel calls and the full pipeline have not been timed.

**`Generate New Sparks`:** reuses the retrieval cache, skips the generation cache, and passes earlier gap titles and topic pairs as items to avoid.

**Candidate gaps:** two topics that are each on at least 3 works and share at most 1, where at least 1 paper would be expected to have both. Pairs that cross two search terms come first, then pairs across communities, then those furthest below the number expected by chance. At most 8 pairs, and each topic appears in at most 2. With about 60 works a rare pair can easily be chance, so it is a lead to check in step 5, not a finding.

**Deferred:** weighting links by a topic's rank on the work.

**Similar-work notice:** shown when the topic-pair count or the similarity score is above its threshold. It is a yes/no notice with no score, so it does not become the deferred novelty badge. OpenAlex topics are broad, so a high pair count shows that the combination is studied, not that the exact question is answered. Tune thresholds on the evaluation set.

**Prompt rules:**
- Paper abstracts are untrusted data. Instructions inside them are ignored, and the prompt says so.
- Each gap must cite only work IDs from the supplied pool.
- Gap wording is phrased as an open question, not a claim that nothing has been studied.

---

## 5. Data Model

PostgreSQL, with the schema managed by migrations.

```
users
  id                uuid        PK
  external_subject  text        unique (Entra "sub" + issuer)
  email             text
  created_at        timestamptz

explorations
  id                 uuid        PK
  user_id            uuid        FK users.id, indexed
  title              text
  seed_terms         text[]
  current_version_id uuid        FK exploration_versions.id
  saved_at           timestamptz null = draft
  updated_at         timestamptz

exploration_versions
  id                uuid        PK
  exploration_id    uuid        FK explorations.id
  version_no        int
  snapshot          jsonb       clusters, hub, gaps (stable IDs), edges
  pool_hash         text
  model_version     text
  prompt_version    text
  generated_at      timestamptz

candidates
  id                 uuid        PK
  exploration_id     uuid        FK explorations.id
  version_id         uuid        FK exploration_versions.id
  user_id            uuid        FK users.id
  gap_id             text        stable ID inside that version
  title              text        copied from the gap
  gap_text           text        copied from the gap
  domain_tag         text
  source_work_ids    text[]      copied from the gap
  problem_statement  text
  scope              text
  key_question       text
  focus_summary      text
  proposed_questions text[]
  status             text        'saved' | 'lead'
  added_at           timestamptz
  UNIQUE (exploration_id, gap_id)

papers                            -- cache of OpenAlex works
  openalex_id       text        PK
  title             text
  abstract          text
  authors           text[]
  year              int
  doi               text
  url               text        primary location page, else DOI
  topics            jsonb
  fetched_at        timestamptz

retrieval_cache
  keyword_hash      text        PK
  work_ids          text[]
  fetched_at        timestamptz

generation_cache                  -- reused for repeat terms and LLM throttling
  keyword_hash      text
  prompt_version    text
  model_version     text
  output            jsonb
  created_at        timestamptz
  PK (keyword_hash, prompt_version, model_version)

daily_spend
  day               date        PK
  llm_cost_usd      numeric
```

**Key rules:**
- A version is immutable. Regenerating adds a version, and existing candidates keep pointing at their own.
- Candidates reference gap IDs, never array positions.
- Deleting a user cascades to explorations, versions and candidates (GDPR erasure).

---

## 6. API Surface

| Method | Path | Purpose |
|---|---|---|
| POST | `/v1/explorations` | Create a draft from seed terms (streams the generation, SSE) or from a preview map |
| GET | `/v1/explorations` | List the user's explorations |
| GET | `/v1/explorations/{id}` | Load a saved snapshot |
| PATCH | `/v1/explorations/{id}` | Rename |
| POST | `/v1/explorations/{id}/save` | `Save Exploration`: mark the draft as saved |
| POST | `/v1/explorations/{id}/regenerate` | `Generate New Sparks`; creates a new snapshot version (SSE) |
| GET | `/v1/candidates` | All of the user's candidates, filtered by keyword, domain or `lead` (`Saved Topics` and its badge count) |
| POST | `/v1/explorations/{id}/candidates` | Add a gap as a candidate and generate its details |
| PATCH | `/v1/candidates/{id}` | Set `saved` or `lead` |
| DELETE | `/v1/candidates/{id}` | Remove a candidate |
| POST | `/v1/prospectus` | Build the prospectus draft from selected candidates (Markdown) |
| POST | `/v1/prospectus/export` | Convert the edited Markdown to `.docx` or `.pdf` |
| DELETE | `/v1/me` | Delete the account and all data |
| GET | `/v1/me/export` | Export the user's data as JSON |
| GET | `/healthz` | Health probe for App Service and monitoring |

**Conventions:** JSON over HTTPS; all routes require a valid bearer token except `/healthz`; errors return RFC 7807 problem details.

### Built so far (23 December)

`POST /v1/explorations` and `GET /healthz` run locally. The request body is `{"interests": "..."}` (up to 500 characters). There is no sign-in, database, rate limit or spending cap yet, so the API must not be reachable by others. `docs/api/openapi.yaml` describes what is built.

```
uv run --project api uvicorn app.main:app --app-dir api
uv run --project api python eval/try_api.py --interests "sleep, social media"
```

The response is a stream of server-sent events:

| Event | Content |
|---|---|
| `status` | `retrieving`, then `generating` |
| `papers` | Terms used, cache flags, warnings and the pool (title, authors, year, DOI, link; no abstracts) |
| `clusters` | Hub, graph notice and clusters |
| `gap` | One per cluster, in the order they finish; `gap` is null when there is none, with a note |
| `done` | Model, prompt version, gap count, timings, tokens and number of LLM calls |
| `error` | Problem details; ends the stream |

- Bad input (422) and missing configuration (503) are ordinary HTTP errors. A failure after the stream has started arrives as an `error` event, because the status is already 200.
- Messages from OpenAlex and the model provider go to the API log, not to the client.
- A comment line is sent after 15 quiet seconds to keep the connection open.
- If the client disconnects, the unfinished model calls are cancelled.

---

## 7. Authentication and Authorization

- **Provider:** Microsoft Entra External ID tenant, with email one-time-code sign-in, Google as a social identity provider, and Microsoft account sign-in.
- **Frontend:** OpenID Connect Authorization Code flow with PKCE. Tokens are never stored in `localStorage`.
- **API:** validates the access token signature against the tenant JWKS, checks issuer, audience, and expiry, then maps the `sub` claim to a `users` row. The row is created on first sign-in.
- **Authorization:** every query is scoped by `user_id`. There are no admin roles in the beta.
- **Future SSO:** institutional SSO is added as a federation in the same tenant, with no change to the API.

---

## 8. Frontend Notes

- React single-page app built with Vite. Layout and components follow the FRD screens.
- Cluster map: React Flow, with the hub at the center. Its nodes are HTML elements, so they can take keyboard focus and labels. Keyboard order and behavior still need testing.
- SSE client for streamed generation. Clusters render as they arrive, and gap cards fill in as they're validated. The stream comes from a `POST`, so the client reads it with `fetch`; the browser's `EventSource` only supports `GET`.
- Gap cards show source paper links and, where needed, the similar-work notice.
- Each seed chip has a pre-generated preview map shipped with the app, shown after sign-in.
- Typed input and unsent prospectus edits are written to `localStorage` and restored on load. Generated maps are stored on the server as drafts.
- Responsive layout: right rail becomes a slide-over drawer below 1280 px, per the FRD.
- WCAG AA contrast: dark text (`#1A1A1A`) on coral, white text on teal, no coral text on white or teal. Keyboard navigation for chips, nodes, and candidate actions.

---

## 9. Security and Privacy

- **Secrets:** LLM and OpenAlex keys in Key Vault, read through the App Service managed identity. No secrets in configuration files or the repository.
- **Network:** PostgreSQL reached over a private endpoint. Key Vault restricted to the app's network where supported.
- **Transport:** HTTPS only, with TLS 1.2 minimum.
- **Personal data:** email address and exploration content only. No profile data beyond that.
- **Data residency:** stored user data stays in the chosen EU region. Where model processing happens depends on the endpoint: a local server keeps it on that machine; for a hosted one, confirm the processing region.
- **Third parties:** interest terms go to OpenAlex; interest terms and paper abstracts go to the configured LLM endpoint. The privacy notice must name the deployed provider and processing region.
- **Embeddings:** use an Azure OpenAI deployment type that processes in the EU (not a global one), and confirm it is available in the chosen region.
- **Telemetry:** analytics events and traces contain no interest text or email address.
- **GDPR:** export (`GET /v1/me/export`) and erasure (`DELETE /v1/me`) endpoints, and a retention rule for inactive accounts (to be confirmed).
- **Prompt injection:** retrieved text is treated as data. Gap IDs and work IDs are validated server-side, so a manipulated response cannot cite papers outside the pool.
- **Rate limiting:** per-user limits on generation and candidate endpoints.
- **Hard spending cap:** before each LLM call, check `daily_spend`, computed from token counts and configured prices. At the cap (starting value $10 a day), stop new LLM calls and serve cached or saved maps with a notice. A local endpoint has no per-call price, so per-user rate limits apply there.

---

## 10. Observability (Portfolio Focus)

**Tracing:** OpenTelemetry spans for each request and each pipeline step (normalize, retrieve, build graph, generate, validate, persist). The span for the LLM call records model, input tokens, output tokens, and time to first token.

**Custom metrics:**

| Metric | Use |
|---|---|
| `map.time_to_first_content` | Perceived latency (streamed clusters) |
| `map.time_to_complete` | Full pipeline latency against the SLO |
| `llm.input_tokens`, `llm.output_tokens` | Cost per generation |
| `llm.cost_usd` (computed) | Budget tracking by model and by day |
| `retrieval.cache_hit` | Effectiveness of the OpenAlex cache |
| `gaps.dropped_invalid_citation` | Model reliability |
| `gaps.warned_similarity` | Duplicate-gap rate |

**Product KPIs (Application Insights custom events):**

| BRD KPI | Events |
|---|---|
| Activation rate | `app_first_opened`, `interest_submitted`, `map_generated` |
| Shortlist conversion | `session_started`, `candidate_added` |
| Export rate | `session_started`, `prospectus_export_clicked` |
| Time to first saved candidate | `session_started` to first `candidate_added` |

**SLOs (beta, confirm after the latency test):**
- 95% of maps complete within 10 seconds
- 99% of API requests succeed, excluding client errors
- Invalid-citation rate: 0% after validation

**Alerts (Azure Monitor):**
- p95 completion time above 12 seconds for 15 minutes
- LLM 429 or 5xx rate above 5% for 10 minutes
- OpenAlex failure rate above 10% for 10 minutes
- Daily LLM cost above the set threshold
- Azure budget at 80% and 100%

**Dashboards:** one workbook for user-facing latency and errors, one for LLM usage and cost, one for dependency health.

**Runbooks:** written for the two likely incidents. (1) LLM throttling: the app falls back to `generation_cache` for the same terms and shows a notice. (2) OpenAlex outage: the app uses the retrieval cache and disables new generations for uncached terms.

---

## 11. Cost Model

Estimates from published list prices, which vary by source and region. Confirm them in the Azure pricing calculator.

**Assumptions:** 500 monthly active users, 4 generations each (2,000 total). LLM charges depend on the deployed endpoint (O17) and are not included in the total. A local endpoint has no API charge.

| Component | Estimate (USD/month) | Notes |
|---|---|---|
| LLM | Depends on provider | About 21k input and 1.2k output tokens per map, plus 4k and 500 per candidate |
| App Service (Premium v3 P0v3, Linux) | ~$57–62 | Needed for deployment slots; check availability in the region |
| Static Web Apps (Free) | $0 | Frontend |
| PostgreSQL Flexible Server (Burstable B1ms) | ~$15–25 | Plus storage |
| Entra External ID | $0 | Free up to 50,000 MAU |
| Azure OpenAI embeddings | <$5 | Low volume |
| Key Vault, Blob, App Insights | ~$5–15 | Depends on telemetry volume |
| OpenAlex | $0 within free usage | $1 a day free |
| **Total excluding LLM** | **~$80–105** | |

**Idle baseline:** about $80–100 a month.

**OpenAlex budget:** an uncached generation uses up to about $0.011 (10 searches plus topic-pair counts), so the free $1 covers about 90 a day. The average here is about 67 a day, so busy days may need prepaid usage or a limit.

**Levers:** a smaller model for clusters; the generation cache for repeat terms.

---

## 12. Testing and Evaluation

**Unit tests:** abstract reconstruction from the inverted index, graph construction, community detection on fixed fixtures, validation rules.

**Contract tests:** LLM output must match the JSON schema. Recorded responses are used in CI so tests do not call the API.

**Evaluation set:** 20 seed topics across disciplines, each with expected clusters and a reviewer's list of plausible gaps. Measured per prompt or model change:
- Invalid-citation rate (must be 0% after validation)
- Duplicate-gap rate (gaps above the similarity or topic-pair threshold)
- Whether the cited papers support each gap (reviewer check)
- Reviewer rating of gap usefulness (1–5)
- Run-to-run stability for the same input

**Latency test (before build):** time the two-stage generation with realistic inputs and compare candidate models.

**Load test:** a small k6 scenario (for example, 20 concurrent users) against staging, to check latency percentiles and the rate-limit behavior.

**Accessibility:** automated checks in CI, plus a manual keyboard pass before each release.

---

## 13. Delivery and Infrastructure as Code

**Repository layout (proposed):**

```
/infra                 Bicep modules: identity, data, compute, monitoring
/api                   FastAPI service, pipeline, graph builder, tests
/web                   React SPA (Static Web Apps), preview maps, tests
/eval                  evaluation topics, scripts, reports; latency/check_llm.py
/scripts               install-deps.ps1
/load                  load test scripts
/docs                  BRD, FRD, this design, cost model, runbooks
.github/workflows      build, test, deploy (staging then production)
```

**Environments:** `dev` (ad hoc), `staging` (deployed on each merge to main), `prod` (manual approval). Staging and production use App Service deployment slots with swap.

**CI/CD:** GitHub Actions authenticates to Azure with OIDC federation, so no long-lived credentials are stored. Python jobs install with `uv sync --locked`. For App Service, the build exports `requirements.txt` from the lock file (`uv export --no-dev --no-emit-project`). Web jobs use `npm ci`. Pipeline stages: lint, unit tests, contract tests, Bicep validation, deploy to staging, smoke test, optional evaluation run, approval, swap to production.

---

## 14. Risks and Open Decisions

| # | Item | Options | Owner / next step |
|---|---|---|---|
| R1 | Full-map latency may exceed the 6–10 s target | Two-stage generation; faster model; revised target | Latency test before build |
| R2 | OpenAlex topics are coarse for niche intersections | Accept for beta; revisit with LLM-extracted concepts in v2 | Note in known limitations |
| R3 | Missing abstracts in OpenAlex (inverted index gaps) | Drop works without abstracts from the pool, or keep title-only | Decide with eval set |
| R4 | Small pools produce weak communities | Minimum pool size and plain-retrieval fallback (in design) | Tune during evaluation |
| R5 | API host: App Service or Container Apps | Beta uses App Service for simplicity; Container Apps (scale-to-zero) evaluated in v2 | Revisit in v2 planning |
| R6 | Local model quality or speed falls short, or differs from the deployed model | Test both against the same evaluation set | Phase 0 and each model change |
| R7 | Azure AI Search | Resolved: dropped for the beta; similarity check runs in memory | Revisit in v2 if a shared paper cache is added |
| R8 | Model choice for clusters vs. gaps | Single model in beta; split later | Revisit after eval results |
| R9 | Retention policy for inactive accounts | To be defined with legal input | Before public launch |
| R10 | Sign-in for institutions beyond Microsoft and Google | Federate later in the same tenant | Post-beta |
| R11 | Broad topics make the topic-pair notice too frequent or too weak | Tune threshold; drop the count if it adds no signal | Evaluation set |
| R12 | Retention of unsaved drafts | To be defined with R9 | Before public launch |

---

## 15. Milestones

1. **Foundation:** latency test first; then repository, Bicep for identity, database, App Service, Static Web Apps, Key Vault, monitoring. Sign-in working end to end.
2. **Retrieval and graph:** OpenAlex client with caching, abstract reconstruction, graph builder, unit tests.
3. **Generation:** prompt, JSON schema, streaming endpoint, validation pipeline, snapshot persistence.
4. **Frontend:** discovery screen, cluster map, candidate rail, saved explorations, prospectus export.
5. **Evaluation and observability:** evaluation set, dashboards, alerts, runbooks, load test.
6. **Beta release:** staging validation, production deployment, documented cost and architecture write-up for the portfolio.

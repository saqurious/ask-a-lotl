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
| D12, D13 | Hosting | Microsoft Azure, EU region (Belgium Central) | Portfolio goal; stored data stays in the EU |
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
│ Azure SQL (free)   │        │ Key Vault          │        │ Blob Storage      │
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

**Frontend hosting (beta):** the API serves the built React app from the same App Service, so there is one address and no cross-origin requests. `scripts/package_api.py` builds it into the deployment package. Azure Static Web Apps (in the diagram's original design) is not used.

**Azure services in scope:** Entra External ID, App Service, Azure SQL Database (free offer; PostgreSQL Flexible Server optional), Azure OpenAI (embeddings), Key Vault, Blob Storage, Application Insights, Log Analytics, Azure Monitor, Cost Management, GitHub Actions with OIDC federation.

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

Azure SQL in Azure and SQLite locally, with the schema managed by migrations.

```
users
  id                uuid        PK
  external_subject  text        unique ("entra:" + object ID; "removed:" in front if removed)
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
  UNIQUE (version_id, gap_id)   -- gap IDs repeat from one version to the next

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

### Built so far (23 December)

`users`, `explorations`, `exploration_versions`, `candidates`, `daily_spend` and `app_settings` (values saved from the Admin page) exist (`app/db/`, `api/migrations/`). Migrations run when the API starts.

- **Locally** the database is a SQLite file, `.cache/lotl.db`, so nothing needs installing. **In Azure** it is Azure SQL (section 13), which the app signs in to with its managed identity (`DATABASE_AUTH=entra`). PostgreSQL 16 is still supported. The storage tests pass on SQLite and PostgreSQL; they have not been run on SQL Server.
- The snapshot holds the terms, the paper references (no abstracts), warnings, hub, notice, and each cluster with its gap.
- An empty exploration `title` means the map's hub is shown.
- **Not yet:** the candidate detail columns, `papers`, `retrieval_cache` (still files) and `generation_cache`.

---

## 6. API Surface

| Method | Path | Purpose |
|---|---|---|
| POST | `/v1/explorations` | Create a draft from seed terms (streams the generation, SSE) or from a preview map |
| GET | `/v1/explorations` | List the user's explorations |
| GET | `/v1/explorations/{id}` | Load a saved snapshot |
| PATCH | `/v1/explorations/{id}` | Rename |
| DELETE | `/v1/explorations/{id}` | Delete an exploration, its versions and candidates |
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

Locally there is no sign-in (`AUTH_MODE=none`), so every request is one local developer and the API must not be reachable by others. In Azure, App Service sign-in applies (section 7). There is no rate limit yet. While the API runs, `http://127.0.0.1:8000/docs` lists the request and response shapes.

| Method | Path | Notes |
|---|---|---|
| POST | `/v1/explorations` | `{"interests": "..."}` (up to 500 characters). Streams the map and stores it as a draft |
| POST | `/v1/explorations/{id}/regenerate` | Streams a new version. `interests` may be left out |
| GET | `/v1/explorations` | Saved explorations only, each with its map and candidates |
| GET, PATCH, DELETE | `/v1/explorations/{id}` | Load, rename, delete |
| POST | `/v1/explorations/{id}/save` | Mark a draft as saved |
| POST | `/v1/explorations/{id}/candidates` | `{"version_id", "gap_id"}`. The text is copied from the stored map; no details are generated yet |
| PATCH, DELETE | `/v1/candidates/{id}` | `saved` or `lead` (one lead per exploration), remove |
| GET, PATCH | `/v1/admin/settings` | Owner only. The settings in force and their defaults; a change may hold `values`, `keys` and `reset`. Keys are never returned |
| GET, PATCH | `/v1/admin/alerts` | Owner only. Whether the alert rule is paused; `{"paused": true}` pauses it |
| GET | `/healthz` | |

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
| `done` | Model, prompt version, gap count, timings, tokens, number of LLM calls, and the stored `exploration_id` and `version_id` |
| `error` | Problem details; ends the stream |

- Bad input (422), the daily spending limit (429) and missing configuration or database (503) are ordinary HTTP errors. A failure after the stream has started arrives as an `error` event, because the status is already 200.
- Messages from OpenAlex and the model provider go to the API log, not to the client.
- A comment line is sent after 15 quiet seconds to keep the connection open.
- If the client disconnects, the unfinished model calls are cancelled.

---

## 7. Authentication and Authorization

**Built for the beta (D53, D55).** App Service's built-in authentication signs people in with Microsoft and, when a Google client ID is given (`deploy.ps1 -GoogleClientId`), with Google. Any Microsoft or Google account can sign in, so the owner only has to share the link. With Microsoft alone, nothing unsigned reaches the app. With both, App Service lets unsigned requests through so that the web app can offer the choice, and the API answers 401 to every one except `/healthz` and the web page's own files, including `/docs` and `/openapi.json`. The API decides who may use the app: the first three accounts to sign in get a place (`MAX_USERS`), and everyone else is refused before anything is retrieved or paid for. The first account is the owner, who can change the settings on the Admin page (D54, `docs/runbooks/admin.md`) and can remove the others and let them back in; a removed person's explorations are kept. The API reads the person's object ID and sign-in name from the headers App Service adds, stores both, keeps each person's explorations separate, and refuses everything if sign-in is off. The web app holds no tokens; the session is a cookie that App Service manages. The app proves itself to Entra with a client secret kept in Key Vault, which lasts a year; the Google client secret is kept there too. See `docs/runbooks/sign-in.md`.

**Original design, for later (more users, or email sign-in):**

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

### Built so far (23 December)

The discovery screen runs locally: interest input and seed chips, the streamed cluster map with gap cards and source papers, and a shortlist with lead and remove. Run the API, then in `web/` run `npm run dev` and open `http://localhost:5173`. Vite forwards `/v1` and `/healthz` to the API, so no CORS is needed yet.

- `Save exploration` and the `Saved topics` screen (open, filter, delete) work, through the API. The browser keeps only the typed interests, the title and which exploration is open. A saved exploration follows later changes; searching other interests starts a new one.
- A gap can be shortlisted once the whole map has arrived and been stored.
- Saves made before the database, in browser storage, are not shown. They are not deleted.
- Below 640 px of map width the themes are listed without branches.
- `Generate new sparks` runs the same interests again; it does not yet exclude earlier gaps.
- **Not yet:** preview maps, `How It Works`, compare view, candidate details, prospectus export, similar-work notice, browser telemetry.

---

## 9. Security and Privacy

- **Secrets:** LLM and OpenAlex keys and the sign-in secret in Key Vault, read through the App Service managed identity. No secrets in configuration files or the repository.
- **Network:** the free App Service plan cannot join a private network, so the Azure SQL server has a public address. Its firewall admits only the app's outgoing addresses, and sign-in is Microsoft Entra only. Those addresses are shared with other customers of the plan, so sign-in is the real protection. Key Vault restricted to the app's network where supported.
- **Transport:** HTTPS only, with TLS 1.2 minimum.
- **Personal data:** email address and exploration content only. No profile data beyond that.
- **Data residency:** stored user data stays in the chosen EU region. Where model processing happens depends on the endpoint: a local server keeps it on that machine; for a hosted one, confirm the processing region.
- **Third parties:** interest terms go to OpenAlex; interest terms and paper abstracts go to the configured LLM endpoint. The privacy notice must name the deployed provider and processing region.
- **Embeddings:** use an Azure OpenAI deployment type that processes in the EU (not a global one), and confirm it is available in the chosen region.
- **Telemetry:** analytics events and traces contain no interest text or email address.
- **GDPR:** export (`GET /v1/me/export`) and erasure (`DELETE /v1/me`) endpoints, and a retention rule for inactive accounts (to be confirmed).
- **Prompt injection:** retrieved text is treated as data. Gap IDs and work IDs are validated server-side, so a manipulated response cannot cite papers outside the pool.
- **Rate limiting:** per-user limits on generation and candidate endpoints.
- **Hard spending cap:** before each LLM call, check `daily_spend`, computed from token counts and configured prices. At the cap ($0.50 a day in Azure for 3 users), stop new LLM calls and serve cached or saved maps with a notice. A local endpoint has no per-call price, so per-user rate limits apply there.

### Built so far (23 December)

The daily cap works (`app/limits/`). It is $0.50 in Azure and $10 by default elsewhere (`DAILY_SPEND_CAP_USD`), priced for `gpt-6-luna` at $0.10 per million input tokens and $0.50 per million output tokens (`LLM_INPUT_USD_PER_MTOK`, `LLM_OUTPUT_USD_PER_MTOK`). Confirm these on the provider's pricing page and change them with the model.

- At the cap, a new exploration is refused with 429 before the literature search. A map that reaches it part-way keeps what it has and skips the remaining gaps. Saved explorations still open.
- Calls already running are not stopped, so a day can end slightly over. Calls cancelled by a disconnect are not counted.
- The day is a UTC day.
- **Not yet:** per-user rate limits, the generation cache.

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

### Built so far (23 December)

The API sends traces, metrics and logs to Application Insights when `APPLICATIONINSIGHTS_CONNECTION_STRING` is set; without it, nothing is sent (`app/telemetry/tracing.py`).

- **Spans:** `exploration`, `retrieve`, `openalex.search`, `build_graph`, `generate`, `llm.clusters` and `llm.gap`, under the request span. LLM spans record the model and token counts.
- **Metrics:** `map.time_to_first_content`, `map.time_to_complete`, `map.failed`, `llm.input_tokens`, `llm.output_tokens`, `retrieval.cache_hit`.
- **Privacy:** an exploration is identified by a hash of its terms. Outgoing HTTP calls are not traced automatically, because their URLs contain the search terms. Health probes are not traced.
- **Alert** (`infra/modules/alerts.bicep`), sent by email: one rule, `lotl-health`, run every 15 minutes, to keep the cost down. It names the problem: slow maps (p95 above 12 s, at least 3 runs), failed explorations (other than "no papers found"), model errors (over 5%) or search errors (over 10%), each over 20 minutes, or more than 1,000,000 tokens in a day.
- **Dashboard** (`infra/workbooks/operations.json`): one workbook for latency and failures, pipeline steps, OpenAlex and cache, and model use.
- **Runbooks:** `docs/runbooks/llm-throttling.md` and `openalex-outage.md`.
- **Not yet:** time to first token, `llm.cost_usd` and a cost alert, the gap metrics and product events.

---

## 11. Cost Model

Estimates from published list prices, which vary by source and region. Confirm them in the Azure pricing calculator.

**Assumptions:** 500 monthly active users, 4 generations each (2,000 total). LLM charges depend on the deployed endpoint (O17) and are not included in the total. A local endpoint has no API charge.

| Component | Estimate (USD/month) | Notes |
|---|---|---|
| LLM | Depends on provider | About 21k input and 1.2k output tokens per map, plus 4k and 500 per candidate |
| App Service (Free F1, Linux) | $0 | 3 users. 60 CPU minutes a day, no slots. P0v3, the design for more users, is ~$57–62 |
| Static Web Apps (Free) | $0 | Frontend |
| Azure SQL Database, free offer | $0 | 100,000 vCore-seconds and 32 GB a month; pauses at the limit. PostgreSQL, if used instead, is ~$15–50 |
| Entra External ID | $0 | Free up to 50,000 MAU |
| Azure OpenAI embeddings | <$5 | Low volume |
| Key Vault, Blob, App Insights | ~$0 | Within the free 5 GB of logs |
| OpenAlex | $0 within free usage | $1 a day free |
| **Total excluding LLM** | **about $1 for 3 users** | One log alert, ~$0.50–0.70 (docs/06) |

**Idle baseline:** about $80–100 a month with B1ms, and about $25 more with B2ats_v2.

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

**Built (24 December 2026):** `eval/run.py` measures these on the sets in `eval/topics.yaml`, with an AI judge as a second rater next to the owner's review ticks (`eval/README.md`). Not yet: 20 sets, expected clusters and gaps.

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

### First deployment (23 December)

`infra/main.bicep` and `scripts/deploy.ps1` create one `staging` environment in Belgium Central and deploy the API and web app to it:

- **Resources:** Linux App Service plan (F1) and web app (Python 3.12), Key Vault, Application Insights with a Log Analytics workspace (30-day retention, 1 GB a day at most), a monthly budget with email warnings, alert rules and the operations workbook.
- **Secrets:** the script asks for the two API keys and stores them in Key Vault. The app reads them with its managed identity.
- **Access:** Microsoft sign-in with three places, taken in order of first sign-in (`deploy.ps1 -SignIn`); without it, only the developer's IP address. Publishing passwords are off.
- **Deploy:** `scripts/package_api.py` zips the app with a `requirements.txt` from the lock file; App Service installs it during deployment.
- **Model:** OpenAI API (`gpt-6-luna`, reasoning effort `none`).
- **Not yet:** deployment slots, a `prod` environment, a private network for Key Vault and GitHub Actions.

### Database (23 December)

`infra/modules/sql.bicep` adds Azure SQL on the free offer to the same environment (D50).

- **Server and database:** General Purpose serverless, up to 2 vCores, 32 GB. It pauses when idle. When the month's free allowance is used up it stays paused until the next month; it never charges.
- **Region:** Belgium Central refused the free database (23 December), so the server is in a nearby EU region; `deploy.ps1` picks one that offers it, and keeps it on later runs. The app stays in Belgium Central.
- **Network:** public address with firewall rules for the web app's outgoing addresses.
- **Sign-in:** Microsoft Entra only, so there is no database password. The server's administrator is an Entra group that the deploy script sets (D56), holding the web app's managed identity and the owner. The web app requests a token for each new connection. The developer's laptop cannot connect.
- **Driver:** ODBC Driver 18, which the App Service Python image includes, through `aioodbc` (`app/db/azure_sql.py`).
- **Pausing:** the API keeps no connections open, because one would stop the database pausing. It does not open the database when it starts. A connection to a waking database is retried for about 100 seconds.
- **Differences from the other databases:** text columns are Unicode types; candidates are removed only through their map version, since SQL Server allows one cascade route to a table; the daily-spend total uses an update followed by an insert, not an upsert.
- **Schema:** the API runs the migrations when it first opens the database.
- **PostgreSQL:** `deploy.ps1 -Database postgresql -Sku B1` uses `network.bicep` and `database.bicep` instead: PostgreSQL 16 Burstable on a private network, with its own two alerts.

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
| R13 | Azure SQL has not run yet: SQL Server could not be run where the code was written. Belgium Central refused the free database | The server goes in another EU region; PostgreSQL remains an option | At the first database deployment |

---

## 15. Milestones

1. **Foundation:** latency test first; then repository, Bicep for identity, database, App Service, Static Web Apps, Key Vault, monitoring. Sign-in working end to end.
2. **Retrieval and graph:** OpenAlex client with caching, abstract reconstruction, graph builder, unit tests.
3. **Generation:** prompt, JSON schema, streaming endpoint, validation pipeline, snapshot persistence.
4. **Frontend:** discovery screen, cluster map, candidate rail, saved explorations, prospectus export.
5. **Evaluation and observability:** evaluation set, dashboards, alerts, runbooks, load test.
6. **Beta release:** staging validation, production deployment, documented cost and architecture write-up for the portfolio.

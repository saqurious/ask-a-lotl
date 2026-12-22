# Ask-a-Lotl Beta v1.0: Development Plan and Repository Structure

Prepared by Claude · 22 December 2026 · Based on the revised BRD/FRD, technical design and decision log

## How to use this plan

Build in the order below. Each phase ends with a check you can demonstrate. Sizes are relative (S, M, L) and are not calendar estimates. The plan assumes one developer; dates can be added once weekly hours are known.

| Phase | Focus | Size | Depends on |
| --- | --- | --- | --- |
| 0 | Decisions and technical spikes | S | None |
| 1 | Foundation and walking skeleton | M | 0 |
| 2 | Retrieval and concept graph | M | 1 |
| 3 | Generation pipeline | L | 2 |
| 4 | Discovery workspace (frontend) | L | 1; needs 3 to finish |
| 5 | Candidates, comparison and prospectus | M | 3, 4 |
| 6 | Evaluation, operations and hardening | M | 5 |
| 7 | Beta release | S | 6 |

## Phase 0: Decisions and spikes

These can change the design, so do them before writing production code. Spike code is throwaway.

- Review the **Proposed** entries in the decision log.
- Time the two-stage generation with realistic inputs (O12). The current estimate of 9–13 seconds is above the 6–10 second target.
- Run 10 varied interest sets through per-term and per-pair OpenAlex searches. Check relevance, missing abstracts (O5) and cost per generation.
- Test whether the topic-pair count separates crowded gaps from open ones (R11).
- Choose the region and confirm App Service P0v3 and the EU embedding deployment are available there (O1, O16).
- Check which parts of Entra External ID setup can be automated. Sign-in flows and social providers may need the portal or Microsoft Graph rather than Bicep.

**Done when:** the latency target is confirmed or revised, the region is chosen, and the decision log is updated.

## Phase 1: Foundation and walking skeleton

- Create the repository, branch protection and the CI workflow (lint, tests, Bicep validation).
- Deploy core infrastructure: App Service with a staging slot, Static Web Apps, PostgreSQL, Key Vault, Application Insights, and a budget alert.
- Give the staging slot its own database on the same server, with slot-specific settings, so tests never touch production data.
- Connect GitHub Actions to Azure with OIDC.
- Get email, Google and Microsoft sign-in working end to end.
- Define the API contract (OpenAPI), including the stream event format.
- Turn on request tracing.

**Done when:** a signed-in user on staging can call a protected endpoint, and the request appears in Application Insights.

## Phase 2: Retrieval and concept graph

- Build the OpenAlex client with retries, abstract reconstruction and the retrieval cache.
- Merge per-term and per-pair results into a pool of 60 works.
- Build the topic graph, communities and candidate gap pairs, with the fallback below 15 works.
- Start the evaluation set of 20 seed topics, using saved OpenAlex responses as test fixtures.

**Done when:** the same fixtures always produce the same graph, and unit tests pass in CI.

## Phase 3: Generation pipeline

- Write versioned prompts and JSON schemas for clusters, gaps and candidate details.
- Stream clusters, then generate gaps in parallel.
- Validate citations, run the topic-pair and similarity checks, and set the plain notice.
- Store explorations, versions and the generation cache.
- Add per-user rate limits and the daily spending cap **before** anyone else can reach the endpoints.
- Record tokens, cost and time to first content.

**Done when:** staging returns a saved, cited map, no invalid citation gets through, and reaching a test cap stops new model calls.

## Phase 4: Discovery workspace

This can start after Phase 1 against a mocked stream.

- Build the sidebar, header, stepper and interest input with seed chips.
- Build the cluster map with keyboard-accessible nodes, streaming states and the loading animation.
- Add gap cards with source paper links and the similar-work notice.
- Add draft restore, `Save Exploration`, `New Exploration` and `Generate New Sparks`.
- Apply the brand colours with dark text on coral, and the drawer layout for narrow screens.

**Done when:** a user can go from an interest to a map on staging using only the keyboard.

## Phase 5: Candidates, comparison and prospectus

- Add the candidate rail with lead, remove and generated details.
- Build `Saved Topics`, `Compare View` and `How It Works`.
- Build the editable prospectus, `Copy Markdown`, and `.docx` and `.pdf` download.
- Generate the preview maps for the four seed chips.
- Add account export and deletion.
- Emit the product KPI events.

**Done when:** every FRD screen works, and regenerating a map leaves saved candidates intact.

## Phase 6: Evaluation, operations and hardening

- Run the evaluation set and tune thresholds and prompts.
- Build the dashboards and alerts, and write the two runbooks.
- Load test with 20 concurrent users.
- Check accessibility, prompt injection handling and that no user can read another’s data.
- Practise a slot swap, a rollback and a database restore.

**Done when:** service targets are met on staging and each alert has been triggered once on purpose.

## Phase 7: Beta release

- Publish the privacy notice before any external tester signs in (O7).
- Settle retention for inactive accounts and drafts before public launch (O6, O15).
- Confirm the spending cap value (O14) and check real costs after the first week.
- Deploy to production with manual approval.
- Write the portfolio summary: architecture, cost, and measured latency.

**Done when:** testers can sign in and the dashboards show their sessions.

## Repository structure

One repository holds everything, so an API change and its frontend change ship in the same pull request.

```text
ask-a-lotl/
├── .github/
│   ├── workflows/
│   │   ├── ci.yml                  # lint, tests, Bicep validation
│   │   ├── deploy-staging.yml      # on merge to main
│   │   ├── deploy-prod.yml         # manual approval, slot swap
│   │   └── eval.yml                # run on demand
│   ├── dependabot.yml
│   └── pull_request_template.md
├── api/                            # FastAPI service
│   ├── app/
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── auth/                   # token validation
│   │   ├── routes/                 # explorations, candidates, prospectus, me, health
│   │   ├── pipeline/
│   │   │   ├── orchestrator.py
│   │   │   ├── normalize.py
│   │   │   ├── retrieve.py
│   │   │   ├── graph.py
│   │   │   ├── generate.py         # clusters, then gaps
│   │   │   ├── validate.py
│   │   │   └── persist.py
│   │   ├── candidates/             # detail generation
│   │   ├── prospectus/             # draft and file export
│   │   ├── clients/                # openalex, claude, embeddings
│   │   ├── prompts/                # clusters_v1.md, gap_v1.md, candidate_v1.md
│   │   ├── schemas/                # request, response and model output
│   │   ├── db/                     # models and queries
│   │   ├── limits/                 # rate limit and spending cap
│   │   └── telemetry/
│   ├── migrations/
│   ├── tests/
│   │   ├── unit/
│   │   ├── contract/               # recorded model responses
│   │   ├── integration/
│   │   └── fixtures/
│   └── pyproject.toml
├── web/                            # React and Vite
│   ├── public/
│   │   └── preview-maps/           # one JSON file per seed chip
│   ├── src/
│   │   ├── app/                    # routing and layout
│   │   ├── features/
│   │   │   ├── interest-input/
│   │   │   ├── cluster-map/
│   │   │   ├── candidates/
│   │   │   ├── saved-topics/
│   │   │   ├── compare/
│   │   │   ├── prospectus/
│   │   │   └── how-it-works/
│   │   ├── api/                    # client and stream handling
│   │   ├── auth/
│   │   ├── components/             # shared UI
│   │   ├── theme/                  # brand colour tokens
│   │   └── telemetry/
│   ├── tests/
│   └── package.json
├── infra/
│   ├── main.bicep
│   ├── modules/                    # app-service, static-web-app, database,
│   │                               # keyvault, storage, openai, monitoring, budget
│   ├── params/
│   │   ├── staging.bicepparam
│   │   └── prod.bicepparam
│   └── identity/                   # Entra setup scripts and notes
├── eval/
│   ├── topics.yaml
│   ├── run.py
│   ├── scorers/
│   ├── latency/
│   └── reports/
├── load/                           # k6 scripts
├── docs/
│   ├── Ask-a-Lotl_Curiosity_Explorer_-_BRD_and_FRD.md
│   ├── ask-a-lotl-technical-design.md
│   ├── ask-a-lotl-decisions.md
│   ├── development-plan.md
│   ├── api/openapi.yaml
│   ├── privacy-notice.md
│   └── runbooks/
│       ├── llm-throttling.md
│       └── openalex-outage.md
├── .env.example                    # names only, never real keys
├── .gitignore
├── docker-compose.yml              # local PostgreSQL
├── Makefile                        # setup, test, run
└── README.md
```

## Working rules

- Work on short branches and merge to `main` through a pull request with CI passing.
- Keep secrets in Key Vault. Never commit a `.env` file.
- Treat a prompt change like a code change: new version file and an evaluation run.
- Keep database migrations backward-compatible, so a slot swap can be rolled back.
- Update the decision log in the same pull request that changes a decision.
- A task is finished when it is tested, traced or logged where relevant, and deployed to staging.

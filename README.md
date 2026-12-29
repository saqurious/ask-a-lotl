<p align="center">
  <img src="web/public/logo.png" alt="" width="140">
</p>

<h1 align="center">Ask-a-Lotl Curiosity Explorer</h1>

<p align="center">Ask a little. Spark a lot.</p>

Ask-a-Lotl helps young researchers find a topic. Type a few interests, and it searches published papers, groups them into themes and suggests open questions between them. Every suggestion links to the papers behind it.

It is a beta (v1.0) built as a portfolio project: an AI application on Microsoft Azure, run and monitored at very low cost.

![The start screen](docs/images/start.png)

## What it does

1. **Share an interest.** Up to four, separated by commas.
2. **Explore the cluster map.** Themes appear as they are ready, each with a possible research gap.
3. **Save candidate topics.** Keep explorations, shortlist topics and mark a lead.

The gaps are suggestions written by a language model from a small set of papers. Read the sources before relying on one.

## How a map is made

```mermaid
flowchart LR
  A[Interests] --> B[Normalise terms]
  B --> C[Retrieve papers<br>OpenAlex]
  C --> D[Build a graph and<br>find communities<br>igraph, Leiden]
  D --> E[Name the themes<br>language model]
  E --> F[Find a gap per theme<br>language model]
  F --> G[Cluster map<br>streamed to the browser]
```

## Running on Azure

![Architecture: sign-in, the App Service pipeline, Azure services and external APIs](docs/images/ask-a-lotl-architecture.png)

Editable source: [ask-a-lotl-architecture.drawio](docs/images/ask-a-lotl-architecture.drawio).

Everything is defined in Bicep (`infra/`) and deployed by one PowerShell script.

### Keeping the cost low

Estimated at about $1 a month for three users, at list prices ([cost plan](docs/06-ask-a-lotl-cost-plan.md)).

| Choice | Trade-off |
|---|---|
| App Service Free plan | Limited compute, and a slow first request |
| Azure SQL free offer, which pauses when idle | The first request after a quiet spell takes a minute or two |
| One alert rule, run every 15 minutes, in place of five | One email covers several kinds of problem |
| A daily cap on model spending, $0.50 on Azure | New maps stop for the day when it is reached |

### Security

- No database password: Azure SQL accepts Microsoft Entra sign-in only, through a managed identity.
- Keys are kept in Key Vault. The Admin page can replace them but never shows them.
- Any Google or Microsoft account can sign in, but only the first three get a place. The first is the owner.
- What people type is left out of logs and telemetry.

### Operations

- Traces and metrics in Application Insights, with a workbook for the main figures.
- Email alerts for slow or failed maps, model and search errors, high token use and an unavailable database, plus a budget warning.
- An owner-only Admin page for the model, spending limit, search settings and an alert pause switch.
- Runbooks for the problems met so far: [docs/runbooks](docs/runbooks).

## Run it on your machine

You need Windows PowerShell, [uv](https://docs.astral.sh/uv/) and Node.js 22 or later.

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install-deps.ps1
# On a new copy only: this replaces an existing .env. Then fill in the model and OpenAlex settings.
Copy-Item .env.example .env
```

Start the API from the project folder:

```powershell
uv run --project api uvicorn app.main:app --app-dir api
```

Start the web app in a second window:

```powershell
cd web
npm run dev
```

Open the address that `npm run dev` prints. Data is stored in a SQLite file in `.cache/`. There is no sign-in locally, so keep the API on your own machine.

## Tests

```powershell
uv run --project api pytest api/tests
cd web; npm test; npm run typecheck
```

The model and the literature search are replaced by stand-ins, so tests cost nothing. The storage tests run on SQLite, not SQL Server.

## Measure the output

```powershell
uv run --project api --group eval python eval/run.py --limit 2
```

This makes maps for the interest sets in `eval/topics.yaml`, checks them and has a model rate each gap. It writes a scorecard to `eval/reports/`, and can compare it with an earlier one. See [eval/README.md](eval/README.md).

## Deploy to Azure

You need the Azure CLI, signed in with `az login`, and a Microsoft Entra group for the database administrators with yourself in it.

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\deploy.ps1 -AlertEmail you@example.com -SignIn -SqlAdminGroup <your-group>
```

- Add `-GoogleClientId <id>` the first time to offer Google sign-in as well ([sign-in runbook](docs/runbooks/sign-in.md)).
- Use `-CodeOnly` for later releases that change no infrastructure.
- The script asks for the keys it needs and stores them in Key Vault.
- Fill in your own name and contact address in `web/public/privacy.html`.

## Delivery from GitHub

- **Checks:** every push to `main` and every pull request runs the API lint and tests, the web type check, tests and build, and a Bicep build.
- **Deploy:** run `deploy-staging` from the Actions tab. It repeats the checks, deploys the code, then confirms that the app answers and still refuses unsigned requests.
- **Access:** GitHub signs in to Azure with OpenID Connect, so no Azure password is stored. Its identity is limited to the one web app.

Setup is in the [runbook](docs/runbooks/github-deploy.md). Infrastructure changes still use `scripts/deploy.ps1`.

## Not built yet

- Expected themes and gaps for each test topic, so the evaluation can say what was missed.
- Export of a prospectus draft, which is in the [requirements](docs/02-ask-a-lotl-functional-requirements.md).

## Documents

| Document | What it covers |
|---|---|
| [Functional requirements](docs/02-ask-a-lotl-functional-requirements.md) | What the app should do |
| [Technical design](docs/03-ask-a-lotl-technical-design.md) | Architecture, data and interfaces |
| [Design decisions](docs/04-ask-a-lotl-design-decisions.md) | What was chosen and why |
| [Cost plan](docs/06-ask-a-lotl-cost-plan.md) | How the monthly cost was brought down |
| [Runbooks](docs/runbooks) | What to do when something breaks |

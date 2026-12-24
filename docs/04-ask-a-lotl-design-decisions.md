# Ask-a-Lotl Curiosity Explorer: Decision Log

**Date:** 22 December 2026
**Source:** Design interview based on the Ask-a-Lotl Curiosity Explorer BRD and FRD (Beta v1.0)
**Related document:** 03-ask-a-lotl-technical-design.md
**Revised:** 23 December 2026

**Status key**
- **Decided:** agreed explicitly during the interview
- **Decided (implied):** following from an agreed direction, with the detail confirmed later in the design document; flagged for your review
- **Open:** still to be settled
- **Proposed:** added by the review; confirm before build

---

## 1. Decisions

| ID | Topic | Decision | Rationale | Status |
|---|---|---|---|---|
| D1 | Grounding of clusters and gaps | Literature-grounded generation. Papers are retrieved first, then the LLM builds clusters and gaps from them. Each gap links to its source papers | Prevents suggesting gaps that have already been published, which would undermine the product's core promise for students | Decided |
| D2 | Gap verification | Topic-pair count across OpenAlex plus embedding similarity against the retrieved pool. Matches get a plain notice (no score) rather than being removed | Checks beyond the 60 retrieved works without an extra LLM call | Proposed (revised) |
| D3 | Retrieval source | OpenAlex | Covers all disciplines, has abstracts and topic tags, and needs only a free API key | Decided |
| D4 | Concept graph | GraphRAG-style graph with OpenAlex topics as nodes, not LLM-extracted entities | Fast and free to build; topic tags come with the metadata already fetched. Coarser than LLM extraction, which is accepted for the beta | Decided |
| D5 | Persistence | Accounts with server-side storage in PostgreSQL | Users come back across sessions and need work on more than one device | Decided |
| D6 | Sign-in methods | Email, Google, and Microsoft for the beta. Institutional SSO deferred | Covers most users now; SSO can be added later through federation in the same tenant | Decided |
| D7 | Identity provider | Microsoft Entra External ID | Free up to 50,000 monthly active users; fits the Azure hosting choice; Azure AD B2C is not an option for new customers | Decided (implied) |
| D8 | Saved explorations | Snapshot plus generation timestamp. The map regenerates only when the user clicks `Generate New Sparks`. Candidates reference stable gap IDs | Fast reopening, reliable candidates, and the user controls when the map changes | Decided |
| D9 | Unsaved work | Maps are kept as server drafts; `Save Exploration` marks them saved. Typed input and unsent edits are cached in browser storage | Removes the clash between automatic saving and the save button | Proposed (revised) |
| D10 | LLM provider | OpenAI-compatible API with a configurable base URL; a local endpoint for development; streaming | Developer's choice; provider can change without code changes | Decided (deployed endpoint open) |
| D11 | Cluster map timing | Clusters stream first; full map target 6–10 seconds | Accepted over the BRD's 3–5 seconds. At risk: see D20 and O12 | Decided (unverified) |
| D12 | Hosting platform | Microsoft Azure, not Vercel | Showcasing Azure is a portfolio goal, and Entra sign-in fits the Azure stack. Vercel would be simpler to deploy, but the difference in cost is small | Decided |
| D13 | Azure region | Belgium Central, an EU region | Keeps stored user data in the EU. Model processing location depends on the LLM endpoint. Testers in India will see a small added delay | Decided |
| D14 | API hosting | Azure App Service for the beta | Simplest to set up for the portfolio build | Decided |
| D15 | Container Apps | Evaluate for v2 | Scale-to-zero would cut idle cost. Not needed for the beta | Decided |
| D16 | Vector search | No Azure AI Search in the beta. The similarity check runs in memory over the retrieved pool | About $70 a month for an index with no user-facing benefit at this pool size. Revisit in v2 if a shared paper cache is added | Decided |
| D17 | Portfolio focus | AI and operations/monitoring are the showcase areas | Matches the product's real AI pipeline and makes latency and cost measurable | Decided |
| D18 | Beta scope | The beta is mainly a portfolio project to showcase Azure knowledge | Shapes the hosting, service, and documentation choices | Decided |
| D19 | Retrieval queries | Search each term and each pair of terms (at most 4 terms), then merge to 60 works | A single combined query may miss the intersection | Proposed |
| D20 | Generation stages | One call for clusters, then parallel gap calls per cluster, with short output | The single 2,500-token call would take about 25–40 seconds | Proposed |
| D21 | Candidate details | Generate problem statement, scope, key question, focus summary and questions when a gap is added | Compare and Prospectus need these fields | Proposed |
| D22 | Versions | Versioned snapshots; candidates keep a copy of gap text and sources | Regeneration must not orphan candidates | Proposed |
| D23 | App Service tier | Premium v3 P0v3, to keep staging slots | Basic has no slots; P0v3 is priced at or below Standard S1 | Proposed |
| D24 | Coral contrast | Dark text on coral | White on coral is about 2.6:1, below WCAG AA | Proposed |
| D25 | Source papers | Links on each gap card and in the prospectus | Makes grounding visible; no citation management | Proposed |
| D26 | New Sparks | Pass earlier gaps as items to avoid | The same cached pool would otherwise repeat results | Proposed |
| D27 | Product KPIs | Track the four BRD KPIs as Application Insights events | They were not instrumented | Proposed |
| D28 | Cost protection | Hard daily LLM cap (start at $10) and a generation cache | Alerts alone do not stop spending | Proposed |
| D29 | Missing pieces | Static Web Apps for the frontend; `.docx`/`.pdf` export; cross-exploration candidates endpoint; pre-generated preview maps | Required by the FRD or for deployment | Proposed |
| D30 | Embeddings | Azure OpenAI with an EU deployment type when deployed; a local endpoint may be used in development. Replaces the earlier direct Claude API decision | Keeps deployed embedding calls in the EU | Proposed |
| D31 | Python package management | uv, with a committed lock file | Developer's choice; repeatable installs | Decided |
| D32 | Cluster map library | React Flow | HTML nodes make the FRD's keyboard access easier than a canvas library | Decided |
| D33 | Topic link weights | Each work with both topics counts 1 | Topic scores for 2nd and 3rd topics are often near zero | Decided |
| D34 | Gap candidate selection | Pairs crossing two search terms are listed first; a pair needs at least 1 expected shared paper | Matches the goal of finding intersections and drops chance absences | Proposed |
| D35 | Search scope | Title and abstract search; retracted works, Zenodo and figshare uploads and records without a page excluded; optional minimum year, off by default | Keeps results on topic, drops unreviewed sources and dead ends, and keeps older work | Decided |
| D36 | Gap citations | At least 2 papers from those supplied; the model may return no gap | Avoids invented sources and forced connections | Proposed |
| D37 | Streaming | Server-sent events on the `POST` response; errors after the stream starts are `error` events | Shows clusters before gaps without a job queue | Proposed |
| D38 | Access to the first deployment | Only the developer's IP address, until sign-in and the spending cap exist | Each exploration costs money, and there is nothing yet to limit who runs one | Proposed |
| D39 | Telemetry privacy | Traces, metrics and logs hold no search terms; outgoing HTTP calls are not traced automatically | Their URLs contain the terms | Proposed |
| D40 | Monitoring in the beta | One workbook instead of three. Token use per day is alerted instead of cost, until prices are configured. Any failed exploration sends an email | Enough for one developer and little traffic; revisit before testers join | Proposed |
| D41 | Where the first UI keeps data | Replaced by D42. Saved explorations are now in the database; the browser keeps only the typed interests, the title and which exploration is open | Saves made in browser storage are not carried over | Replaced |
| D42 | Database before Azure | SQLite file for local development, PostgreSQL in Azure, one schema and one set of migrations | Nothing to install or pay for yet; the tests run on both | Proposed |
| D43 | Spending cap settings | $10 a day (UTC), counted from token use at configured prices, `gpt-6-luna` list prices by default | Stops spending without waiting for an alert (D28) | Proposed |
| D44 | Candidate identity | A gap is unique within a map version, not within an exploration | Gap IDs `g1` to `g4` repeat in every version | Proposed |
| D45 | Database network | A virtual network with the server inside it (no public address), in place of a private endpoint | Same privacy without the private endpoint's charge | Proposed |
| D46 | Database sign-in | Microsoft Entra only. The app's managed identity is the server's administrator | No password to store or rotate. The app needs rights to change its tables; narrow them before testers join | Proposed |
| D47 | Database size | Burstable tier: B1ms where offered, otherwise B2ats_v2 | The cheapest sizes. Both have drawbacks (design R13) | Proposed |
| D48 | Hosting for 3 users | Free App Service plan (F1) in place of P0v3 (D47's database is not deployed) | Three users do not need a paid plan | Decided |
| D49 | Alerts | One combined log alert every 15 minutes in place of five | About $0.50 a month instead of $6.50; the email still names the problem | Decided |
| D50 | Database | Azure SQL Database free offer, Entra sign-in only, public address limited by firewall. PostgreSQL stays as an option. Replaces PostgreSQL in D5 and D45–D47 for the beta | Costs $0 for 3 users; the free App Service plan cannot join a private network | Decided |
| D51 | Low-cost defaults | `deploy.ps1` uses App Service F1 (B1 if already in use), a budget of 10 a month and a model spending cap of $0.50 a day | 3 users | Decided |
| D52 | Web hosting | The API serves the built web app from the same App Service. Replaces Static Web Apps in D29 | One free host and one address, with no cross-origin setup | Decided |
| D53 | Sign-in for the beta | App Service built-in authentication with any Microsoft account; the API gives places to the first three to sign in, and the first can remove the others. Client secret in Key Vault. Replaces Entra External ID (D6, D7) for the beta | The owner shares a link and collects no email addresses; still at most three users; $0. A stranger with the link could take a free place, which the owner can take back | Decided |
| D54 | Admin page | The owner changes model, spending, search and place settings in the app, including both API keys and the model address. Saved values are kept in the database and replace `.env` or the app settings, which stay the defaults. Keys are write-only; on Azure they go to Key Vault, where the app may write those two secrets only. A new model address needs its key. The owner can also pause the alert rule there; the app may change that one rule, and deployments keep it paused | Changes apply without a restart or deployment, the same way on a laptop and on Azure, which has no `.env`. The app gains write access to two secrets | Decided |
| D55 | Google sign-in | App Service built-in authentication with Google next to Microsoft. Accounts of both share the three places and are not merged. Unsigned requests reach the app, which refuses them | People without a Microsoft account can use the app at no extra cost. The app, not only App Service, now keeps strangers out, so the deploy script checks that before lifting the IP limit | Decided |
| D56 | SQL administrator | An Entra group (`sec-grp-ask-a-lotl-admins`) holding the web app's identity and the owner; the deploy script sets it and adds the web app. Changes D46 and D50 | A deployment no longer takes the owner's access away, and the owner can browse tables without cutting off the app | Decided |

---

## 2. Options Considered and Not Chosen

| Topic | Options not chosen | Reason |
|---|---|---|
| Grounding | LLM-only generation; hybrid with per-gap LLM verification | LLM-only risks suggesting published work. Per-gap LLM verification added several seconds and cost |
| Persistence | Browser storage only; anonymous start with optional account | Work would be lost across devices and browser resets; the user needs sessions and SSO |
| Saved explorations | Store inputs and regenerate on each open; full snapshot without regeneration control | Regeneration on open makes candidates unreliable; a snapshot with no regeneration control leaves the map stale |
| Scholarly index | Semantic Scholar (tight unauthenticated limits, thinner humanities coverage); arXiv (preprints only) | OpenAlex covers more disciplines for the target audience |
| LLM | Split model architecture | Can be considered later |
| Sign-in | Self-built auth; managed providers such as Clerk or WorkOS | Entra External ID keeps identity inside the Azure stack |
| Hosting | Vercel for the frontend, Azure for the rest (hybrid) | Cross-cloud requests add latency and complexity |
| Verification | Silent removal of duplicate gaps | The user should see why a gap was flagged |

---

## 3. Open Items

| ID | Item | Notes | Owner / next step |
|---|---|---|---|
| O1 | Exact Azure region | Closed: Belgium Central (D13) | None |
| O2 | Claude through Microsoft Foundry | Closed: no longer applies (D10) | None |
| O3 | Model choice for clusters and gaps | Single model in the beta, with a possible split later | Revisit after evaluation results |
| O4 | Minimum retrieval pool size | Design uses 15 works as the threshold for building the graph | Tune during evaluation |
| O5 | Works without abstracts from OpenAlex | Drop them from the pool, or keep title-only | Decide with the evaluation set |
| O6 | Data retention for inactive accounts | Needs a policy and legal input | Before public launch |
| O7 | Privacy notice | Must state that terms go to OpenAlex, terms and abstracts go to the LLM provider, and where it processes them | Before any external testers use the app |
| O8 | Azure cost figures | Estimates are from pricing pages and general knowledge; the Azure calculator wasn't readable | Confirm in the Azure pricing calculator |
| O9 | BRD latency target | Closed: BRD updated to 6–10 seconds, pending O12 | None |
| O10 | Institutional SSO | Deferred past the beta | Plan after the beta |
| O11 | Graph granularity | OpenAlex topics are coarser than LLM-extracted concepts | Revisit in v2 |
| O12 | Latency test | First model check gives about 9 seconds with parallel gap calls (estimate); full pipeline not yet timed | Before build |
| O13 | Similar-work thresholds | Broad topics may weaken the topic-pair count | Tune during evaluation |
| O14 | Daily spending cap value | $0.50 in Azure (D51), about 180 maps a day at `gpt-6-luna` prices; $10 by default elsewhere | Revisit if users are added |
| O15 | Retention of unsaved drafts | Needs a rule alongside O6 | Before public launch |
| O17 | LLM endpoint for staging and production | Staging uses the OpenAI API, which may process outside the EU. Azure OpenAI in an EU region is the alternative | Decide before external testers |
| O16 | Regional availability | `deploy.ps1` checks P0v3 in Belgium Central. The embedding deployment is still to be confirmed | Embeddings: before the similarity check is built |
| O18 | Rank weighting of topic links | Parked; links count 1 each | Later version |

---

## 4. Cost Summary (Estimates, USD per month)

| Scenario | Estimate | Notes |
|---|---|---|
| Idle, no users | about $1 | 3 users: F1, free Azure SQL, one log alert (D48–D51). The earlier design with P0v3 and PostgreSQL was ~$80–100 |
| 500 monthly active users, 4 generations each | ~$80–105 plus LLM | LLM charges depend on the deployed endpoint |
| 5,000 monthly active users | Depends on the LLM provider | OpenAlex would need prepaid usage |

Assumptions: about 21k input and 1.2k output tokens per map, plus one candidate per map. Confirm prices with Azure and the chosen LLM provider.

---

## 5. Next Steps

1. Review the Proposed items (D2, D9, D19–D30).
2. Run the latency test (O12).
3. Run the first deployment (`scripts/deploy.ps1`) and check it end to end.
4. Set up the repository and infrastructure as code for identity, database, App Service, Static Web Apps, Key Vault, and monitoring.
5. Build the retrieval, graph, and generation pipeline with its evaluation set.

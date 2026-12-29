<p align="center">
  <img src="web/public/atlas.svg" width="56" height="56" alt="">
</p>

<h1 align="center">IncidentAtlas</h1>

<p align="center">
  <a href="https://github.com/Shubhanshu-ydv/Incident-Intelligence/actions/workflows/ci.yml"><img alt="Build and test" src="https://github.com/Shubhanshu-ydv/Incident-Intelligence/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/license-MIT-ff631b"></a>
</p>

<p align="center"><strong>A campus service desk that connects active incidents to verified fixes through conversational search.</strong></p>

<p align="center">
  <a href="#an-investigation-in-three-questions">Example investigation</a> ·
  <a href="#retrieval-results">Results</a> ·
  <a href="docs/assistant-evaluation.md">Assistant evaluation</a> ·
  <a href="docs/gallery.md">Screenshots</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#local-setup">Local setup</a> ·
  <a href="#testing">Testing</a>
</p>

![IncidentAtlas campus overview showing the active queue, priority counts and assistant](docs/screenshots/overview.png)

[Explore all 17 screenshots](docs/gallery.md) · [Read the evaluation methodology](docs/evaluation.md)

## Why build this?

A student has paid their fees, but the portal still shows a balance. Searching for “payment” brings up receipts, incomplete investigations and fixes for several unrelated problems. A service desk analyst needs to know which earlier cases share this symptom, which fixes were verified and what still needs checking.

IncidentAtlas keeps the ticket, the evidence and the follow-up conversation together. An analyst can open a cited case, check the diagnosis against its timeline and ask a narrower question without reconstructing the search.

> This is an independent portfolio project. The bundled tickets, procedures and outcomes are synthetic. User-submitted tickets remain private to their reporter and authorized staff. Public information about Chandigarh University's Gharuan campus supplies location context. The university did not provide these incident records or endorse this project. [Data sources and generation](data/campus_data/README.md)

## An investigation in three questions

Open **Assistant** and ask these questions in the same chat. These are abbreviated results from the CU-5.0 dataset. Wording can vary by provider.

| Question | What the assistant returns | How it gets the answer |
| --- | --- | --- |
| What is the most likely cause of LIVE-008? | The fee ledger may have used an outdated semester mapping. Three distinct verified matches support this. The current cause still needs confirmation. | Hybrid retrieval uses the ticket's observation and searches historical cases. |
| What evidence supports that? | A receipt exists under the previous semester. The matching records are `HIST-4980`, `HIST-3610` and `HIST-3698`. | The conversation retains the incident and the supporting cases. |
| How many fee reconciliation incidents had that same cause? | 13 verified, resolved fee reconciliation incidents recorded that cause. | A scoped SQL query counts all eligible records for the service and cause. |

The numbers answer different questions. **Three** is the evidence set selected for this diagnosis. **Thirteen** is the count across the service history. Open **View sources** to inspect the three matches.

![Assistant showing a possible cause, an evidence warning and three linked source tickets](docs/screenshots/answer.png)

## Retrieval results

<!-- metrics-start -->
Across **160 symptom queries without ticket IDs**, the benchmark ranks 2,130 verified tickets and counts distinct events. A hit requires a ticket from the expected campus service in the first five results.

| Ranking method | Hit@5 | Recall@5 | MRR@5 | nDCG@5 |
| --- | ---: | ---: | ---: | ---: |
| Keyword | 82.50% | 4.71% | 0.758 | 0.668 |
| Vector | 88.12% | 5.10% | 0.800 | 0.719 |
| Hybrid | 89.38% | 5.20% | 0.805 | 0.731 |
| Hybrid + MS MARCO | 91.25% | 5.56% | 0.866 | 0.792 |

The comparison uses MiniLM and a common set of raw inputs. Recall counts all events for that service, so only a small fraction can fit in five slots. These service-level scores do not establish that a diagnosis is correct.

**After application filtering**, a separate investigation replay returned only correct-service historical citations on 136/160 queries. It returned no historical evidence on 24. No response cited a ticket from a different service. The replay uses fixed plans to isolate retrieval from LLM behavior.

The development suite passed **40/40 grounding checks**, **12/12 additional challenges** and **510/510 scripted turns**. The queries and incident histories are synthetic. [Compare all three encoders, both rerankers and language-specific results](docs/evaluation.md).
<!-- metrics-end -->

## Assistant results

The latest connected replay passed **27 of 30 questions**, including all four follow-ups. The three misses involved a rejected status lookup, a date filter and a location question answered with a timestamp. These figures describe a small synthetic replay.

| Test | First run | After fixes |
| --- | ---: | ---: |
| 200 core questions, offline | 151/200 | 200/200 |
| 30 additional questions, offline | 22/30 | 30/30 |
| 30 additional questions, providers enabled | 22/30 | 27/30 |

The **original provider-enabled 200-turn run scored 142/200**. The assistant used local fallback on 104 turns, so that figure mixes online and offline planning. The two sets were reused during development. [Read the methodology, individual misses and provider breakdown](docs/assistant-evaluation.md).

## Key features

- **Incident management** — Report a problem, filter the queue by campus location or severity, assign work, record attempts and review resolutions.
- **Conversational investigation** — Ask for a single fact, a ranked list, a comparison or an investigation. Follow-ups can refer to a previous selection, filter or cause.
- **Evidence review** — Separate verified fixes from workarounds, pending vendor responses and unconfirmed closures. Group related reports by event when weighing support.
- **Procedures and analytics** — Browse diagnostic cases and procedures, inspect monthly trends and drill into individual records.
- **Workspace controls** — Supabase authentication, User / Analyst / Admin roles, row-level access policies, a searchable command palette, light and dark themes, and a keyboard-accessible 3D companion.

## Architecture

```mermaid
flowchart TD
    UI["React workspace"] -->|Sign in| Auth["Supabase Auth"]
    UI -->|Request and access token| API["FastAPI"]
    API -->|Verify identity| Auth
    API -->|Ticket operations| DB[("PostgreSQL and pgvector")]
    API -->|Question and session| P["Conversation planner"]
    P -->|Providers available| M["Structured model plan"]
    P -->|Disabled or unavailable| L["Local planner"]
    M --> V{"Validate scope and intent"}
    L --> V
    V -->|Missing context| C["Ask for clarification"]
    V -->|Facts and counts| S["Controlled SQL queries"]
    V -->|Similar cases| R["Lexical and vector retrieval"]
    V -->|Investigation| H["Ticket context and retrieval"]
    H --> S
    H --> R
    S --> DB
    R --> DB
    DB --> E["Check evidence, outcomes and event overlap"]
    E --> A["Direct answer or grounded summary"]
    C --> UI
    A -->|Answer and source IDs| UI
    W["Embedding worker"] -->|Index changed documents| DB
```

### Where RAG enters the workflow

1. **Index records.** Database changes enqueue documents. A CPU worker encodes them with MiniLM and stores 384-dimensional vectors alongside searchable text.
2. **Interpret the question.** The planner uses the conversation state and asks an enabled model for a structured decision. The backend validates the action, filters and scope. If the model's decision is invalid, the assistant can ask for clarification. The local planner handles disabled or unavailable providers.
3. **Choose the evidence.** Exact counts, status and rankings use controlled SQL. Similarity search combines PostgreSQL full-text ranking and vector similarity with reciprocal rank fusion. An optional cross-encoder reranks candidates. Hybrid investigations combine structured ticket facts with retrieved cases.
4. **Check support.** The backend checks eligibility, distinguishes verified outcomes from incomplete ones and accounts for multiple reports of the same event. Weak or conflicting evidence can lead to a clarification or a qualified answer.
5. **Respond and preserve context.** Direct facts come from query results. When generation is enabled, a model can summarize selected evidence. The conversation stores the selection and supporting references for follow-ups. A suggested cause remains a hypothesis until someone verifies it.

### Investigate a newly reported incident

1. Choose **Report incident** and select **B3 → Accounts → Accounts Office → Fee reconciliation**.
2. Enter “My tuition payment went through but the portal still shows the full balance.” Describe what the portal shows using fictional details.
3. Create the ticket, refresh the page and select **Investigate**. Ask “How can we resolve it?” Then ask “What was their average resolution time?”
4. The assistant first looks for authorized, verified cases for the same service. If none qualifies, portfolio mode can use labelled synthetic examples from the current history release and applicable procedures. The time estimate uses only the matched cases. The original report keeps its private visibility.

An incident ID is returned after the transaction commits. A connection failure can leave the outcome uncertain, so check the incident list before resubmitting. A status count distinguishes **Open**, **Investigating** and their combined **unresolved** total. “Show the oldest unresolved ticket” orders by the report timestamp.

### Technology stack

| Layer | Implementation |
| --- | --- |
| Interface | React 19, TypeScript, Vite, Three.js, Lucide |
| API and validation | Python 3.12, FastAPI, Pydantic, Psycopg 3 |
| Identity and storage | Supabase Auth, PostgreSQL, row-level security, pgvector |
| Local inference | ONNX Runtime, `all-MiniLM-L6-v2`, `ms-marco-MiniLM-L-6-v2` |
| Optional language models | Groq, Gemini, OpenRouter and local Ollama |
| Verification | Python unittest, database audits, retrieval checks and Playwright Core |

## Dataset

| CU-5.0 workspace | Count |
| --- | ---: |
| Historical tickets | 2,400 |
| Distinct historical events | 2,070 |
| Verified historical resolutions | 2,130 |
| Closed without a verified fix | 150 |
| Still active in historical data | 120 |
| Additional open reports | 30 |
| Procedures | 30 |

The initial dashboard has **2,430 tickets**, including **150 active** and **2,280 resolved**. The diagnostic library is separate from those totals. The repository contains the generators and their input tables. Data exports, model binaries and per-question logs are rebuilt locally. Only aggregate evaluation scores are tracked.

## Local setup

### Prerequisites

- Git, 64-bit Python 3.12 and Node.js 22.12+ with npm.
- A dedicated **empty Supabase project** with email/password authentication, PostgreSQL and permission to create the `vector` extension and database roles.
- Network access to download the Python and npm packages and two local ONNX models. A language model account is optional.

### 1. Install the application

Run the following from a terminal. Keep the working directory at the repository root unless a step specifies otherwise.

```sh
git clone https://github.com/Shubhanshu-ydv/Incident-Intelligence.git
cd Incident-Intelligence
python -m venv .venv
```

Activate the environment using `.\.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` in Bash.

```sh
python -m pip install -r requirements.txt
npm --prefix web ci
python -m scripts.prepare_assets
```

`python -m scripts.prepare_assets` generates the local datasets, verifies the model files and checks the embedding dimensions. Use `--data-only` if you just want to inspect the synthetic data. The application needs the embedding model to run searches.

### 2. Environment variables

Copy [`.env.example`](.env.example) to `.env` and [`web/.env.example`](web/.env.example) to `web/.env.local`. Fill in the three required server settings from the **same Supabase project**.

| Variable | Required | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | Yes | PostgreSQL connection URI, using the direct connection or Supabase session pooler on port 5432. URL-encode special characters in the password. |
| `SUPABASE_URL` | Yes | Project URL used to verify authentication and match the database target. |
| `SUPABASE_PUBLISHABLE_KEY` | Yes | Publishable client key beginning with `sb_publishable_`. Served to the browser through `/config`. |
| `WEB_ORIGIN` | Optional | Comma-separated allowed frontend origins. The template uses `http://localhost:5173`. |
| `VITE_API_URL` | Optional, web only | Browser-facing API origin. Defaults to `http://127.0.0.1:8001`. |
| `ENABLE_FREE_LLM` | Optional | Defaults to `false`. Set to `true` to enable model planning and optional summaries. |
| `GROQ_API_KEY` | Optional | Enables Groq routing and generation. |
| `GEMINI_API_KEY` | Optional | Enables Gemini as a fallback provider. |
| `OPENROUTER_API_KEY` | Optional | Enables the OpenRouter free route. |
| `LLM_FAILOVER_ENABLED` | Optional | Defaults to `true`. Allows additional supported cloud providers when available. |
| `II_OLLAMA_MODEL` | Optional | Installed model name for Ollama on `127.0.0.1:11434`. Requires model planning to be enabled. |
| `II_RERANK` | Optional | Defaults to `true`. Controls the local cross-encoder. |
| `II_SYNTHETIC_GUIDANCE` | Optional | Defaults to `true` for this portfolio. Set to `false` to prevent ticket investigations from falling back to synthetic history for private reports. This leaves the public sample catalog available. |
| `SUPABASE_SECRET_KEY` | Browser tests only | Allows the authenticated smoke test to create and remove its temporary account. Leave blank for normal use. |
| `CAMPUS_TEST_DB` | Tests only | Set to `1` to include integration tests. Leave unset to skip them. |
| `CAMPUS_TEST_PROVIDERS` | Tests only | Opts the dialogue regression tests into configured providers. Leave unset for local evaluation. |

Keep database credentials, secret keys and provider tokens out of the web directory. Only the API origin belongs in `web/.env.local`. The provider switch controls application behavior. Check your provider's billing settings and quotas before enabling external calls. Configured providers may receive questions and selected evidence.

### 3. Initialize the database

```sh
python -m scripts.setup_db
```

Check the reported target counts before continuing. The first installation requires zero public relations and zero Auth users. Run it **before creating an account**. Do not point this routine at a shared database.

```sh
python -m scripts.setup_db apply
python -m app.db.worker
python -m app.db.database_health
```

The installer applies the schema, builds the casebook and activates CU-5.0. For an existing CU-5.0 installation, `python -m scripts.setup_db upgrade-visibility` applies only the [visibility policy update](migrations/012_visibility.sql) without reseeding. Run `python -m scripts.setup_db upgrade-functions` to [restrict internal database helpers](migrations/013_function_access.sql) on existing installations. Both updates are included on a fresh install. The worker drains pending embedding jobs. Expect the first run to take longer than a normal startup. The audit should report `"status": "ready"` and `"passed": true`. Installation spans multiple transactions. Inspect a failed stage before retrying.

### 4. Run the workspace

**Terminal 1** · Start the API with the Python environment active.

```sh
python -m uvicorn app.api.server:app --host 127.0.0.1 --port 8001
```

**Terminal 2** · Start Vite from the repository root.

```sh
npm --prefix web run dev -- --port 5173 --strictPort
```

Open [the workspace](http://localhost:5173), create an account and complete email confirmation if enabled. Sign in and try the [sample conversation](#an-investigation-in-three-questions). For an exact lookup, ask **Is LIVE-008 resolved yet?** The seeded answer is `LIVE-008 · Status — Open`.

The API runs a background embedding worker. [Health](http://127.0.0.1:8001/health) checks the process, [readiness](http://127.0.0.1:8001/ready) checks the active dataset and index, and [OpenAPI](http://127.0.0.1:8001/docs) lists the API endpoints.

**Initial administrator** · To manage assignments, roles and procedures, run `python -m scripts.bootstrap` locally and enter a confirmed account's email. It promotes one account only when no administrator exists. There are no bundled login credentials.

## Project structure

```text
.
├── app/
│   ├── api/                    FastAPI routes and authentication
│   ├── assistant/              Planning, dialogue and evidence checks
│   ├── db/                     Connection settings, queries and worker
│   ├── llm/                    Provider calls and quota tracking
│   └── retrieval/              Embeddings, fusion and reranking
├── data/
│   ├── campus_data/            Location sources and generated fixtures
│   ├── casebook/               Diagnostic examples
│   ├── incident_history/       Historical records and shared events
│   └── resolution_outcomes/    Verified and incomplete outcomes
├── evaluation/                 Retrieval and dialogue benchmarks
├── migrations/                 Ordered SQL migrations
├── scripts/                    Setup and administration
├── tests/                      Unit and integration checks
├── web/                        React workspace and browser checks
└── docs/                       Architecture and screenshots
```

## Testing

[GitHub Actions](.github/workflows/ci.yml) builds the web client, checks Python formatting and lint rules, scans tracked files, audits dependencies and runs tests with cloud model calls disabled. The workflow also installs CU-5.0 in a disposable PostgreSQL 16 service with pgvector, runs all database tests including the permission and lifecycle checks, and fails on skipped tests. CI replays 200 assistant turns with reference checks. Two Chrome workflows cover simulated HTTP failures and a three-role journey against the real local API and database. Only the identity provider is simulated in the second workflow. Live Supabase authentication and cloud model calls remain separate checks.

Run the checks against a dedicated synthetic installation after setup. The default test run expects the root environment file and generated assets. Keep `ENABLE_FREE_LLM=false` and `CAMPUS_TEST_PROVIDERS` unset for repeatable local checks.

| Command | Coverage |
| --- | --- |
| `npm --prefix web run build` | TypeScript checks and production bundle |
| `cd web && node workspace-smoke.mjs` | Run after the build with local Chrome. Covers pagination, save failure, retry, refresh, investigation and follow-up. |
| `python -m tests.browser_journey` | After the isolated setup and default web build, exercise reporting, historical guidance, assignment, resolution, verification and analytics at desktop and mobile widths |
| `python -m evaluation.turns` then `python -m evaluation.score_turns --strict offline` | Replay and grade the offline conversation regression set on the isolated database |
| `python -m unittest discover -s tests` | Planning, response scope, retrieval, privacy and frontend bundle checks |
| `python -m tests.test_live` | Live database permissions and incident operations in a rolled-back transaction |
| `python -m app.db.database_health` | Edition, indexed documents, outcome consistency and stale vectors |
| `python -m evaluation.verify_grounding` | 40 known, ambiguous and unsupported queries |
| `python -m evaluation.verify_challenge` | 12 additional free-text retrieval cases |
| `python -m evaluation.dialogue_suite` | 510 scripted turns across 470 scenarios using the local planner |

To include the database-backed unittest cases, run `$env:CAMPUS_TEST_DB = "1"` in PowerShell or `export CAMPUS_TEST_DB=1` in Bash before discovery. These tests assume the seeded counts and may perform transactional writes.

**Isolated database suite** · To reproduce CI without cloud credentials, prepare the assets and an empty disposable PostgreSQL cluster with pgvector installed. Create the database `incidentatlas_test` on loopback. Set `PGPORT` and `PGPASSWORD` for its local `postgres` user. Run `python -m tests.local_db install` once and `python -m tests.local_db test` for each run. This harness creates roles and a minimal Auth schema only in that dedicated cluster. It exercises the real PostgreSQL policies and simulates identity verification.

**Live browser checks** require local Chrome and both servers. The first command runs without a login. The second requires the test-only Supabase secret and checks linked tickets and outcome filters.

```sh
node web/design-smoke.mjs
node --env-file=.env web/smoke.mjs --history
```

Use `node --env-file=.env web/smoke.mjs --semantic` to exercise live provider planning, follow-up filtering and diagnosis. This consumes provider quota.

Use `ATLAS_TEST_PORT` to override the browser test port if Vite is running on a different localhost port. See the [benchmark guide](docs/evaluation.md) for model downloads, scoring and reproduction commands.

## Limitations and future improvements

- **Synthetic evidence.** The same scenario families appear across the generated history. An independently authored, anonymized evaluation set would better measure generalization to unfamiliar reports.
- **Diagnosis is conditional.** Agreement between historical cases does not establish the cause of an active incident. Analyst confirmation is still required. Future evaluations should track unsupported claims and missed clarifications by service.
- **Deployment scope.** This is a single-campus portfolio build. Before operational use, validate policies with service owners, review data retention and provider access, and move process-local rate limits to shared storage for multi-instance deployments.

## License

The original source code and documentation are available under the [MIT License](LICENSE). External model weights, fonts, libraries and referenced university materials retain their own licenses and terms.

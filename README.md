<p align="center">
  <img src="web/public/atlas.svg" width="56" height="56" alt="">
</p>

<h1 align="center">IncidentAtlas</h1>

<p align="center"><strong>A campus service desk that connects active incidents to verified fixes through conversational search.</strong></p>

<p align="center">
  <a href="#an-investigation-in-three-questions">Example investigation</a> ·
  <a href="#screenshots">Screenshots</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#local-setup">Local setup</a> ·
  <a href="#testing">Testing</a>
</p>

![IncidentAtlas campus overview showing the active queue, priority counts and assistant](docs/screenshots/overview.png)

## Why build this?

A student has paid their fees, but the portal still shows a balance. Searching for “payment” brings up receipts, incomplete investigations and fixes for several unrelated problems. A service desk analyst needs to know which earlier cases share this symptom, which fixes were verified and what still needs checking.

IncidentAtlas keeps the ticket, the evidence and the follow-up conversation together. An analyst can open a cited case, check the diagnosis against its timeline and ask a narrower question without reconstructing the search.

> This is an independent portfolio project. All tickets, procedures and outcomes are synthetic. Public information about Chandigarh University's Gharuan campus supplies location context. The university did not provide these incident records or endorse this project. [Data sources and generation](campus_data/README.md)

## An investigation in three questions

Open **Assistant** and ask these questions in the same chat. These are abbreviated results from the CU-5.0 dataset. Wording can vary by provider.

| Question | What the assistant returns | How it gets the answer |
| --- | --- | --- |
| What is the most likely cause of LIVE-008? | The fee ledger may have used an outdated semester mapping. Three distinct verified matches support this. The current cause still needs confirmation. | Hybrid retrieval uses the ticket's observation and searches historical cases. |
| What evidence supports that? | A receipt exists under the previous semester. The matching records are `HIST-4980`, `HIST-3610` and `HIST-3698`. | The conversation retains the incident and the supporting cases. |
| How many fee reconciliation incidents had that same cause? | 13 verified, resolved fee reconciliation incidents recorded that cause. | A scoped SQL query counts all eligible records for the service and cause. |

The numbers answer different questions. **Three** is the evidence set selected for this diagnosis. **Thirteen** is the count across the service history. Open **View sources** to inspect the three matches.

![Assistant showing a possible cause, an evidence warning and three linked source tickets](docs/screenshots/answer.png)

## Key features

- **Incident management** — Report a problem, filter the queue by campus location or severity, assign work, record attempts and review resolutions.
- **Conversational investigation** — Ask for a single fact, a ranked list, a comparison or an investigation. Follow-ups can refer to a previous selection, filter or cause.
- **Evidence review** — Separate verified fixes from workarounds, pending vendor responses and unconfirmed closures. Group related reports by event when weighing support.
- **Procedures and analytics** — Browse diagnostic cases and procedures, inspect monthly trends and drill into individual records.
- **Workspace controls** — Supabase authentication, User / Analyst / Admin roles, row-level access policies, a searchable command palette, light and dark themes, and a keyboard-accessible 3D companion.

## Screenshots

<details>
<summary><strong>Sign-in, overview and account settings</strong></summary>

![Sign-in with the interactive Atlas-01 companion](docs/screenshots/sign-in.png)

![Campus dashboard in light mode](docs/screenshots/light.png)

![Account and password settings](docs/screenshots/settings.png)

</details>

<details>
<summary><strong>Report, triage and inspect an incident</strong></summary>

![New incident form with location and service selectors](docs/screenshots/report.png)

![Incident inventory with filters and pagination](docs/screenshots/incidents.png)

![Workspace search for a historical ticket](docs/screenshots/search.png)

![Incident record with diagnostics, resolution and related event information](docs/screenshots/incident.png)

</details>

<details>
<summary><strong>Assistant, diagnostic cases, procedures and analytics</strong></summary>

![Assistant starting screen with suggested questions](docs/screenshots/assistant.png)

![Searchable library of diagnostic examples](docs/screenshots/casebook.png)

![Procedure reader with applicability and verification steps](docs/screenshots/procedures.png)

![Monthly activity, severity distribution and service categories](docs/screenshots/analytics.png)

</details>

<details>
<summary><strong>Mobile layouts</strong></summary>

<p align="center">
  <img src="docs/screenshots/mobile-overview.png" width="38%" alt="Mobile incident queue in light mode">
  &nbsp;&nbsp;
  <img src="docs/screenshots/mobile-assistant.png" width="38%" alt="Mobile assistant showing evidence for LIVE-008">
</p>

</details>

Screenshots use the running application with a temporary account. The account label is anonymized.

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

The initial dashboard has **2,430 tickets**, including **150 active** and **2,280 resolved**. The diagnostic library is separate from those totals. The repository contains the generators and their input tables. Data exports, model binaries and local evaluation results are rebuilt on demand.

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
python prepare_assets.py
```

`prepare_assets.py` generates the local datasets, verifies the model files and checks the embedding dimensions. Use `--data-only` if you just want to inspect the synthetic data. The application needs the embedding model to run searches.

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
| `SUPABASE_SECRET_KEY` | Browser tests only | Allows the authenticated smoke test to create and remove its temporary account. Leave blank for normal use. |
| `CAMPUS_TEST_DB` | Tests only | Set to `1` to include integration tests. Leave unset to skip them. |
| `CAMPUS_TEST_PROVIDERS` | Tests only | Opts the dialogue regression tests into configured providers. Leave unset for local evaluation. |

Keep database credentials, secret keys and provider tokens out of the web directory. Only the API origin belongs in `web/.env.local`. The provider switch controls application behavior. Check your provider's billing settings and quotas before enabling external calls. Configured providers may receive questions and selected evidence.

### 3. Initialize the database

```sh
python setup_db.py
```

Check the reported target counts before continuing. The first installation requires zero public relations and zero Auth users. Run it **before creating an account**. Do not point this routine at a shared database.

```sh
python setup_db.py apply
python worker.py
python database_health.py
```

The installer runs the SQL migrations in order, builds the casebook and activates CU-5.0. The worker drains pending embedding jobs. Expect the first run to take longer than a normal startup. The audit should report `"status": "ready"` and `"passed": true`. Installation spans multiple transactions. Inspect a failed stage before retrying.

### 4. Run the workspace

**Terminal 1** · Start the API with the Python environment active.

```sh
python -m uvicorn server:app --host 127.0.0.1 --port 8001
```

**Terminal 2** · Start Vite from the repository root.

```sh
npm --prefix web run dev -- --port 5173 --strictPort
```

Open [the workspace](http://localhost:5173), create an account and complete email confirmation if enabled. Sign in and try the [sample conversation](#an-investigation-in-three-questions). For an exact lookup, ask **Is LIVE-008 resolved yet?** The seeded answer is `LIVE-008 · Status — Open`.

The API runs a background embedding worker. [Health](http://127.0.0.1:8001/health) checks the process, [readiness](http://127.0.0.1:8001/ready) checks the active dataset and index, and [OpenAPI](http://127.0.0.1:8001/docs) lists the API endpoints.

**Initial administrator** · To manage assignments, roles and procedures, run `python bootstrap.py` locally and enter a confirmed account's email. It promotes one account only when no administrator exists. There are no bundled login credentials.

## Project structure

```text
.
├── server.py, assistant_service.py       API, authentication and chat turns
├── planner.py, semantic.py               Structured intent and plan validation
├── offline_planner.py, dialogue.py       Local interpretation and follow-ups
├── incident_queries.py, reports.py       Scoped queries and result formatting
├── retrieval.py, reranker.py             Candidate search and reranking
├── grounding.py, evidence.py             Evidence checks and supporting records
├── providers.py, quota.py                Model calls, fallback and usage
├── model.py, worker.py                   Embeddings and indexing
├── migration.sql, 002…011*.sql           Ordered schema, policies and indexes
├── prepare_assets.py, setup_db.py        Local assets and database initialization
├── campus_data/, casebook/               Location sources and diagnostic cases
├── corpus4/, corpus5/                    History generation and outcome validation
├── test_*.py, verify_*.py                Regression and retrieval checks
├── web/                                  React workspace and browser tests
└── docs/                                 Screenshots and test inputs
```

## Testing

Run the checks against a dedicated synthetic installation after setup. The default test run expects the root environment file and generated assets. Keep `ENABLE_FREE_LLM=false` and `CAMPUS_TEST_PROVIDERS` unset for repeatable local checks.

| Command | Coverage |
| --- | --- |
| `npm --prefix web run build` | TypeScript checks and production bundle |
| `python -m unittest discover` | Planning, response scope, retrieval, privacy and frontend bundle checks |
| `python test_live.py` | Live database permissions and incident operations in a rolled-back transaction |
| `python database_health.py` | Edition, indexed documents, outcome consistency and stale vectors |
| `python verify_grounding.py` | 40 known, ambiguous and unsupported queries |
| `python verify_challenge.py` | 12 additional free-text retrieval cases |
| `python -m corpus5.suite` | 510 scripted turns across 470 scenarios using the local planner |

To include the database-backed unittest cases, run `$env:CAMPUS_TEST_DB = "1"` in PowerShell or `export CAMPUS_TEST_DB=1` in Bash before discovery. These tests assume the seeded counts and may perform transactional writes.

**Browser checks** require local Chrome and both servers. The first command runs without a login. The second requires the test-only Supabase secret and checks linked tickets and outcome filters.

```sh
node web/design-smoke.mjs
node --env-file=.env web/smoke.mjs --history
```

Use `node --env-file=.env web/smoke.mjs --semantic` to exercise live provider planning, follow-up filtering and diagnosis. This consumes provider quota.

## Limitations and future improvements

- **Synthetic evidence.** The same scenario families appear across the generated history. An independently authored, anonymized evaluation set would better measure generalization to unfamiliar reports.
- **Diagnosis is conditional.** Agreement between historical cases does not establish the cause of an active incident. Analyst confirmation is still required. Future evaluations should track unsupported claims and missed clarifications by service.
- **Deployment scope.** This is a single-campus portfolio build. Before operational use, validate policies with service owners, review data retention and provider access, and move process-local rate limits to shared storage for multi-instance deployments.

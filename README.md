# Account Intelligence Engine

Turns a raw list of company domains into a scored, ranked, deduplicated set of accounts that sales can act on, with every enrichment attempt recorded in PostgreSQL.

## Business problem

Account lists reach sales from many places: events, LinkedIn exports, partner sheets, Clay tables. They arrive with bad domains, duplicates, accounts already worked last week, and no indication of which ones matter. Reps either burn time on poor-fit accounts, or the team burns enrichment credits re-enriching the same companies.

This system answers three questions for each account:

1. Is the input usable? Domains are validated and normalized, and duplicates are removed.
2. Do we already know it? Domains enriched successfully in the last 30 days are skipped, which saves provider credits.
3. Is it worth a rep's time? Apollo firmographics are scored against a deterministic ICP and the account is marked qualified or not.

## Who it serves

| User | What they get |
|---|---|
| GTM / RevOps engineer | A repeatable, auditable enrichment pipeline with a cost cap (`--max-calls`) and per-account failure isolation. |
| SDR / AE | A ranked list of qualified accounts with the score breakdown. |
| Sales leadership | SQL-queryable history: qualification rate, failures by reason, weekly throughput. |

## Workflow

1. A prospect list arrives as a CSV, or as rows posted by Clay or n8n.
2. **Validate and deduplicate.** Invalid domains and in-file duplicates are marked and not sent to the provider.
3. **Skip recent.** Domains enriched successfully in the last 30 days are not enriched again.
4. **Enrich.** Apollo is called with retry and backoff. A circuit breaker stops the batch after 5 consecutive transient provider failures. An auth error stops it immediately.
5. **Score.** Each company gets up to 100 points: employees ≥ 1000 (30), industry in {Software, SaaS, Technology, Internet} (30), country = United States (20), revenue ≥ $10M (20). A score of 70 or more is qualified. The rules are in [models/icp.py](models/icp.py).
6. **Persist.** The company, the enrichment run and the score are written in one transaction. JSON and CSV files are written after commit.
7. **Report.** The batch is ranked, a summary is printed, and results can be queried with SQL.

## Architecture

| Layer | Responsibility | In this repo |
|---|---|---|
| **Clay** | Sources and pre-enriches lists, then sends rows downstream. | No. External. |
| **n8n** | Orchestration: receives the Clay webhook, calls the Python API, writes results to HubSpot, handles retries and alerts. | No. External. |
| **Python** (FastAPI + CLI) | Validation, dedup, Apollo enrichment, ICP scoring, persistence. The system's logic. | Yes |
| **PostgreSQL** | Source of truth: companies, enrichment runs, qualification results. Idempotency and constraints. | Yes |
| **HubSpot** | System of action for reps: qualified companies, score and owner. | No. External. |

Implemented here: the Python and PostgreSQL layers, and the Apollo client. Clay, n8n and HubSpot are the intended integration surface. No Clay, n8n or HubSpot code or workflow exports are in this repo. See [Limitations](#limitations).

### Data flow

```mermaid
flowchart LR
    subgraph Clay["Clay"]
        C1[Prospect table]
    end
    subgraph n8n["n8n"]
        N1[Webhook trigger]
        N2[Call Python API]
        N3[Filter qualified]
        N4[Upsert in HubSpot]
    end
    subgraph Python["Python: FastAPI + CLI"]
        P1[Validate + normalize domain]
        P2[Deduplicate + skip recent]
        P3[Apollo client: retry, backoff, circuit breaker]
        P4[Pydantic normalization]
        P5[ICP scoring]
    end
    subgraph PG["PostgreSQL"]
        D1[(companies)]
        D2[(enrichment_runs)]
        D3[(qualification_results)]
    end
    APOLLO[[Apollo API]]
    subgraph HS["HubSpot"]
        H1[Company + score + qualified flag]
    end

    CSV[CSV file] -->|CLI --csv| P1
    C1 --> N1 --> N2 -->|POST /companies| P1
    P1 --> P2
    P2 <-->|30-day freshness check| D2
    P2 --> P3 <--> APOLLO
    P3 --> P4 --> P5
    P5 -->|one transaction| D1 & D2 & D3
    P5 -->|status, icp_score, is_qualified| N3 --> N4 --> H1
```

### Sequence

```mermaid
sequenceDiagram
    autonumber
    participant Clay
    participant n8n
    participant API as Python API
    participant PG as PostgreSQL
    participant Apollo
    participant HubSpot

    Clay->>n8n: Webhook: batch of rows
    n8n->>API: POST /companies [rows]
    API->>API: Validate, normalize, dedupe
    API->>PG: Which domains were enriched in the last 30 days?
    PG-->>API: Recent domains (skipped)
    loop each remaining domain (up to max_calls)
        API->>PG: Insert enrichment_run (running)
        API->>Apollo: GET organizations/enrich?domain=
        alt success
            Apollo-->>API: Company JSON
            API->>API: Normalize, score ICP
            API->>PG: Commit company, run=succeeded, score
        else provider error
            Apollo-->>API: Error / timeout
            API->>PG: Run=failed + error_code
        end
    end
    API-->>n8n: [{row_number, status, icp_score, is_qualified, error_type}]
    n8n->>HubSpot: Upsert qualified companies
    HubSpot-->>n8n: OK
```

The same pipeline runs from the CLI with `--csv` or `--domain`, without Clay, n8n or HubSpot.

## Project structure

```text
api/          FastAPI app, request/response schemas, result mapping
clients/      Apollo and AbstractAPI HTTP clients (error codes, retry/backoff)
database/     schema.sql, migrations/, init_db.py, repository.py, queries.py
models/       Company and ICP models/scoring profile
services/     Batch processing, enrichment, scoring, persistence
tests/        pytest suite (unit, mocked HTTP, PostgreSQL integration)
data/input/   Sample CSV for the demo
data/output/  Per-company JSON/CSV output (generated)
main.py       CLI entry point
config.py     Settings loaded from the environment
```

## Setup

Requires Python 3.12 and a PostgreSQL server you can create databases on.

### 1. Install dependencies

```bash
git clone <repository-url>
cd Account-Intelligence-Engine
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure `.env`

```bash
cp .env.example .env
```

Edit `.env` and replace every placeholder. Every variable in [.env.example](.env.example):

| Variable | Placeholder | Purpose |
|---|---|---|
| `ABSTRACT_API_KEY` | `your_abstract_api_key` | AbstractAPI key. Required at startup. |
| `APOLLO_API_KEY` | `your_apollo_api_key` | Apollo key. Used for all enrichment. Required. |
| `DB_HOST` | `localhost` | Postgres host. Loaded into settings. |
| `DB_PORT` | `5432` | Postgres port. Loaded into settings. |
| `DB_NAME` | `account_intelligence` | Database name. Loaded into settings. |
| `DB_USER` | `postgres` | Database user. Loaded into settings. |
| `DB_PASSWORD` | `your_db_password` | Database password. Loaded into settings. |
| `DATABASE_URL` | `postgresql://postgres:your_db_password@localhost:5432/account_intelligence` | The connection string the app uses. Keep it consistent with the `DB_*` values. |
| `TEST_DATABASE_URL` | `postgresql://postgres:your_db_password@localhost:5432/account_intelligence_test` | Throwaway database for integration tests. **Its tables are truncated.** Never reuse `DATABASE_URL`. |
| `API_KEY` | `your_inbound_api_key` | Reserved for inbound auth on the API. Loaded but not enforced yet. |

`.env` is git-ignored. Do not commit real keys. If `TEST_DATABASE_URL` is unset, the integration tests skip.

### 3. Initialize the database

Create the app and test databases, then create the tables:

```bash
createdb account_intelligence
createdb account_intelligence_test
python -m database.init_db        # prints "Tables created."
```

`init_db` applies [database/schema.sql](database/schema.sql), which is idempotent (`IF NOT EXISTS`) and safe to re-run. Run it from the repo root, because it reads `database/schema.sql` by relative path. The test fixture applies the same schema to `TEST_DATABASE_URL` itself, so the test database needs no separate init.

[database/migrations/](database/migrations/) holds incremental SQL for databases created before the current schema. A fresh database does not need them.

### 4. Run the tests

```bash
python -m pytest
```

- Unit and mocked-HTTP tests need no network, keys or database.
- `tests/test_db_integration.py` needs `TEST_DATABASE_URL`.
- `tests/test_batch_loop.py` currently fails (6 tests). See [Limitations](#limitations).

To run everything that currently works:

```bash
python -m pytest --deselect tests/test_batch_loop.py
```

## Run the demo

The demo uses the CLI and needs a valid `APOLLO_API_KEY`. It spends Apollo credits (one per domain, capped by `--max-calls`).

```bash
# Single account
python main.py --domain stripe.com

# Batch from the sample CSV (data/input/batch_company.csv), capped at 5 provider calls
python main.py --csv --max-calls 5

# Batch from your own CSV (columns: domain,source)
python main.py --csv path/to/prospects.csv

# Re-run the same CSV: recently enriched domains are skipped and cost no credits
python main.py --csv --max-calls 5
```

Input format:

```csv
domain,source
sap.com,linkedin.com
adobe.com,linkedin.com
```

Results:
- The terminal prints a batch summary with a status per domain: `SUCCESS`, `FAIL` or `SKIPPED`.
- `data/output/<domain>.json` and a CSV are written for each success.
- The exit code is 1 if any account failed, otherwise 0.

Query what was stored:

```bash
python main.py --query get-top-icp-score
python main.py --query get-qualified-from-all        # % qualified
python main.py --query get-list-enrichment-fail
python main.py --query get-total-count-industry
python main.py --query get-duplicate-domains
python main.py --query get-qualified-from-batch
python main.py --query get-processed-this-week
python main.py --get-specific-industry "Technology"
```

### API (in progress)

```bash
uvicorn api.app:app --port 8001
# POST /companies  body: list of rows (see api/schemas/companies.py)
```

This endpoint does not start yet. See [Limitations](#limitations). [api/client.py](api/client.py) is a sample call, not a test.

## Reliability design

- **Failure model:** Apollo down, database down, process crash and uncertain commit are each handled explicitly. Failures are recorded with a short `error_code`, and provider text is never stored.
- **Consistency:** Company, run and score are written in one transaction. Provider calls happen outside it, and files are written after commit.
- **Idempotency:** `UNIQUE(domain)` with upserts. `UNIQUE(enrichment_run_id)` on results. Only one `running` run per domain, enforced by a partial unique index. Runs left `running` by a crash are closed as failed at the next CLI start.
- **Data quality:** Domains are normalized, and a `CHECK` constraint enforces the canonical form. Upserts use `COALESCE`, so a sparse response doesn't overwrite known data.
- **Cost control:** 30-day freshness skip, `--max-calls`, an auth-error stop and a transient-failure circuit breaker.

## Work In progress


- **The FastAPI endpoint does not run.** `api/app.py` fails on import (`from api.schemas import CompanyIn`; `api/schemas/` has no `__init__.py` export). Past that, it calls `process_api_batch(conn, rows, settings)` but the function is defined as `(batch, conn, settings)`. It also passes a `conn` keyword that `fetch_with_posted` doesn't accept. `api/client.py` also expects a dict response, but the endpoint returns a list.
- **`tests/test_batch_loop.py` is stale.** It patches `main.process_company`, which no longer exists, so 6 tests fail. The other 30 pass with `TEST_DATABASE_URL` set.
- **Need to add waterfall to API enrichment ordered on cost effectiveness.** `clients/abstract_api.py` remains, but nothing calls it, and `ABSTRACT_API_KEY` is still required at startup.
- **`API_KEY` is not enforced yet.** The endpoint has no authentication.

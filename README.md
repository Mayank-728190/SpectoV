# NeuroRoute
### Self-Optimizing AI Inference Architecture · SpectoV SNH-AI-02

A working **foundation and deterministic vertical slice**, not the completed hackathon system.
NeuroRoute enumerates computational DAGs, validates permissions and budgets, scores candidate
quality/cost/latency predictions, executes the chosen graph using LangGraph, evaluates evidence,
and accepts, escalates once, or abstains.

**No mock LLM answers or invented dashboard metrics.** The current components are a safe arithmetic
interpreter, user-scoped lexical retrieval, passage reranking, extractive answering, and source-span validation.
General questions without evidence deliberately abstain. Live model execution, trained complexity classification,
vector RAG and multimodal inference are unfinished.

## Start with Docker (recommended)
Requires Docker Desktop with Compose, internet for the first build, and free ports 3000, 8000, 5432.

```sh
# From the repository root; skip copying if .env already exists.
cp .env.example .env
python start_all.py
# Equivalent: docker compose up --build
```

Windows: copy `.env.example` to `.env` in Explorer, then run `start_all.bat`.
PowerShell also supports `./start_all.ps1`; no execution-policy change is necessary if using the batch file.

- Dashboard: **http://localhost:3000**
- Interactive API docs: **http://localhost:8000/docs**
- Readiness: **http://localhost:8000/ready**
- Pause all containers without removing them: `docker compose stop`. Resume unchanged images with `docker compose start`; after editing code, rebuild with `docker compose up --build`.
- PostgreSQL data survives restarts in the `neuroroute_pgdata` volume.
- `docker compose down -v` **deletes this project's database**; use only when intended.
- Redis is optional infrastructure, not used by the slice: `docker compose --profile extras up -d`.

All published ports bind to loopback. Defaults are **local development only**.
Do not expose the application publicly without proper identity management, TLS and deployment review.

## Native development / venv
Python 3.12 and Node.js 24 LTS recommended. Stop the Docker stack first to avoid port conflicts.

```sh
python start_all.py --local --setup
# Later:
python start_all.py --local
```

This creates an ignored `.venv/`, installs hash-locked Python dependencies and npm's lockfile,
migrates an ignored local SQLite database, and starts both servers.
Native mode intentionally overrides DATABASE_URL to SQLite; Docker uses PostgreSQL.
The launcher never overwrites an existing `.env`. The local repository already has an ignored,
credential-free `.env` and `.venv`; neither belongs in Git.

Manual environment activation:
- PowerShell: `.venv/Scripts/Activate.ps1`
- Git Bash: `source .venv/Scripts/activate`
- Linux/macOS: `source .venv/bin/activate`

Manual backend startup after installing:
```sh
python -m alembic -c backend/alembic.ini upgrade head
python -m uvicorn neuroroute.api:app --host 127.0.0.1 --port 8000
# In another terminal:
cd frontend
npm run dev
```
Manual startup respects DATABASE_URL in the environment / root .env.
Always migrate first; the application does not create tables on startup.

## Try three different pathways
1. `(125 + 75) * 3 / 2` → calculator → answer → evidence → **300**.
2. Upload a text file containing `NeuroRoute launch city is Pune.`, then ask
   `NeuroRoute launch city` → retrieval → extractive answer → evidence, with chunk citation.
3. Attach the two files in [examples/badges](examples/badges/) in numeric order, select FAST,
   and ask `Ruby badge expiry month`. The first chunk lacks a supporting sentence. A new graph
   inspects more chunks and reranks passages, then verifies **October** against the source.
4. Ask `rocket launch date` against the badge documents → no matches → abstain without a retry.
   Unsupported general-knowledge questions without documents also abstain.

Use **Preview graph** to inspect selected/rejected candidates without executing components.
Graph Inspector, Live Node Trace, and Analytics read actual plans, events and measurements.
A retrieved passage is an **excerpt**, not a guaranteed semantic answer; lexical overlap is a
baseline evidence signal and can be misleading. No quality score is calibrated.

## Implemented stack
| Layer | Current implementation |
|---|---|
| UI | Next.js App Router, React, TypeScript, Tailwind, React Flow, Recharts |
| API | FastAPI, Pydantic v2, typed service contracts |
| Routing | Feature-based complexity baseline, bounded DAG search, scoped latency feedback, mode-specific utility |
| Execution | Async LangGraph, fan-out/fan-in dependencies, node/deadline timeouts, sequenced SSE |
| Evidence | Exact rational calculator, bounded TXT/PDF upload, lexical search, excerpt reranking, DB-verified citations |
| Persistence | SQLAlchemy 2.x, Alembic, PostgreSQL; SQLite fallback for local development/tests |
| Provider boundary | OpenAI-compatible HTTP adapter; explicit transport tests, not live inference |
| Delivery | Docker Compose, cross-platform launchers, CI checks, reproducible local smoke benchmark |

The planner checks availability, dependencies, cycles, terminal evidence, tool permissions,
privacy opt-in, context limits, predicted costs, deadlines and graph bounds.
Local provider charges are zero; infrastructure/CPU cost is **not** measured or priced.
Unknown-priced external components cannot satisfy a monetary budget and are not registered.
Latency forecasts use registry priors until there are five successful timings for a component
among the owner's last 32 terminal runs. They then blend a recent p90 with the prior. Inspect the
sample count and forecast in Graph Inspector, or set `ROUTING_LATENCY_FEEDBACK=false` to freeze
priors. One snapshot and reservation ledger cover the entire run, including escalation.

## Configuration and secrets
Copy `.env.example`; never commit `.env` or put provider keys into frontend variables.
`API_TOKEN` enables one development bearer identity; supply it in the dashboard Configuration
screen (memory only), or the Authorization header. Empty token means one explicit local-dev identity.
This is **not** multi-user production authentication or RBAC.

Model names/base URL/key settings document the future gateway boundary. **Setting a key does
not enable planner model calls**: gateway pricing reservations and integration remain unfinished.
No external provider was called during implementation. Audio and image requests return explicit
unavailability errors, not simulated processing.

Uploaded documents and request bodies have bounded sizes. Documents are never executed or
interpreted as policies. The current parser runs in a worker thread, not an isolated sandbox:
do not process hostile PDFs on a public service without process isolation.
Prompt text and documents are stored locally; configurable retention/deletion jobs are not yet built.
In-process rate limiting is local-MVP only, not distributed admission control.

## Test and verify
Activate .venv, or replace `python` with `.venv/Scripts/python` on Windows.

```sh
python -m pytest backend -q
python -m ruff check backend
python -m ruff format --check backend
python -m mypy --config-file backend/pyproject.toml backend/neuroroute
python -m pip_audit --local --skip-editable

cd frontend
npm run format:check
npm run test:unit
npm run typecheck
npm run build
npm audit
# Against the running Docker stack:
npx playwright install chromium
npm run test:e2e
```
On Windows with Edge already installed, use `PW_CHANNEL=msedge npm run test:e2e`
in Git Bash or set `$env:PW_CHANNEL="msedge"` in PowerShell.

PostgreSQL + pgvector extension smoke check (after Compose starts):
```sh
python scripts/check_postgres.py
```
This uses root .env / DATABASE_URL and adds a synthetic run to the configured development database.
The extension is installed/tested, but **vector retrieval is not implemented**.

**v0.2 verification (project stopped):** 84 backend tests, six frontend stream tests and one
headless browser replay passed. The replay runs the built dashboard against a real recorded
temporary-DB run, with no HTTP servers. After `npm run build`, run `npm run test:replay`
from `frontend/` (choose `PW_CHANNEL=msedge` if using installed Edge). Strict mypy, Ruff,
TypeScript, Prettier and the production build passed. Full Docker/PostgreSQL/live browser E2E
was verified on v0.1, not re-run for this revision. See [status](docs/STATUS.md).

## Document grounding diagnostic
```sh
python scripts/benchmark_grounding.py --output benchmarks/reports/my-grounding-run.json
```
Same 16 labeled cases, HTTP test client, FAST mode and exact quote/source or correct abstention
criterion: **6/16 before → 16/16 after**. These are development diagnostics, not held-out
accuracy. Inspect row-level [before](benchmarks/reports/grounding-before.json) and
[after](benchmarks/reports/grounding-after.json) results or open Baseline Comparison.
Archived measurements never enter your personal run analytics.

## Measured smoke benchmark
```sh
python scripts/benchmark_local.py --repeats 3 --output benchmarks/reports/my-run.json
```
The script refuses to overwrite evidence. It uses a disposable migrated SQLite database,
30 labeled synthetic cases, seeded interleaving and repeated execution. It includes planning,
database/event writes, failed attempts and escalation in wall time. Outputs JSON and CSV.

v0.2 [report](benchmarks/reports/local-smoke-v2.json) / [CSV](benchmarks/reports/local-smoke-v2.csv). Latency feedback is frozen for this comparison so one benchmark policy cannot train on the other's timings:

| Local policy | Runs | Fixture success | Mean wall latency | Mean component calls |
|---|---:|---:|---:|---:|
| Fixed full-component | 90 | 100% | 106.27 ms | 5.00 |
| Adaptive | 90 | 100% | 77.47 ms | 2.97 |

These are **smoke fixtures, mostly arithmetic**, not a held-out general AI benchmark.
The fixed local policy always invokes all local components, including ones irrelevant to a task.
This shows avoidance of unnecessary local computation under these conditions only.
No statistical significance, real-model accuracy or monetary savings is claimed.
Official strong-model and static-small-first baselines, 250-case evaluation, groundedness evaluation,
Brier score/ECE, and benchmark *execution* APIs are not implemented. Published artifacts are read-only.

## Repository map
```text
backend/
  neuroroute/        contracts, analysis, planning, execution, evidence, DB, API, gateway
  migrations/       explicit Alembic revision
  tests/            unit, integration, failure and security tests
  requirements*.lock
frontend/
  app/              dashboard and six navigation views
  tests/            Playwright browser tests
benchmarks/
  datasets/         Local smoke fixtures and multi-document diagnostics
  reports/          actual immutable measured JSON/CSV
scripts/            benchmark and PostgreSQL verification
docs/               architecture, roadmap, status, dependency review, API and demo
compose.yaml        PostgreSQL/pgvector, backend, frontend, optional Redis
start_all.*         Windows, PowerShell, Bash and Python launchers
```

## Next implementation phase
Implement priced provider nodes and full call accounting, real model escalation/fallback,
sentence-transformers + pgvector retrieval, trained complexity classifier and calibration.
Then add vision, role-protected benchmark APIs, official baselines, full telemetry/retention
and fresh-clone CI E2E. This repository is intentionally not labeled challenge-complete.

[Architecture](docs/ARCHITECTURE.md) · [Checklist](docs/ROADMAP.md) ·
[API](docs/API.md) · [Demo](docs/DEMO.md) · [Dependency decisions](docs/DEPENDENCIES.md)

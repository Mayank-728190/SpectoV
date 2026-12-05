# NeuroRoute architecture / implementation contract

## Scope and honesty
Incremental modular monolith. Local deterministic components are actual computations,
not LLM substitutes. No general-knowledge answers are fabricated. Missing evidence
causes abstention. No accuracy, calibrated confidence, or cost savings claims until measured.
Provider execution requires explicit configuration; unknown prices remain null.

## Dependency map
Next.js/React -> authenticated FastAPI -> input analyzer -> baseline estimator
-> bounded candidate DAG enumeration -> validator -> normalized utility optimizer
-> LangGraph executor -> allowlisted component registry -> calculator / lexical
retriever / passage reranker / extractive answerer / DB-backed evidence checker.
The HTTP model adapter is implemented in isolation, not registered for inference.
Evaluator -> bounded escalation -> additional validated graph or abstention.
SQLAlchemy repository stores runs, plans, traces, documents and evidence.
Alembic owns schemas. PostgreSQL is deployment storage; SQLite is test/local fallback.
Redis/pgvector services are infrastructure foundations; vector RAG is a later phase.

```mermaid
flowchart LR
 UI[React playground] --> API[FastAPI]
 API --> A[Analyzer / complexity baseline]
 A --> P[Candidate DAG search]
 P --> V[Policy / budgets / DAG validation]
 V --> O[Quality-cost-latency optimizer]
 O --> G[LangGraph executor]
 G --> C[Calculator]
 G --> R[User-scoped retrieval]
 R --> X[Optional passage reranking]
 DB --> H[Scoped timing history]
 H --> O
 G --> E[Evidence evaluator]
 E --> S{Accept / escalate / abstain}
 S --> P
 G --> DB[(SQLAlchemy / PostgreSQL)]
 G --> SSE[Sequenced SSE trace]
 SSE --> UI
```

## Typed boundaries
See backend/neuroroute/contracts.py before implementation.
Analyzer.analyze(InferenceRequest) -> Analysis
Estimator.estimate(Analysis) -> Complexity
Planner.plan(request, analysis, complexity) -> Selection
Validator.validate(plan, request) -> None (or controlled PolicyError)
Component.execute(context, upstream) -> ComponentOutput (async)
ModelGateway.complete(model, prompt, max_tokens) -> ModelResponse (async)
Evaluator.evaluate(outputs) -> QualityEvaluation
EscalationController.decide(evaluation, remaining limits) -> Decision

## Initial schema
- users(id UUID, role, created_at)
- runs(id UUID, owner_id, status, request JSON, result JSON, created_at UTC)
- plans(id UUID, run_id FK, payload JSON; immutable selected/rejected snapshots)
- events(id UUID, run_id FK, seq, payload JSON; UNIQUE(run_id, seq))
- documents(id UUID, owner_id, filename, mime, created_at UTC)
- chunks(id UUID, document_id FK, position, text)
JSON plan records include typed nodes/edges, cost predictions, policy version.
JSON run results include per-node actual timings and usage, quality signals and escalation.
Later normalized tables: usage, confidence, escalations, feedback, benchmark datasets/results,
routing versions, retention jobs and vector embeddings. Not silently claimed implemented.

## Smallest proof
Arithmetic: calculator -> answer -> evidence.
Document: retrieve(top 1) -> answer -> evidence, or retrieve(top 8) -> rerank -> answer -> evidence.
Calculator and retrieval can be independent roots. Other text: local answerer abstains.
Each request enumerates direct/tool/evidence variants; validity, permissions, quality
and budgets choose among them. Weak local outputs can trigger bounded retrieval escalation.
Forecast quality/cost are heuristic; component latency forecasts can use observed timing history.
A single immutable-in-practice forecast snapshot is taken at preflight. Successful current-version
timings only, 32 most recent owner-scoped terminal runs, at least five samples per component.
Forecast = max(prior / 2, (8 × prior + n × observed_p90) / (8 + n)). DAG latency is critical path,
not sum of all nodes. Admission still checks registry budgets and the original hard deadline.

On insufficient coverage, the controller proposes a different graph only if another matching
chunk exists. The validator checks remaining reservations and deadline. RunJournal commits plan
snapshots with plan events and terminal outcomes with terminal events; SSE delivers after commit.

## Safety boundaries
No eval/shell, no arbitrary user DAG execution, allowlist only. Document IDs authorized
before planning; evidence never interpreted as instructions. File sizes/type bounded.
Audio rejected with explicit unavailable response. Image support remains unavailable until
a vision adapter and validation tests are implemented. Local loopback development auth
identity is explicit; remote deployment requires bearer token. Provider data transfer opt-in.

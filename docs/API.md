# NeuroRoute API 0.2
Interactive schemas: `/docs`; OpenAPI: `/openapi.json`. Supply `Authorization: Bearer <API_TOKEN>`
if configured. Empty token is **single-user loopback development mode**. Do not send provider keys.

| Method and path | Behavior |
|---|---|
| GET /health, /ready | Process health and database readiness; no model invocation |
| POST /api/v1/plans/preview | Owned document check + candidates, chosen graph, latency forecast basis; no run written |
| POST /api/v1/inference | Prepared graph → execution → recorded result |
| POST /api/v1/inference/stream | Same preflight and execution, sequenced SSE |
| GET /api/v1/runs/{id} | Owner-scoped result and persisted events in sequence order |
| GET /api/v1/runs/{id}/graph | Executed plan snapshots and node traces from the run result |
| POST /api/v1/documents | Multipart `file`, UTF-8 text or PDF; 2 MB; PDF ≤30 pages |
| GET /api/v1/analytics/summary | Owner-scoped measured data, includes terminal failures |
| GET /api/v1/benchmarks | List published synthetic measurement artifact IDs/formats |
| GET /api/v1/benchmarks/{id}?format=json | Download allowlisted file; CSV also available for local-smoke-verified |

```json
{"text":"(12 + 8) * 3","mode":"BALANCED","budget_usd":0.05,"deadline_ms":10000,
 "max_nodes":8,"tools":["calculator","retrieve"],"document_ids":[],"allow_external":false}
```

Whitespace-only prompts and unknown request fields are rejected. Modes: FAST, BALANCED, QUALITY.
Maximum 16,000 characters and ten documents. Audio/image return explicit 422 unavailability.
Zero-cost local work is permitted under a zero-dollar ceiling. No feasible graph: 422 before
component execution. A run can complete, abstain, or fail.

**Predictions vs measurements.** `selection.candidates` contains expected quality, cost, latency
and rejection reasons; `accepted` means *feasible*, not necessarily chosen. `latency_basis`
records per-component priors, sample count, observed p90, and forecast used by the optimizer.
`traces` contain actual node timings, errors and charges. `reserved_cost_usd` is a conservative
run-wide forecast reservation, not a bill. Unknown actual charges are null. Summary returns
`known_provider_cost_usd`, `unknown_cost_runs`, and a total only if known. Latency aggregates
include measured terminal failures, not unfinished runs. `total_latency_ms` is through result
construction; the diagnostic wall clock also includes final persistence and HTTP handling.

**Evidence.** Cited excerpts include filename, document/chunk IDs, position and zero-based
Unicode character offsets within the stored chunk (end exclusive). The verifier re-reads that
owned chunk. `quality.calibrated=false`; the scalar is a coverage/validation score, not a
correctness probability. Escalations include from/to plan IDs, reason, scores and extra provider
charge when known; `improved` refers to score, not a ground-truth label.

**Streaming.** Each frame has `id`, `event`, and JSON `data`:
```json
{"run_id":"uuid","seq":1,"type":"run_started","data":{"execution_mode":"local-deterministic"}}
```
Event types: run_started, complexity_estimated, plan_generated, node_started, node_completed,
confidence_evaluated, escalation_triggered, answer_delta, run_completed, run_failed.
Node failures/cancellation have `status` and a sanitized `error_code`. answer_delta currently
contains one computed answer, not model-token streaming. If persistence or delivery fails
before a terminal event, the SSE bridge can send `run_failed` with `durability:"unknown"`:
consult run history; do not assume a DB commit. Terminal outcomes and journal terminal events
otherwise commit together. GET run replays persisted history. No Last-Event-ID resume yet.

Errors: 401 auth; 404 missing/unowned resources; 413 body limit; 422 schema/policy/modality;
429 process-local rate limit (`Retry-After`); 503 unavailable persistence or published artifact.
Feedback, benchmark execution, settings mutation and production RBAC endpoints are not implemented.

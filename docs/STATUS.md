# NeuroRoute v0.2 — delivery status

The project is a local inference workbench, not a complete multi-model platform. It has
five executable components: exact arithmetic, scoped chunk retrieval, passage reranking,
answer extraction, and evidence checking. None impersonates a language model.

## What changed
| Area | Implemented and tested |
|---|---|
| Routing | Up to six DAG candidates. FAST trades passage breadth for time; QUALITY can rerank up front. Permissions, context, mandatory grounding, depth, node count, cost and critical path are checked before execution. |
| Feedback | Per-owner p90 component timings from the last 32 terminal runs can change candidate ranking. Threshold: five successful timings of the current timing version. Preview, execution and replan expose/freeze the forecast snapshot. Disabled via `ROUTING_LATENCY_FEEDBACK=false`. Not a trained complexity or quality classifier. |
| Execution | One preflight, one wall deadline and one conservative reservation ledger per request. Rank once more only when another matching chunk was left unexamined, a deeper graph is feasible, and there has not been an escalation. |
| Evidence | Return an exact sentence/line excerpt, not the entire chunk. The verifier reads the identified, owner-filtered DB row and checks the quote at [start,end). Partial coverage, a question echo, or high risk cannot pass the local policy. A verified quote is **not** proof of semantic entailment. |
| Arithmetic | Exact rational arithmetic on bounded decimal literals. `(0.1 + 0.2) - 0.3` returns `0`; `1/3` returns `1/3`, not a rounded certainty. |
| Reliability | Terminal event and outcome commit together. Failed/cancelled component timings survive run failure. A producer error cannot leave SSE waiting indefinitely; a transport-only failure is explicitly marked as having unknown durability. Local rate-limiter memory is bounded. |
| Dashboard | Inspect earlier or escalated attempts, source spans, forecast samples and trace errors. Stream gaps/truncation and unavailable analytics are visible. Baseline Comparison reads published benchmark files through an authenticated read-only API. It cannot start benchmarks. |

## Measured comparison
[16 labeled diagnostic cases](../benchmarks/datasets/grounding-diagnostics.jsonl). The same
test client, FAST mode, cost ceiling, case order, document order and exact quote/source or
abstention criterion were used before and after the changes. Results include failures.
The separate [before](../benchmarks/reports/grounding-before.json) and
[after](../benchmarks/reports/grounding-after.json) artifacts include source/dataset digests,
row-level answers, latencies, attempts and environment.

| | Exact task passes | Escalated cases | Median / p95 wall time |
|---|---:|---:|---:|
| Earlier implementation | 6 / 16 | 5 | 111.5 / 223.6 ms |
| Revised implementation | 16 / 16 | 4 | 98.1 / 176.9 ms |

These development diagnostics were designed to exercise known failure modes. One run per
case is insufficient to infer latency significance or general QA accuracy. No monetary
savings are claimed. A separate [v0.2 local smoke comparison](../benchmarks/reports/local-smoke-v2.json)
ran both policies 90 times each: 77.47 ms mean for adaptive vs 106.27 ms for fixed, with
identical fixture success. Both used the same deterministic components; timing feedback was
frozen for this comparison. Historical v1 measurements remain unchanged.

## Verification boundary
**This revision:** 84 pytest cases against migrated temporary SQLite databases and HTTP
transports; 6 frontend SSE unit tests; a headless Edge replay of a synthetic run **actually
generated** by the in-process API, using the production JS bundle. The replay checks attempt
switching, source display and archived metrics; it is not live network E2E. Ruff, strict
mypy, Prettier, TypeScript and the Next production build were run. No new dependency or
database migration is required. No project servers, containers, or paid providers started.

**Previously verified (v0.1, not re-run on v0.2):** native Windows launcher, full Docker
build/Compose startup, PostgreSQL migrations/pgvector extension and two live browser E2E
tests. Re-run them when intentionally bringing the project up. CI is configured but not
verified on GitHub. Nothing was pushed.

## Remaining before challenge completion
- Priced live provider nodes, usage reconciliation, policy-controlled fallback and independent model verification.
- Trained complexity estimation, embedding/vector retrieval, stronger grounding evaluation and held-out calibration.
- Vision/audio adapters (both currently report unavailable).
- Official fixed-strong and static-small-first LLM baselines, diverse held-out dataset and benchmark execution API.
- Production identity/RBAC, distributed limits, isolated PDF parsing, retention, full normalized audit schema and telemetry export.

Use synthetic/non-sensitive documents for demos. Prompts, document text, quotes and audit
history are stored locally; there is no automatic retention job. Lexical matching can still
miss paraphrases or return a sentence with the right words but the wrong meaning.

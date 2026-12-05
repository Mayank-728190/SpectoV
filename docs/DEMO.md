# Four pathways to demonstrate
When you want to run the project, use `python start_all.py` from the root. On a stopped
machine the backend tests, benchmark runner and browser replay can run without the stack.

1. **Exact arithmetic.** Run `(0.1 + 0.2) - 0.3` without attachments. Inspect the
   calculator → answer → evidence trace and the exact result `0`.
2. **Escalation that changes the answer.** In FAST mode, attach
   [01-inventory.txt](../examples/badges/01-inventory.txt) first and then
   [02-policy.txt](../examples/badges/02-policy.txt). Ask `Ruby badge expiry month`.
   Both chunks contain the query terms, but only one has a supporting sentence.
   The cheap route checks the first chunk, fails its coverage check, then replans to
   retrieve up to eight matching chunks and rerank their passages. Inspect attempts 1 and 2
   and open the citation: **The ruby badge expiry month is October.**
3. **Deeper first pass.** Preview the same request in QUALITY mode. With cold-start priors
   and ordinary limits it selects the reranker immediately. Inspect candidate utilities
   and latency forecast sources. After five eligible timings, forecasts can use recent p90s.
4. **Stop instead of retrying.** Ask `rocket launch date` against those documents.
   There are no matching chunks, so more work cannot help the lexical search; it abstains
   without a second graph. Detach the documents and ask a general question: unsupported
   general-knowledge requests also abstain.

The Analytics tab contains owner-scoped recorded runs. Baseline Comparison is **separate**:
read-only, labeled measurements with raw downloads, not injected sample analytics.
A score increase after escalation is not necessarily an improvement in semantic correctness.
No quality score is calibrated; no live-model execution is demonstrated.

Failure checks via /docs: unsupported audio → 422; `1/0` → failed calculator and abstention;
1 ms deadline → no feasible plan; unknown document ID → 404; mandatory retrieval without
retrieve permission → 422. A zero provider-dollar ceiling still allows zero-charge local work.

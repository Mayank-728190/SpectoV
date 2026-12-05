# Dependency decisions
Direct Python versions were checked against PyPI metadata; Node package versions and engine
requirements were checked with npm view. Hash-pinned runtime and development locks are generated
using pip-tools; npm package-lock.json records frontend transitive integrity values.
Runtime uses Python 3.12 and Node 24 LTS in Docker. Local host Node 26 was also build-tested.

LiteLLM is **not installed**. Its official incident notice confirms compromised PyPI releases
1.82.7 and 1.82.8:
https://docs.litellm.ai/blog/security-update-march-2026
The MVP instead has a small OpenAI-compatible HTTP adapter behind ModelGateway.
Its tests use explicit transport fixtures; this is NOT verified live inference.
Model nodes are not exposed to the planner until price reservations and full gateway accounting
can enforce budget ceilings. Merely entering keys does not enable provider execution.

Checks: pip-audit --local --skip-editable and npm audit. No known advisories were reported at
the time of checks. This is not proof of safety, a code audit, or a container vulnerability scan.
Re-run audits before deployment; tags may move, container digests should be pinned for production.

Regenerate after reviewing version changes:
```sh
python -m piptools compile backend/pyproject.toml --all-build-deps --allow-unsafe --generate-hashes --strip-extras --no-emit-index-url --no-emit-trusted-host -o backend/requirements.lock
python -m piptools compile backend/pyproject.toml --extra dev --all-build-deps --allow-unsafe --generate-hashes --strip-extras --no-emit-index-url --no-emit-trusted-host -o backend/requirements-dev.lock
```

Redis has an optional Compose extras profile; it is not integrated into request handling.
pgvector extension is integration-tested but vector storage/search is not implemented.
sentence-transformers and scikit-learn are deferred to the trained estimator / vector RAG phase
rather than installing large unused packages. OTel API is transitive; tracing export and Prometheus
instrumentation are not configured.

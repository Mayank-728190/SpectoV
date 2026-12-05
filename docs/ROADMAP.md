# Phase checklist
## 1 Foundation
- [x] Pinned, audited dependencies + reproducible locks
- [x] FastAPI health/readiness, typed contracts, Alembic schema
- [x] Compose and cross-platform start_all, .env.example and ignored .env/.venv
## 2 Vertical slice
- [x] Actual calculator, local retrieval, answer extraction, evidence evaluation
- [x] Candidate enumeration, DAG validation, LangGraph execution, run persistence
- [x] API integration and failure tests
## 3 Routing
- [x] Utility scoring, budgets/deadlines, bounded escalation and traces
- [x] Per-owner timing forecasts and evidence-aware replanning under run-wide limits
- [ ] Trained estimator, embeddings, calibration, value-of-escalation learning
## 4 RAG / multimodal
- [x] Bounded text/PDF ingestion, user scoping
- [ ] pgvector + sentence-transformers retrieval and independent evaluation
- [ ] Live vision/audio availability adapters and integration tests
## 5 UI
- [x] Playground, actual graph inspector, live traces and measured analytics
- [x] Read-only measured benchmark comparison and attempt-by-attempt graph inspection
- [ ] Full settings, benchmark execution and role-protected administration
## 6 Evaluation
- [x] Reproducible local smoke dataset and JSON/CSV report
- [x] Labeled document passage/source/abstention diagnostic, before/after reports
- [ ] Comparable strong/static/adaptive live benchmarks, 250 labeled cases
- [ ] Repeated trials, calibration, overhead-inclusive cost per correct answer
## 7 Delivery
- [x] Tested setup instructions, architecture, demo, known limitations
- [x] Fresh Docker build, integration DB checks and UI production build
- [ ] OTel/Prometheus, Redis limits, retention, production auth and deployment review

Progress and exact checks are recorded in docs/STATUS.md. Unchecked work is not complete.

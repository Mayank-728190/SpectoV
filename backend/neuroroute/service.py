import asyncio
from dataclasses import dataclass
from time import perf_counter
from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session, sessionmaker

from neuroroute.analysis import BaselineEstimator, InputAnalyzer
from neuroroute.budget import RunBudget
from neuroroute.contracts import Analysis, Complexity, InferenceRequest, Selection
from neuroroute.db import Run
from neuroroute.evaluation import EscalationController, EvidenceEvaluator
from neuroroute.execution import Emit, GraphExecutor
from neuroroute.forecast import LatencyHistory
from neuroroute.journal import RunJournal
from neuroroute.planning import CandidatePlanner, PolicyError
from neuroroute.retrieval import LexicalRetriever


@dataclass(frozen=True)
class PreparedRun:
    id: str
    owner: str
    request: InferenceRequest
    analysis: Analysis
    complexity: Complexity
    selection: Selection
    budget: RunBudget
    started: float
    fixed: bool


def provider_total(traces: list[dict[str, Any]]) -> float | None:
    if any(t.get("cost_usd") is None for t in traces):
        return None
    return sum((float(t["cost_usd"]) for t in traces), 0.0)


class InferenceService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        planner: CandidatePlanner,
        *,
        use_latency_history: bool = True,
    ) -> None:
        self.sessions, self.planner = sessions, planner
        self.history = LatencyHistory(sessions, use_latency_history)
        self.retrieval = LexicalRetriever(sessions)
        self.executor = GraphExecutor(planner.validator, self.retrieval)

    def prepare(
        self, request: InferenceRequest, owner: str, forced: Selection | None = None
    ) -> PreparedRun:
        start = perf_counter()
        if request.modality != "text":
            raise PolicyError(f"{request.modality} adapter unavailable; nothing processed")
        self.retrieval.authorize(owner, request.document_ids)
        analysis = InputAnalyzer().analyze(request)
        complexity = BaselineEstimator().estimate(analysis)
        selection = forced or self.planner.plan(
            request,
            analysis,
            complexity,
            history=self.history.snapshot(owner, self.planner.registry),
        )
        if forced:
            self.planner.validator.validate(selection.selected, request)
        return PreparedRun(
            str(uuid4()),
            owner,
            request,
            analysis,
            complexity,
            selection,
            RunBudget(request.budget_usd, start + request.deadline_ms / 1000),
            start,
            fixed=forced is not None,
        )

    def preview(self, request: InferenceRequest, owner: str) -> Selection:
        return self.prepare(request, owner).selection

    async def run(
        self,
        request: InferenceRequest,
        owner: str,
        sink: Emit | None = None,
        forced: Selection | None = None,
    ) -> dict[str, Any]:
        return await self.run_prepared(self.prepare(request, owner, forced), sink)

    async def run_prepared(self, p: PreparedRun, sink: Emit | None = None) -> dict[str, Any]:
        journal = RunJournal(self.sessions, p.id, sink)
        selection = p.selection
        escalations: list[dict[str, Any]] = []
        plans: list[dict[str, Any]] = []
        stop_reason = "accepted"
        with self.sessions.begin() as session:
            session.add(Run(id=p.id, owner_id=p.owner, request=p.request.model_dump()))

        def metrics() -> dict[str, Any]:
            return {
                "run_id": p.id,
                "execution_mode": "local-deterministic",
                "total_latency_ms": (perf_counter() - p.started) * 1000,
                "plans": plans,
                "traces": journal.traces,
                "escalations": escalations,
                "selection": selection.model_dump(),
                "analysis": p.analysis.model_dump(),
                "complexity": p.complexity.model_dump(),
                "actual_cost_usd": provider_total(journal.traces),
                "reserved_cost_usd": p.budget.reserved_usd,
                "remaining_budget_usd": p.budget.remaining_usd,
                "cost_scope": "Provider charges only; local compute not priced",
            }

        try:
            await journal.emit("run_started", {"execution_mode": "local-deterministic"})
            await journal.emit("complexity_estimated", p.complexity.model_dump())
            while True:
                plan = selection.selected
                await journal.emit("plan_generated", selection.model_dump())
                plans.append(plan.model_dump())
                trace_start = len(journal.traces)
                output = await self.executor.execute(
                    plan, p.request, p.analysis, p.owner, journal.emit, p.budget
                )
                # A timed-out verifier is an abstention, never an unverified success.
                evaluation = output.evaluation or EvidenceEvaluator().evaluate(
                    output.model_copy(update={"abstained": True})
                )
                await journal.emit("confidence_evaluated", evaluation.model_dump())
                if escalations:
                    escalations[-1].update(
                        after_score=evaluation.score,
                        improved=evaluation.score > escalations[-1]["before_score"],
                        extra_cost_usd=provider_total(journal.traces[trace_start:]),
                    )
                decision = EscalationController().decide(
                    evaluation,
                    len(escalations),
                    p.budget.remaining_ms,
                    bool(p.request.document_ids),
                )
                if decision == "accept":
                    break
                if (
                    decision == "abstain"
                    or p.fixed
                    or any(n.component == "rerank" for n in plan.nodes)
                ):
                    stop_reason = "No further supported evidence path"
                    break
                try:
                    alternate = self.planner.plan(
                        p.budget.constraints(p.request),
                        p.analysis,
                        p.complexity,
                        require_rerank=True,
                        history=p.selection.latency_basis,
                    )
                except PolicyError:
                    stop_reason = "Deeper plan exceeds remaining limits or permissions"
                    break
                escalation = {
                    "attempt": len(escalations) + 1,
                    "action": decision,
                    "reason": "Partial or absent quote in top chunk; other matching chunks exist",
                    "from_plan_id": plan.id,
                    "to_plan_id": alternate.selected.id,
                    "before_score": evaluation.score,
                    "after_score": None,
                    "improved": None,
                    "extra_cost_usd": None,
                }
                escalations.append(escalation)
                await journal.emit("escalation_triggered", escalation.copy())
                selection = alternate

            result = {
                **metrics(),
                "status": "completed" if evaluation.accepted else "abstained",
                "answer": output.text
                if evaluation.accepted
                else "Abstained: the available evidence does not support a verified answer.",
                "citations": [c.model_dump() for c in output.evidence]
                if evaluation.accepted
                else [],
                "quality": evaluation.model_dump(),
                "stop_reason": stop_reason,
            }
            await journal.emit("answer_delta", {"text": result["answer"]})
            await journal.emit("run_completed", result)
            return result
        except (Exception, asyncio.CancelledError) as exc:
            if journal.terminal:
                raise  # Delivery failure cannot rewrite an already-committed outcome.
            cancelled = isinstance(exc, asyncio.CancelledError)
            reason = (
                "cancelled"
                if cancelled
                else "deadline"
                if isinstance(exc, TimeoutError)
                else "policy"
                if isinstance(exc, PolicyError)
                else "execution_failure"
            )
            failed = {
                **metrics(),
                "status": "failed",
                "error": reason,
                "answer": "Execution stopped safely.",
            }
            await journal.emit("run_failed", failed, deliver=not cancelled)
            if cancelled:
                raise
            return failed

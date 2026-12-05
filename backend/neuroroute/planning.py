"""Bounded, deterministic search over local DAGs. All forecasts are heuristic priors."""

from graphlib import CycleError, TopologicalSorter
from itertools import product
from uuid import uuid4

from neuroroute.contracts import (
    Analysis,
    Candidate,
    Complexity,
    ComponentSpec,
    InferenceRequest,
    LatencyEstimate,
    Plan,
    PlanNode,
    Selection,
)


class PolicyError(ValueError):
    pass


def default_registry() -> dict[str, ComponentSpec]:
    return {
        s.id: s
        for s in (
            ComponentSpec(id="calculator", capabilities=["calculate"], predicted_quality=0.99),
            ComponentSpec(
                id="retrieve",
                capabilities=["retrieve"],
                predicted_latency_ms=8,
                predicted_quality=0.72,
            ),
            ComponentSpec(
                id="rerank",
                capabilities=["passage_ranking"],
                requires=["retrieve"],
                accepts=["retrieve"],
                predicted_latency_ms=7,
                predicted_quality=0.08,
            ),
            ComponentSpec(
                id="answer",
                capabilities=["answer"],
                accepts=["calculator", "retrieve", "rerank"],
                predicted_quality=0.18,
            ),
            ComponentSpec(
                id="evidence",
                capabilities=["validate"],
                requires=["answer"],
                accepts=["answer"],
                predicted_latency_ms=2,
                predicted_quality=0.05,
            ),
        )
    }


def critical_path(
    nodes: list[PlanNode],
    registry: dict[str, ComponentSpec],
    history: dict[str, LatencyEstimate] | None = None,
) -> float:
    by_id = {n.id: n for n in nodes}
    try:
        order = TopologicalSorter({n.id: n.depends_on for n in nodes}).static_order()
        finish: dict[str, float] = {}
        for node_id in order:
            node = by_id[node_id]
            duration = (
                history[node.component].estimated_ms
                if history and node.component in history
                else registry[node.component].predicted_latency_ms
            )
            finish[node_id] = duration + max((finish[dep] for dep in node.depends_on), default=0.0)
    except CycleError as exc:
        raise PolicyError("Cycle rejected") from exc
    return max(finish.values(), default=0)


class GraphValidator:
    def __init__(self, registry: dict[str, ComponentSpec]) -> None:
        self.registry = registry

    def validate(self, plan: Plan, request: InferenceRequest) -> None:
        nodes = {n.id: n for n in plan.nodes}
        if not nodes or len(nodes) != len(plan.nodes) or len(nodes) > request.max_nodes:
            raise PolicyError("Invalid node count or duplicate IDs")
        components = {n.component for n in plan.nodes}
        if len(components) != len(plan.nodes):
            raise PolicyError("Each component may appear only once per attempt")
        if request.modality != "text":
            raise PolicyError(f"{request.modality} adapter unavailable; nothing processed")
        for node in plan.nodes:
            spec = self.registry.get(node.component)
            if spec is None or not spec.available:
                raise PolicyError("Unavailable component")
            if (len(request.text) + 3) // 4 > spec.max_context_tokens:
                raise PolicyError("Component context window exceeded")
            if spec.external and not request.allow_external:
                raise PolicyError("External data transfer forbidden")
            if node.component in ("calculator", "retrieve") and node.component not in request.tools:
                raise PolicyError("Tool permission denied")
            if any(dep not in nodes for dep in node.depends_on):
                raise PolicyError("Unknown dependency")
            if len(set(node.depends_on)) != len(node.depends_on):
                raise PolicyError("Duplicate input")
            if node.retrieval_limit is not None and node.component != "retrieve":
                raise PolicyError("Retrieval limit on a non-retrieval node")

        latency = critical_path(plan.nodes, self.registry)
        depths: dict[str, int] = {}
        for name in TopologicalSorter({n.id: n.depends_on for n in plan.nodes}).static_order():
            node = nodes[name]
            spec = self.registry[node.component]
            upstream = {nodes[dep].component for dep in node.depends_on}
            if not set(spec.requires) <= upstream <= set(spec.accepts):
                raise PolicyError("Invalid upstream contract")
            if node.component == "answer" and {"retrieve", "rerank"} <= upstream:
                raise PolicyError("Answer requires exactly one source of passages")
            depths[name] = 1 + max((depths[d] for d in node.depends_on), default=0)
        if max(depths.values()) > 6:
            raise PolicyError("Maximum graph depth exceeded")
        terminals = set(nodes) - {dep for n in plan.nodes for dep in n.depends_on}
        if len(terminals) != 1 or nodes[next(iter(terminals))].component != "evidence":
            raise PolicyError("Graph requires one evidence terminal / abstention path")
        # In an acyclic graph every node reaches a sink. A single sink plus the strict
        # input contracts guarantee that private retrieval feeds answer, then verifier.
        if request.document_ids and "retrieve" not in components:
            raise PolicyError("Mandatory private grounding absent")
        costs = [self.registry[n.component].predicted_cost_usd for n in plan.nodes]
        if plan.predicted_cost_usd is None or any(c is None for c in costs):
            raise PolicyError("Unknown price cannot enforce monetary budget")
        if sum(c or 0 for c in costs) > request.budget_usd:
            raise PolicyError("Registry cost exceeds budget")
        if plan.predicted_cost_usd > request.budget_usd:
            raise PolicyError("Predicted cost exceeds budget")
        if max(latency, plan.predicted_latency_ms) > request.deadline_ms:
            raise PolicyError("Predicted latency exceeds deadline")


def shape(calculation: bool, limit: int) -> list[PlanNode]:
    nodes: list[PlanNode] = []
    parents: list[str] = []
    if calculation:
        nodes.append(PlanNode(id="calculate", component="calculator"))
        parents.append("calculate")
    if limit:
        nodes.append(PlanNode(id="retrieve", component="retrieve", retrieval_limit=limit))
        if limit > 1:
            nodes.append(PlanNode(id="rerank", component="rerank", depends_on=["retrieve"]))
        parents.append(nodes[-1].id)
    return [
        *nodes,
        PlanNode(id="answer", component="answer", depends_on=parents),
        PlanNode(id="evaluate", component="evidence", depends_on=["answer"]),
    ]


class CandidatePlanner:
    def __init__(self, registry: dict[str, ComponentSpec]) -> None:
        self.registry = registry
        self.validator = GraphValidator(registry)

    def plan(
        self,
        request: InferenceRequest,
        analysis: Analysis,
        complexity: Complexity,
        *,
        require_rerank: bool = False,
        history: dict[str, LatencyEstimate] | None = None,
    ) -> Selection:
        candidates: list[Candidate] = []
        cost_weight, latency_weight = {
            "FAST": (0.10, 0.65),
            "BALANCED": (0.3, 0.32),
            "QUALITY": (0.05, 0.04),
        }[request.mode]
        # A 20 ms local work scale distinguishes costs even with a generous wall
        # deadline. Constraints still use the real remaining deadline and budget.
        latency_scale = min(20, request.deadline_ms)
        for calc, limit in product((False, True), (0, 1, 8) if request.document_ids else (0, 1)):
            nodes = shape(calc, limit)
            specs = [self.registry.get(n.component) for n in nodes]
            known = all(s is not None and s.predicted_cost_usd is not None for s in specs)
            cost = sum(s.predicted_cost_usd or 0 for s in specs if s) if known else None
            latency = critical_path(nodes, self.registry, history) if all(specs) else 0.0
            quality = self.forecast(analysis, complexity, calc, limit)
            plan = Plan(
                id=str(uuid4()),
                nodes=nodes,
                predicted_quality=quality,
                predicted_latency_ms=latency,
                predicted_cost_usd=cost,
                utility=(
                    quality
                    - cost_weight * (cost or 0) / max(request.budget_usd, 1e-9)
                    - latency_weight * latency / latency_scale
                ),
            )
            try:
                self.validator.validate(plan, request)
                if calc and not analysis.expression:
                    raise PolicyError("No arithmetic input")
                if limit and not request.document_ids:
                    raise PolicyError("No authorized document inputs")
                if require_rerank and limit <= 1:
                    raise PolicyError("Replan must inspect additional passages")
                reason = "Feasible; ranked by heuristic quality minus resource penalties"
                valid = True
            except PolicyError as exc:
                reason, valid = str(exc), False
            candidates.append(Candidate(plan=plan, accepted=valid, reason=reason))
        feasible = [c.plan for c in candidates if c.accepted]
        if not feasible:
            raise PolicyError("No feasible plan under capabilities, permissions and budget")
        selected = max(feasible, key=lambda p: (p.utility, -len(p.nodes)))
        selected.rationale = (
            f"{request.mode}: best utility {selected.utility:.3f} of {len(feasible)} feasible "
            f"plans (quality {selected.predicted_quality:.3f}, critical path "
            f"{selected.predicted_latency_ms:g} ms, complexity {complexity.level}). "
            "Predictions are heuristic."
        )
        for candidate in candidates:
            if candidate.accepted and candidate.plan.id != selected.id:
                candidate.reason = f"Feasible alternative, utility {candidate.plan.utility:.3f}"
        return Selection(selected=selected, candidates=candidates, latency_basis=history or {})

    def forecast(self, analysis: Analysis, complexity: Complexity, calc: bool, limit: int) -> float:
        def prior(component: str) -> float:
            spec = self.registry.get(component)
            return spec.predicted_quality * spec.reliability if spec else 0.0

        if analysis.retrieval_required:
            # Calculator output alone never satisfies mandatory document grounding.
            quality = prior("retrieve") if limit else 0
            if limit > 1:
                quality += prior("rerank") * (0.75 + complexity.raw_score)
        elif calc and analysis.expression:
            quality = prior("calculator")
        else:
            quality = prior("answer")
        return min(1.0, quality) * (0.65 if analysis.risk == "high" else 1)

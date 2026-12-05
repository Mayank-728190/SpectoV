import asyncio
import operator
from collections.abc import Awaitable, Callable
from time import perf_counter
from typing import Annotated, Any, TypedDict

from langchain_core.runnables import RunnableLambda
from langgraph.graph import END, START, StateGraph

from neuroroute.budget import RunBudget
from neuroroute.contracts import Analysis, ComponentOutput, InferenceRequest, Plan, PlanNode
from neuroroute.evaluation import EvidenceEvaluator
from neuroroute.forecast import TIMING_VERSION
from neuroroute.grounding import extract
from neuroroute.planning import GraphValidator
from neuroroute.retrieval import LexicalRetriever
from neuroroute.tools import calculate

Emit = Callable[[str, dict[str, Any]], Awaitable[None]]


class ExecutionState(TypedDict):
    outputs: Annotated[dict[str, ComponentOutput], operator.or_]


class GraphExecutor:
    def __init__(self, validator: GraphValidator, retrieval: LexicalRetriever) -> None:
        self.validator = validator
        self.retrieval = retrieval

    async def execute(
        self,
        plan: Plan,
        request: InferenceRequest,
        analysis: Analysis,
        owner: str,
        emit: Emit,
        budget: RunBudget,
    ) -> ComponentOutput:
        self.validator.validate(plan, budget.constraints(request))
        graph = StateGraph(ExecutionState)

        def make_node(node: PlanNode) -> Callable[[ExecutionState], Awaitable[dict[str, Any]]]:
            async def run(state: ExecutionState) -> dict[str, Any]:
                spec = self.validator.registry[node.component]
                budget.reserve(spec.predicted_cost_usd)
                identity = {"node_id": node.id, "component": node.component, "plan_id": plan.id}
                await emit("node_started", identity)
                started = perf_counter()
                output = ComponentOutput(abstained=True, signals={"component_error": 1})
                status = "failed"
                error: str | None = None
                try:
                    upstream = [state["outputs"][dep] for dep in node.depends_on]
                    output = await asyncio.wait_for(
                        self.component(
                            node.component,
                            request,
                            analysis,
                            owner,
                            upstream,
                            node.retrieval_limit or 1,
                        ),
                        timeout=min(budget.remaining_ms, spec.timeout_ms) / 1000,
                    )
                    status = "completed"
                except asyncio.CancelledError:
                    status, error = "cancelled", "cancelled"
                    raise
                except TimeoutError:
                    error = "timeout"
                except (ValueError, SyntaxError, ArithmeticError):
                    error = "invalid_component_input"
                except Exception:
                    error = "component_failure"
                    raise
                finally:
                    await emit(
                        "node_completed",
                        {
                            **identity,
                            "status": status,
                            "timing_version": TIMING_VERSION,
                            "error_code": error,
                            "latency_ms": 1000 * (perf_counter() - started),
                            "cost_usd": output.cost_usd,
                            "cost_kind": output.cost_kind,
                            "provider": output.provider,
                            "model_id": output.model_id,
                            "input_tokens": output.input_tokens,
                            "output_tokens": output.output_tokens,
                        },
                    )
                return {"outputs": {node.id: output}}

            return run

        for node in plan.nodes:
            graph.add_node(node.id, RunnableLambda(make_node(node)))
        for node in plan.nodes:
            if node.depends_on:
                graph.add_edge(node.depends_on, node.id)
            else:
                graph.add_edge(START, node.id)
        terminal = next(n.id for n in plan.nodes if n.component == "evidence")
        graph.add_edge(terminal, END)
        compiled = graph.compile()
        state = await asyncio.wait_for(
            compiled.ainvoke({"outputs": {}}), timeout=budget.remaining_ms / 1000
        )
        output: ComponentOutput = state["outputs"][terminal]
        return output

    async def component(
        self,
        component: str,
        request: InferenceRequest,
        analysis: Analysis,
        owner: str,
        upstream: list[ComponentOutput],
        limit: int,
    ) -> ComponentOutput:
        if component == "calculator":
            if analysis.expression is None:
                raise ValueError("No arithmetic expression")
            return ComponentOutput(
                text=calculate(analysis.expression), signals={"deterministic": 1}
            )
        if component == "retrieve":
            search = await asyncio.to_thread(
                self.retrieval.search, owner, request.document_ids, request.text, limit
            )
            return ComponentOutput(hits=search.hits, signals={"more_hits": float(search.has_more)})
        if component == "rerank":
            return extract(
                request.text, upstream[0].hits, bool(upstream[0].signals.get("more_hits"))
            )
        if component == "answer":
            for result in upstream:
                if not request.document_ids and result.signals.get("deterministic"):
                    return result
                if result.evidence:
                    return result
                if result.hits:
                    # Cheap candidate: inspect the first retrieved chunk only. The
                    # reranked candidate instead globally compares quotes across top-k.
                    return extract(request.text, result.hits[:1], bool(result.signals["more_hits"]))
            return ComponentOutput(
                abstained=True,
                signals={
                    "more_hits": max((r.signals.get("more_hits", 0) for r in upstream), default=0)
                },
            )
        if component == "evidence":
            answer = upstream[0]
            verified = False
            if len(answer.evidence) == 1:
                verified = await asyncio.to_thread(
                    self.retrieval.verify_quote, owner, request.document_ids, answer.evidence[0]
                )
            evaluation = EvidenceEvaluator().evaluate(
                answer, analysis.risk == "high", citation_verified=verified
            )
            return answer.model_copy(update={"evaluation": evaluation})
        raise ValueError("Unregistered component")

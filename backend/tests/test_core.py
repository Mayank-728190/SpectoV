import pytest

from neuroroute.analysis import BaselineEstimator, InputAnalyzer
from neuroroute.contracts import ComponentOutput, InferenceRequest
from neuroroute.evaluation import EscalationController, EvidenceEvaluator
from neuroroute.planning import CandidatePlanner, PolicyError, default_registry
from neuroroute.tools import calculate


def selection(text="2 + 3", **kwargs):
    request = InferenceRequest(text=text, **kwargs)
    analysis = InputAnalyzer().analyze(request)
    planner = CandidatePlanner(default_registry())
    return planner, request, planner.plan(request, analysis, BaselineEstimator().estimate(analysis))


@pytest.mark.parametrize(
    ("expression", "answer"),
    [
        ("2+3*4", "14"),
        ("(2+3)*4", "20"),
        ("-3+5", "2"),
        ("10%3", "1"),
        ("12/4", "3"),
    ],
)
def test_calculator(expression, answer):
    assert calculate(expression) == answer


@pytest.mark.parametrize(
    "expression",
    [
        "__import__('os').system('whoami')",
        "2**100",
        "1/0",
        "True+1",
        "[1,2]",
        "1e999",
        "9" * 300,
        "+".join(["1"] * 100),
    ],
)
def test_calculator_rejects(expression):
    with pytest.raises((ValueError, SyntaxError, ArithmeticError)):
        calculate(expression)


def test_estimator_not_length_only():
    analyzer = InputAnalyzer()
    estimator = BaselineEstimator()
    normal = estimator.estimate(analyzer.analyze(InferenceRequest(text="describe normal weather")))
    risky = estimator.estimate(analyzer.analyze(InferenceRequest(text="medical diagnosis")))
    assert risky.raw_score > normal.raw_score
    assert not risky.calibrated


def test_candidates_and_dynamic_paths():
    _, _, arithmetic = selection()
    _, _, general = selection("Tell me about stars")
    assert len(arithmetic.candidates) == 4
    assert "calculator" in [n.component for n in arithmetic.selected.nodes]
    assert "calculator" not in [n.component for n in general.selected.nodes]
    assert arithmetic.selected.predicted_cost_usd == 0
    assert arithmetic.selected.rationale


@pytest.mark.parametrize(
    "mutation", ["cycle", "missing", "duplicate", "terminal", "cost", "unknown_cost"]
)
def test_invalid_plan(mutation):
    planner, request, result = selection()
    plan = result.selected.model_copy(deep=True)
    if mutation == "cycle":
        plan.nodes[0].depends_on = ["evaluate"]
    elif mutation == "missing":
        plan.nodes[0].depends_on = ["missing"]
    elif mutation == "duplicate":
        plan.nodes.append(plan.nodes[0])
    elif mutation == "terminal":
        plan.nodes = plan.nodes[:-1]
    elif mutation == "cost":
        plan.predicted_cost_usd = 100
    else:
        plan.predicted_cost_usd = None
    with pytest.raises(PolicyError):
        planner.validator.validate(plan, request)


def test_permissions_grounding_and_deadline():
    _, _, result = selection(tools=[])
    assert "calculator" not in [n.component for n in result.selected.nodes]
    with pytest.raises(PolicyError):
        selection(document_ids=["private"], tools=[])
    with pytest.raises(PolicyError):
        selection(deadline_ms=1)


def test_parallel_dependency_plan():
    planner, request, result = selection(document_ids=["authorized"])
    parallel = next(
        c.plan for c in result.candidates if any(len(n.depends_on) == 2 for n in c.plan.nodes)
    )
    planner.validator.validate(parallel, request)
    assert len(parallel.nodes[2].depends_on) == 2


def test_evaluation_and_escalation_limits():
    evaluator = EvidenceEvaluator()
    exact = evaluator.evaluate(ComponentOutput(text="4", signals={"deterministic": 1}))
    weak = evaluator.evaluate(ComponentOutput(text="guess", signals={"more_hits": 1}))
    assert exact.accepted and not exact.calibrated
    assert not weak.accepted
    controller = EscalationController()
    assert controller.decide(exact, 0, 100, True) == "accept"
    assert controller.decide(weak, 0, 100, True) == "rerank_passages"
    assert controller.decide(weak, 1, 100, True) == "abstain"
    assert controller.decide(weak, 0, 0, True) == "abstain"


def test_invalid_citation():
    output = ComponentOutput(
        text="invented",
        evidence=[
            {
                "chunk_id": "x",
                "text": "real",
                "start": 0,
                "end": 4,
                "document_id": "doc",
                "filename": "f",
                "position": 0,
            }
        ],
        signals={"coverage": 1},
    )
    assert not EvidenceEvaluator().evaluate(output).accepted

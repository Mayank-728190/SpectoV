from time import perf_counter

import pytest

from neuroroute.budget import RunBudget
from neuroroute.contracts import Citation, InferenceRequest
from neuroroute.grounding import spans, tokens
from neuroroute.planning import PolicyError
from neuroroute.tools import calculate

QUERY = "Ruby badge expiry month"
DISTRACTOR = "Ruby paint is available. The badge rack is full. Expiry month for the pass is June."
SOURCE = "The ruby badge expiry month is October."


def upload(client, name, content):
    response = client.post(
        "/api/v1/documents", files={"file": (name, content.encode(), "text/plain")}
    )
    response.raise_for_status()
    return response.json()["document_id"]


def request_for(client, **kwargs):
    return {
        "text": QUERY,
        "mode": "FAST",
        "document_ids": [
            upload(client, "inventory.txt", DISTRACTOR),
            upload(client, "badges.txt", SOURCE),
        ],
        **kwargs,
    }


def test_modes_trade_quality_for_work(client):
    payload = request_for(client)

    def preview(mode):
        return client.post("/api/v1/plans/preview", json={**payload, "mode": mode}).json()

    fast, quality = preview("FAST"), preview("QUALITY")
    cheap, deep = fast["selected"], quality["selected"]
    assert cheap["predicted_latency_ms"] < deep["predicted_latency_ms"]
    assert cheap["predicted_quality"] < deep["predicted_quality"]
    assert [n["component"] for n in cheap["nodes"]] == ["retrieve", "answer", "evidence"]
    assert [n["component"] for n in deep["nodes"]] == ["retrieve", "rerank", "answer", "evidence"]
    assert len([c for c in quality["candidates"] if c["accepted"]]) >= 2


def test_new_evidence_can_recover_in_one_escalation(client):
    payload = request_for(client)
    result = client.post("/api/v1/inference", json=payload).json()
    assert result["answer"] == SOURCE and result["status"] == "completed"
    first, second = result["plans"]
    assert first["nodes"][0]["retrieval_limit"] == 1 and second["nodes"][0]["retrieval_limit"] == 8
    (transition,) = result["escalations"]
    assert transition["from_plan_id"] == first["id"] and transition["to_plan_id"] == second["id"]
    assert transition["improved"] and transition["after_score"] > transition["before_score"]
    assert transition["extra_cost_usd"] == 0
    (citation,) = result["citations"]
    assert (
        citation["document_id"] == payload["document_ids"][1]
        and citation["filename"] == "badges.txt"
    )
    assert SOURCE[citation["start"] : citation["end"]] == citation["text"]
    assert result["quality"]["signals"]["citation_validity"] == 1
    assert sum(t["component"] == "rerank" for t in result["traces"]) == 1


@pytest.mark.parametrize(
    ("kwargs", "expected_attempts"),
    [
        ({"mode": "QUALITY"}, 1),
        ({"max_nodes": 3}, 1),
    ],
)
def test_rerank_is_neither_redundant_nor_unbounded(client, kwargs, expected_attempts):
    payload = request_for(client, **kwargs)
    result = client.post("/api/v1/inference", json=payload).json()
    assert len(result["plans"]) == expected_attempts
    assert result["status"] == ("abstained" if "max_nodes" in kwargs else "completed")
    assert not result["escalations"]


def test_run_budget_is_shared_across_graphs(client, app):
    # Test-only positive cost forecast on a real local operation; not a measured charge.
    app.state.service.planner.registry["retrieve"].predicted_cost_usd = 0.02
    result = client.post("/api/v1/inference", json=request_for(client, budget_usd=0.03)).json()
    assert result["status"] == "abstained" and not result["escalations"]
    assert result["remaining_budget_usd"] == pytest.approx(0.01)
    assert result["reserved_cost_usd"] == 0.02
    assert result["actual_cost_usd"] == 0


def test_grounded_answer_requires_real_db_span(client, app, monkeypatch):
    doc_id = upload(client, "é.txt", "A map. Café entrée is open.")
    retriever = app.state.service.retrieval
    payload = {"text": "café entrée", "document_ids": [doc_id]}
    result = client.post("/api/v1/inference", json=payload).json()
    citation = Citation.model_validate(result["citations"][0])
    owner = "local-development-user"
    assert citation.start == 7 and retriever.verify_quote(owner, [doc_id], citation)
    assert not retriever.verify_quote("somebody-else", [doc_id], citation)
    assert not retriever.verify_quote(owner, [], citation)
    assert not retriever.verify_quote(
        owner, [doc_id], citation.model_copy(update={"text": "invented"})
    )
    assert not retriever.verify_quote(owner, [doc_id], citation.model_copy(update={"end": 10000}))
    monkeypatch.setattr(retriever, "verify_quote", lambda *args: False)
    result = client.post("/api/v1/inference", json=payload).json()
    assert result["status"] == "abstained" and not result["citations"]


def test_reject_terms_scattered_across_sentences(client):
    doc_id = upload(client, "guide.txt", DISTRACTOR)
    result = client.post("/api/v1/inference", json={"text": QUERY, "document_ids": [doc_id]}).json()
    assert result["status"] == "abstained" and not result["escalations"]
    assert result["quality"]["signals"]["coverage"] < 1


@pytest.mark.parametrize("text", ["", " \t", "???", "1.25 liters.\nNext line!  What now?"])
def test_spans_are_exact_substrings(text):
    pieces = [text[a:b] for a, b in spans(text)]
    if text.startswith("1.25"):
        assert pieces == ["1.25 liters.", "Next line!", "What now?"]
    assert all(piece == piece.strip() and piece for piece in pieces)
    assert tokens("the café is not open") == ["café", "not", "open"]


@pytest.mark.parametrize(
    ("expr", "expected"),
    [
        ("(0.1 + 0.2) - 0.3", "0"),
        ("1/3", "1/3"),
        ("(1/3)*3", "1"),
        ("-1/8", "-0.125"),
        ("2.50*0.04", "0.1"),
        ("999999999999999 + .1", "999999999999999.1"),
    ],
)
def test_exact_arithmetic(expr, expected):
    assert calculate(expr) == expected


def test_remaining_ledger_and_unknown_price():
    ledger = RunBudget(0.02, perf_counter() + 10)
    for cost in [None, -0.01, 0.1]:
        with pytest.raises(PolicyError):
            ledger.reserve(cost)
    ledger.reserve(0.02)
    assert ledger.constraints(InferenceRequest(text="1+2")).budget_usd == 0
    with pytest.raises(PolicyError):
        ledger.reserve(0.01)

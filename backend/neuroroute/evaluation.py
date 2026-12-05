from typing import Literal

from neuroroute.contracts import ComponentOutput, QualityEvaluation


class EvidenceEvaluator:
    def evaluate(
        self, output: ComponentOutput, high_risk: bool = False, *, citation_verified: bool = False
    ) -> QualityEvaluation:
        deterministic = bool(output.signals.get("deterministic")) and not output.abstained
        coverage = min(1.0, max(0.0, output.signals.get("coverage", 0)))
        valid = (
            citation_verified
            and len(output.evidence) == 1
            and output.text == output.evidence[0].text
        )
        score = 1.0 if deterministic else 0.8 * coverage * valid
        if high_risk:
            score *= 0.6
        if output.abstained:
            score = 0
        return QualityEvaluation(
            score=score,
            signals={
                "deterministic": float(deterministic),
                "coverage": coverage,
                "citation_validity": float(valid),
                "high_risk_penalty": float(high_risk),
                "more_hits": output.signals.get("more_hits", 0),
            },
            # Partial lexical matches and high-impact advice cannot pass this local policy.
            accepted=not high_risk
            and not output.abstained
            and (deterministic or (valid and coverage == 1.0)),
        )


class EscalationController:
    def decide(
        self, evaluation: QualityEvaluation, attempts: int, remaining_ms: float, has_documents: bool
    ) -> Literal["accept", "rerank_passages", "abstain"]:
        if evaluation.accepted:
            return "accept"
        if (
            has_documents
            and attempts < 1
            and remaining_ms > 0
            and evaluation.signals.get("more_hits")
            and not evaluation.signals.get("high_risk_penalty")
        ):
            return "rerank_passages"
        return "abstain"

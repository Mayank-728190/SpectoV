import re

from neuroroute.contracts import Analysis, Complexity, InferenceRequest


class InputAnalyzer:
    def analyze(self, request: InferenceRequest) -> Analysis:
        text = request.text.strip()
        expression = re.sub(r"^(calculate|compute|what is)\s+", "", text, flags=re.I).rstrip(" ?=")
        arithmetic = bool(re.fullmatch(r"[\d\s.+*/()%\-]+", expression)) and bool(
            re.search(r"[+*/%\-]", expression) and re.search(r"[0-9]", expression)
        )
        risk = bool(re.search(r"\b(medical|diagnosis|suicide|legal|invest|dosage)\b", text, re.I))
        capabilities = []
        if arithmetic:
            capabilities.append("calculate")
        if request.document_ids:
            capabilities.append("retrieve")
        return Analysis(
            category="arithmetic"
            if arithmetic
            else "document"
            if request.document_ids
            else "general",
            modality=request.modality,
            characters=len(text),
            estimated_tokens=(len(text) + 3) // 4,
            expression=expression if arithmetic else None,
            retrieval_required=bool(request.document_ids),
            document_count=len(set(request.document_ids)),
            ambiguous=len(text.split()) < 3 and not arithmetic,
            risk="high" if risk else "normal",
            capabilities=capabilities,
        )


class BaselineEstimator:
    def estimate(self, analysis: Analysis) -> Complexity:
        indicators = {
            "document grounding": 0.3 if analysis.retrieval_required else 0,
            "additional sources": min(0.3, max(0, analysis.document_count - 1) * 0.1),
            "arithmetic structure": min(
                0.4, len(re.findall(r"[+*/%()-]", analysis.expression or "")) * 0.06
            ),
            "high impact domain": 0.4 if analysis.risk == "high" else 0,
            "missing context": 0.25 if analysis.ambiguous else 0,
            "context demand": min(0.2, analysis.estimated_tokens / 8000),
        }
        score = min(1.0, sum(indicators.values()))
        return Complexity(
            level="high" if score >= 0.6 else "medium" if score >= 0.25 else "low",
            raw_score=score,
            classification_score=None,  # This rule baseline has no learned confidence.
            token_demand=analysis.estimated_tokens + 256,
            reasons=[key for key, value in indicators.items() if value] or ["simple text"],
        )

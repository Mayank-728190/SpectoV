"""Shared typed service boundaries. Scores are not probabilities of correctness."""

from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field


def default_tools() -> list[Literal["calculator", "retrieve"]]:
    return ["calculator", "retrieve"]


class InferenceRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid", allow_inf_nan=False)
    text: str = Field(min_length=1, max_length=16000)
    mode: Literal["FAST", "BALANCED", "QUALITY"] = "BALANCED"
    document_ids: list[str] = Field(default_factory=list, max_length=10)
    modality: Literal["text", "image", "audio"] = "text"
    budget_usd: float = Field(default=0.05, ge=0, le=10)
    deadline_ms: int = Field(default=10000, ge=1, le=120000)
    max_nodes: int = Field(default=8, ge=1, le=16)
    allow_external: bool = False
    tools: list[Literal["calculator", "retrieve"]] = Field(default_factory=default_tools)


class Analysis(BaseModel):
    category: str
    modality: str
    characters: int
    estimated_tokens: int
    expression: str | None = None
    retrieval_required: bool = False
    document_count: int = 0
    ambiguous: bool = False
    risk: Literal["normal", "high"] = "normal"
    capabilities: list[str] = Field(default_factory=list)


class Complexity(BaseModel):
    level: Literal["low", "medium", "high"]
    raw_score: float
    classification_score: float | None = None
    calibrated: bool = False
    token_demand: int
    reasons: list[str]
    version: str = "transparent-baseline-v2"


class ComponentSpec(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False, validate_assignment=True)
    id: str
    capabilities: list[str]
    input_schema: str = "Context+UpstreamOutputs"
    output_schema: str = "ComponentOutput"
    requires: list[str] = Field(default_factory=list)
    accepts: list[str] = Field(default_factory=list)
    predicted_cost_usd: float | None = Field(default=0, ge=0)
    predicted_latency_ms: float = Field(default=1, ge=0)
    predicted_quality: float = Field(default=0.5, ge=0, le=1)
    reliability: float = Field(default=1, ge=0, le=1)
    external: bool = False
    available: bool = True
    max_context_tokens: int = 8000
    timeout_ms: int = 3000
    retries: int = 0


class PlanNode(BaseModel):
    id: str
    component: str
    depends_on: list[str] = Field(default_factory=list)
    retrieval_limit: int | None = Field(default=None, ge=1, le=8)


class Plan(BaseModel):
    id: str
    nodes: list[PlanNode]
    predicted_quality: float
    predicted_cost_usd: float | None
    predicted_latency_ms: float
    utility: float = 0
    rationale: str = ""
    policy_version: str = "evidence-routing-v2"


class Candidate(BaseModel):
    plan: Plan
    accepted: bool
    reason: str


class LatencyEstimate(BaseModel):
    prior_ms: float
    samples: int
    observed_p90_ms: float | None
    estimated_ms: float
    basis: Literal["prior", "recent_p90"]


class Selection(BaseModel):
    selected: Plan
    candidates: list[Candidate]
    latency_basis: dict[str, LatencyEstimate] = Field(default_factory=dict)


class ChunkHit(BaseModel):
    document_id: str
    chunk_id: str
    filename: str
    position: int
    text: str
    coverage: float


class SearchResult(BaseModel):
    hits: list[ChunkHit]
    has_more: bool


class Citation(BaseModel):
    """Offsets are Unicode character indices in the stored chunk, end exclusive."""

    document_id: str
    chunk_id: str
    filename: str
    position: int
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    text: str = Field(min_length=1)


class ComponentOutput(BaseModel):
    text: str = ""
    hits: list[ChunkHit] = Field(default_factory=list)
    evidence: list[Citation] = Field(default_factory=list)
    evaluation: "QualityEvaluation | None" = None
    signals: dict[str, float] = Field(default_factory=dict)
    abstained: bool = False
    provider: str = "local-deterministic"
    model_id: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = 0
    cost_kind: str = "no-provider-charge"


class QualityEvaluation(BaseModel):
    score: float
    calibrated: bool = False
    label: str = "Uncalibrated quality score; not probability of correctness"
    signals: dict[str, float]
    accepted: bool
    version: str = "verified-span-v2"


class ModelResponse(BaseModel):
    text: str
    provider: str
    model_id: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None


class ModelGateway(Protocol):
    async def complete(self, model: str, prompt: str, max_tokens: int) -> ModelResponse: ...


class Analyzer(Protocol):
    def analyze(self, request: InferenceRequest) -> Analysis: ...


class Estimator(Protocol):
    def estimate(self, analysis: Analysis) -> Complexity: ...


class Planner(Protocol):
    def plan(
        self, request: InferenceRequest, analysis: Analysis, complexity: Complexity
    ) -> Selection: ...

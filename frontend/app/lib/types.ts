export type PlanNode = {
  id: string;
  component: string;
  depends_on: string[];
  retrieval_limit?: number | null;
};
export type Plan = {
  id: string;
  nodes: PlanNode[];
  rationale: string;
  utility: number;
  predicted_quality: number;
  predicted_cost_usd: number | null;
  predicted_latency_ms: number;
  policy_version: string;
};
export type Trace = {
  node_id: string;
  component: string;
  status: string;
  latency_ms: number;
  cost_usd: number | null;
  plan_id: string;
  error_code?: string | null;
};
export type Selection = {
  selected: Plan;
  latency_basis?: Record<
    string,
    {
      prior_ms: number;
      samples: number;
      estimated_ms: number;
      observed_p90_ms: number | null;
      basis: "prior" | "recent_p90";
    }
  >;
  candidates: { plan: Plan; accepted: boolean; reason: string }[];
};
export type Result = {
  run_id: string;
  status: string;
  answer: string;
  total_latency_ms?: number;
  actual_cost_usd?: number | null;
  quality?: { score: number; label: string };
  selection?: Selection;
  stop_reason?: string;
  error?: string;
  citations?: {
    document_id: string;
    chunk_id: string;
    text: string;
    filename?: string;
    start?: number;
    end?: number;
  }[];
  escalations?: {
    action: string;
    reason: string;
    before_score?: number;
    after_score?: number | null;
  }[];
};
export type Analytics = {
  request_count: number;
  average_latency_ms: number | null;
  p95_latency_ms: number | null;
  provider_cost_usd: number | null;
  unknown_cost_runs: number;
  failed_count: number;
  abstained_count: number;
  escalation_count: number;
  recent: { run_id: string; status: string; latency_ms: number | null }[];
};
export const fmt = (n: number | null | undefined, suffix = "") =>
  n == null ? "—" : n.toFixed(1) + suffix;

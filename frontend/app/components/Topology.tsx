import { useMemo } from "react";
import {
  ReactFlow,
  Background,
  Controls,
  Position,
  type Edge,
  type Node,
} from "@xyflow/react";
import type { Plan, Selection, Trace } from "../lib/types";
import type { RunEvent } from "../lib/stream";
import { fmt } from "../lib/types";

export function Topology({
  plan,
  attempts,
  onAttempt,
  traces,
  events,
  running,
}: {
  plan?: Plan;
  attempts: Selection[];
  onAttempt: (id: string) => void;
  traces: Trace[];
  events: RunEvent[];
  running: boolean;
}) {
  const graph = useMemo(() => {
    if (!plan) return { nodes: [] as Node[], edges: [] as Edge[] };
    const depths: Record<string, number> = {},
      lanes: Record<number, number> = {};
    const nodes: Node[] = plan.nodes.map((n) => {
      const depth = n.depends_on.length
        ? 1 + Math.max(...n.depends_on.map((d) => depths[d] ?? 0))
        : 0;
      depths[n.id] = depth;
      const lane = lanes[depth] ?? 0;
      lanes[depth] = lane + 1;
      const trace = traces.find(
        (t) => t.node_id === n.id && t.plan_id === plan.id,
      );
      const started = events.some(
        (e) =>
          e.type === "node_started" &&
          e.data.node_id === n.id &&
          e.data.plan_id === plan.id,
      );
      const status =
        trace?.status ||
        (started ? "running" : attempts.length ? "pending" : "planned");
      return {
        id: n.id,
        position: { x: depth * 230, y: lane * 100 },
        targetPosition: Position.Left,
        sourcePosition: Position.Right,
        className: "status-" + status,
        data: {
          label:
            n.component +
            (n.retrieval_limit ? " · top " + n.retrieval_limit : "") +
            " · " +
            status +
            (trace ? " · " + fmt(trace.latency_ms, " ms") : ""),
        },
      };
    });
    const edges: Edge[] = plan.nodes.flatMap((n) =>
      n.depends_on.map((d) => ({
        id: d + "-" + n.id,
        source: d,
        target: n.id,
        animated: running,
      })),
    );
    return { nodes, edges };
  }, [plan, traces, events, running, attempts.length]);
  return (
    <section className="panel">
      <div className="pad row between">
        <h2 style={{ margin: 0 }}>Execution topology</h2>
        {attempts.length > 1 && (
          <label>
            Attempt{" "}
            <select
              aria-label="Inspect execution attempt"
              value={plan?.id ?? ""}
              onChange={(e) => onAttempt(e.target.value)}
            >
              {attempts.map((s, i) => (
                <option key={s.selected.id} value={s.selected.id}>
                  {i + 1}
                  {i ? " · escalation" : " · initial"}
                </option>
              ))}
            </select>
          </label>
        )}
        <span className="badge">
          {running
            ? "Executing"
            : plan
              ? plan.nodes.length + " nodes"
              : "No plan"}
        </span>
      </div>
      <div className="graph">
        {plan ? (
          <ReactFlow
            key={plan.id}
            nodes={graph.nodes}
            edges={graph.edges}
            fitView
            nodesDraggable={false}
            nodesConnectable={false}
          >
            <Background gap={20} />
            <Controls showInteractive={false} />
          </ReactFlow>
        ) : (
          <div className="pad muted">
            Preview or run a request to inspect its selected graph.
          </div>
        )}
      </div>
      {plan && <div className="pad muted">{plan.rationale}</div>}
    </section>
  );
}

export function TraceTable({
  traces,
  attempts,
}: {
  traces: Trace[];
  attempts: Selection[];
}) {
  return (
    <section className="panel pad">
      <h2>Component measurements</h2>
      {traces.length ? (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Attempt</th>
                <th>Component</th>
                <th>Status</th>
                <th>Latency</th>
                <th>Provider charge</th>
              </tr>
            </thead>
            <tbody>
              {traces.map((t) => (
                <tr key={t.plan_id + ":" + t.node_id}>
                  <td>
                    {attempts.findIndex((s) => s.selected.id === t.plan_id) +
                      1 || "—"}
                  </td>
                  <td>{t.component}</td>
                  <td>
                    {t.status}
                    {t.error_code ? " · " + t.error_code : ""}
                  </td>
                  <td>{fmt(t.latency_ms, " ms")}</td>
                  <td>
                    {t.cost_usd == null
                      ? "Unknown"
                      : "$" + t.cost_usd.toFixed(4)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="muted">
          No measurements yet. A preview does not execute components.
        </p>
      )}
    </section>
  );
}

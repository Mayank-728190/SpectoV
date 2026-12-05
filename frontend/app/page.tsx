"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { BenchmarkArchive } from "./components/BenchmarkArchive";
import { Topology, TraceTable } from "./components/Topology";
import { consumeRun, apiError, type RunEvent } from "./lib/stream";
import {
  fmt,
  type Analytics,
  type Result,
  type Selection,
  type Trace,
} from "./lib/types";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
} from "recharts";

const tabs = [
  "Inference Playground",
  "Graph Inspector",
  "Live Node Trace",
  "Analytics",
  "Baseline Comparison",
  "Configuration",
];
export default function Dashboard() {
  const [tab, setTab] = useState(tabs[0]);
  const [text, setText] = useState("(125 + 75) * 3 / 2");
  const [mode, setMode] = useState("BALANCED");
  const [budget, setBudget] = useState("0.05");
  const [token, setToken] = useState("");
  const [tokenDraft, setTokenDraft] = useState("");
  const validBudget =
    budget.trim() !== "" &&
    Number.isFinite(Number(budget)) &&
    Number(budget) >= 0 &&
    Number(budget) <= 10;
  const [docs, setDocs] = useState<{ document_id: string; filename: string }[]>(
    [],
  );
  const [busy, setBusy] = useState(false);
  const [inferenceActive, setInferenceActive] = useState(false);
  const activeStream = useRef<AbortController | null>(null);
  const [inspectId, setInspectId] = useState("");
  const [connectionError, setConnectionError] = useState("");
  const [error, setError] = useState("");
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [selection, setSelection] = useState<Selection | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [analytics, setAnalytics] = useState<Analytics | null>(null);
  const headers = useCallback(
    (json = true): Record<string, string> => ({
      ...(json ? { "Content-Type": "application/json" } : {}),
      ...(token ? { Authorization: "Bearer " + token } : {}),
    }),
    [token],
  );
  const refresh = useCallback(
    async (signal?: AbortSignal) => {
      try {
        const response = await fetch("/api/v1/analytics/summary", {
          headers: headers(false),
          signal,
        });
        if (!response.ok) throw await apiError(response);
        const data = await response.json();
        if (!signal?.aborted) {
          setAnalytics(data);
          setConnectionError("");
        }
      } catch (e) {
        if (!signal?.aborted) {
          setAnalytics(null);
          setConnectionError(String(e));
        }
      }
    },
    [headers],
  );
  useEffect(() => {
    const controller = new AbortController();
    void refresh(controller.signal);
    return () => controller.abort();
  }, [refresh]);
  useEffect(() => () => activeStream.current?.abort(), []);
  const payload = () => ({
    text,
    mode,
    budget_usd: Number(budget),
    document_ids: docs.map((d) => d.document_id),
  });

  async function preview() {
    setError("");
    setBusy(true);
    try {
      const response = await fetch("/api/v1/plans/preview", {
        method: "POST",
        headers: headers(),
        body: JSON.stringify(payload()),
      });
      if (!response.ok) throw await apiError(response);
      setSelection(await response.json());
      setEvents([]);
      setResult(null);
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  async function execute() {
    setBusy(true);
    setError("");
    setEvents([]);
    setResult(null);
    setSelection(null);
    setInspectId("");
    setInferenceActive(true);
    const controller = new AbortController();
    activeStream.current = controller;
    try {
      const response = await fetch("/api/v1/inference/stream", {
        method: "POST",
        signal: controller.signal,
        headers: headers(),
        body: JSON.stringify(payload()),
      });
      if (!response.ok) throw await apiError(response);
      if (!response.body) throw new Error("The server returned no stream.");
      await consumeRun(response.body, (event) => {
        setEvents((old) => [...old, event]);
        if (event.type === "plan_generated") {
          setSelection(event.data as unknown as Selection);
          setInspectId("");
        }
        if (event.type === "run_completed" || event.type === "run_failed")
          setResult(event.data as unknown as Result);
      });
    } catch (e) {
      setError(
        controller.signal.aborted
          ? "Stream disconnected. Inspect run history for its recorded outcome."
          : String(e),
      );
    } finally {
      activeStream.current = null;
      setInferenceActive(false);
      await refresh();
      setBusy(false);
    }
  }
  async function upload(file: File) {
    if (!file.size || file.size > 2_000_000) {
      setError("Choose a non-empty text or PDF file no larger than 2 MB.");
      return;
    }
    setError("");
    setBusy(true);
    try {
      const form = new FormData();
      form.append("file", file);
      const response = await fetch("/api/v1/documents", {
        method: "POST",
        headers: headers(false),
        body: form,
      });
      if (!response.ok) throw await apiError(response);
      const doc = await response.json();
      setDocs((old) => [...old, doc]);
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  async function loadRun(id: string) {
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/v1/runs/" + id, {
        headers: headers(false),
      });
      if (!response.ok) throw await apiError(response);
      const data = await response.json();
      setInspectId("");
      setResult(data.result);
      setSelection(data.result.selection || null);
      setEvents(data.events);
      setTab(tabs[0]);
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  const traces = useMemo(
    () =>
      events
        .filter((e) => e.type === "node_completed")
        .map((e) => e.data as unknown as Trace),
    [events],
  );
  const attempts = useMemo(
    () =>
      events
        .filter((e) => e.type === "plan_generated")
        .map((e) => e.data as unknown as Selection),
    [events],
  );
  const inspected =
    attempts.find((a) => a.selected.id === inspectId) ?? selection;
  const plan = inspected?.selected;
  const graphPanel = (
    <Topology
      plan={plan}
      attempts={attempts}
      onAttempt={setInspectId}
      traces={traces}
      events={events}
      running={inferenceActive && plan?.id === selection?.selected.id}
    />
  );
  const tracePanel = <TraceTable traces={traces} attempts={attempts} />;
  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <span>⌘</span> NeuroRoute
        </div>
        <small style={{ marginBottom: 28 }}>INFERENCE CONTROL PLANE</small>
        {tabs.map((item, i) => (
          <button
            key={item}
            className={"nav " + (tab === item ? "active" : "")}
            onClick={() => setTab(item)}
          >
            <span style={{ opacity: 0.5, marginRight: 10 }}>0{i + 1}</span>
            {item}
          </button>
        ))}
        <div style={{ marginTop: "auto", padding: "35px 10px 0" }}>
          <span className="badge">Local deterministic</span>
          <p className="muted" style={{ fontSize: 11, lineHeight: 1.8 }}>
            SNH-AI-02 · SpectoV 2026
            <br />
            Evidence-aware routing · v0.2
          </p>
        </div>
      </aside>
      <main>
        <header>
          <div>
            <div className="eyebrow">Adaptive inference infrastructure</div>
            <h1>{tab}</h1>
            <span className="muted">
              Every request takes a deliberate computational path.
            </span>
          </div>
          <span className="badge">Measured data only</span>
        </header>
        <div className="notice">
          DEVELOPMENT SLICE · Real local calculation, lexical retrieval and
          evidence checks. No live LLM, vector RAG, vision or audio execution.
          Quality scores are uncalibrated, not correctness probabilities. $0
          means no provider charge, not free infrastructure.
        </div>
        {connectionError && (
          <div className="notice" role="status">
            Analytics unavailable: {connectionError}{" "}
            <button className="secondary" onClick={() => void refresh()}>
              Reconnect
            </button>
          </div>
        )}
        {error && (
          <div className="error" role="alert">
            {error}
          </div>
        )}
        <div className="stats">
          <div className="stat">
            <small>Recorded requests</small>
            <strong>{analytics?.request_count ?? "—"}</strong>
          </div>
          <div className="stat">
            <small>Mean run latency</small>
            <strong>{fmt(analytics?.average_latency_ms, " ms")}</strong>
          </div>
          <div className="stat">
            <small>p95 run latency</small>
            <strong>{fmt(analytics?.p95_latency_ms, " ms")}</strong>
          </div>
          <div className="stat">
            <small>Escalation events</small>
            <strong>{analytics?.escalation_count ?? "—"}</strong>
          </div>
        </div>
        {tab === tabs[0] && (
          <div className="grid">
            <div className="stack">
              <section className="panel pad">
                <div className="row between">
                  <h2>New inference</h2>
                  <small>TEXT + DOCUMENTS</small>
                </div>
                <label htmlFor="prompt">Task or arithmetic expression</label>
                <textarea
                  id="prompt"
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                  rows={6}
                  maxLength={16000}
                  style={{ margin: "10px 0 18px" }}
                />
                <div className="row" style={{ marginBottom: 20 }}>
                  {["FAST", "BALANCED", "QUALITY"].map((m) => (
                    <button
                      key={m}
                      disabled={busy}
                      aria-pressed={mode === m}
                      className={"mode " + (mode === m ? "selected" : "")}
                      onClick={() => setMode(m)}
                    >
                      {m}
                    </button>
                  ))}
                </div>
                <div className="row between">
                  <label htmlFor="budget">Provider budget (USD)</label>
                  <input
                    id="budget"
                    aria-label="Provider budget"
                    aria-invalid={!validBudget}
                    disabled={busy}
                    type="number"
                    value={budget}
                    onChange={(e) => setBudget(e.target.value)}
                    min="0"
                    max="10"
                    step="0.01"
                    style={{ width: 100 }}
                  />
                </div>
                {!validBudget && (
                  <p role="status">Enter a budget between $0 and $10.</p>
                )}
                <div style={{ margin: "18px 0" }}>
                  <label htmlFor="document">
                    Attach UTF-8 text / PDF · 2 MB limit
                  </label>
                  <input
                    id="document"
                    type="file"
                    accept=".txt,.pdf,text/plain,application/pdf"
                    disabled={busy || docs.length >= 10}
                    onChange={(e) => {
                      if (e.target.files?.[0]) void upload(e.target.files[0]);
                      e.target.value = "";
                    }}
                    style={{ width: "100%", marginTop: 8 }}
                  />
                  {docs.map((d) => (
                    <div
                      key={d.document_id}
                      className="row between"
                      style={{ marginTop: 8 }}
                    >
                      <small>{d.filename}</small>
                      <button
                        className="secondary"
                        disabled={busy}
                        onClick={() =>
                          setDocs((old) =>
                            old.filter((x) => x.document_id !== d.document_id),
                          )
                        }
                      >
                        Detach
                      </button>
                    </div>
                  ))}
                </div>
                <div className="row">
                  <button
                    className="primary"
                    onClick={execute}
                    disabled={busy || !text.trim() || !validBudget}
                  >
                    {inferenceActive ? "Executing…" : "Run inference →"}
                  </button>
                  <button
                    className="secondary"
                    onClick={preview}
                    disabled={busy || !text.trim() || !validBudget}
                  >
                    Preview graph
                  </button>
                  {inferenceActive && (
                    <button
                      className="secondary"
                      onClick={() => activeStream.current?.abort()}
                    >
                      Disconnect
                    </button>
                  )}
                </div>
              </section>
              <section className="panel pad">
                <h2>Result & evidence</h2>
                {result ? (
                  <>
                    <span className="badge">{result.status}</span>
                    <p className="answer">{result.answer}</p>
                    {result.quality && (
                      <small>
                        Quality score: {fmt(result.quality.score)} / 1 ·
                        uncalibrated
                      </small>
                    )}
                    <p>
                      <small>
                        Run latency: {fmt(result.total_latency_ms, " ms")} · ID{" "}
                        {result.run_id}
                      </small>
                    </p>
                    {result.stop_reason && result.status === "abstained" && (
                      <p className="muted">{result.stop_reason}</p>
                    )}
                    {result.escalations?.map((s, i) => (
                      <details key={i}>
                        <summary>
                          Escalation {i + 1}: {s.action}
                        </summary>
                        <p>{s.reason}</p>
                        <small>
                          Quality score: {fmt(s.before_score)} →{" "}
                          {fmt(s.after_score)} (uncalibrated)
                        </small>
                      </details>
                    ))}
                    {result.citations?.map((c) => (
                      <details key={c.chunk_id}>
                        <summary>Source chunk {c.chunk_id.slice(0, 8)}</summary>
                        <p className="muted">
                          {c.filename ?? "Source document"}
                          {c.start != null && c.end != null
                            ? ` · characters [${c.start}, ${c.end}) in chunk`
                            : ""}
                        </p>
                        <p className="answer muted">{c.text}</p>
                      </details>
                    ))}
                  </>
                ) : (
                  <p className="muted">
                    Your verified result or controlled abstention will appear
                    here.
                  </p>
                )}
              </section>
            </div>
            <div className="stack">
              {graphPanel}
              {tracePanel}
            </div>
          </div>
        )}
        {tab === tabs[1] && (
          <div className="stack">
            {graphPanel}
            <section className="panel pad">
              <h2>Candidate competition</h2>
              {inspected ? (
                <>
                  <table>
                    <thead>
                      <tr>
                        <th>Path</th>
                        <th>Utility</th>
                        <th>Predicted quality</th>
                        <th>Decision</th>
                      </tr>
                    </thead>
                    <tbody>
                      {inspected.candidates.map((c) => (
                        <tr key={c.plan.id}>
                          <td>
                            {c.plan.nodes.map((n) => n.component).join(" → ")}
                          </td>
                          <td>{c.plan.utility.toFixed(4)}</td>
                          <td>{c.plan.predicted_quality.toFixed(2)}</td>
                          <td>
                            {c.plan.id === plan?.id ? "Selected" : c.reason}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  {inspected.latency_basis && (
                    <details>
                      <summary>Latency forecast sources</summary>
                      <p className="muted">
                        After five successful timings, forecasts blend the
                        owner's recent p90 with registry priors. These estimates
                        exclude persistence and scheduling overhead.
                      </p>
                      <div className="table-scroll">
                        <table>
                          <thead>
                            <tr>
                              <th>Component</th>
                              <th>Samples</th>
                              <th>Measured p90</th>
                              <th>Predicted</th>
                              <th>Basis</th>
                            </tr>
                          </thead>
                          <tbody>
                            {Object.entries(inspected.latency_basis).map(
                              ([id, f]) => (
                                <tr key={id}>
                                  <td>{id}</td>
                                  <td>{f.samples}</td>
                                  <td>{fmt(f.observed_p90_ms, " ms")}</td>
                                  <td>{fmt(f.estimated_ms, " ms")}</td>
                                  <td>{f.basis}</td>
                                </tr>
                              ),
                            )}
                          </tbody>
                        </table>
                      </div>
                    </details>
                  )}
                  <details>
                    <summary>Raw candidate plans</summary>
                    <pre>{JSON.stringify(inspected, null, 2)}</pre>
                  </details>
                </>
              ) : (
                <p className="muted">
                  Generate a plan in the playground first.
                </p>
              )}
            </section>
          </div>
        )}
        {tab === tabs[2] && (
          <div className="stack">
            {tracePanel}
            <section className="panel pad">
              <h2>Live event log</h2>
              {events.map((e) => (
                <div className="event" key={e.run_id + e.seq}>
                  <span className="muted">
                    #{String(e.seq).padStart(3, "0")}
                  </span>
                  <span style={{ color: "#7edcc4" }}>{e.type}</span>
                  <span className="muted">
                    {String(e.data.component || e.data.node_id || "")}
                  </span>
                </div>
              ))}
              {!events.length && (
                <p className="muted">
                  Waiting for a request. Events are persisted with monotonic
                  sequence numbers.
                </p>
              )}
            </section>
          </div>
        )}
        {tab === tabs[3] && (
          <div className="stack">
            <section className="panel pad">
              <h2>Recent run latency · actual milliseconds</h2>
              {analytics?.recent.length ? (
                <ResponsiveContainer width="100%" height={280}>
                  <BarChart
                    data={analytics.recent.map((r, i) => ({
                      name: String(i + 1),
                      latency_ms: r.latency_ms,
                    }))}
                  >
                    <XAxis dataKey="name" stroke="#7b91a9" />
                    <YAxis stroke="#7b91a9" />
                    <Tooltip
                      contentStyle={{
                        background: "#132034",
                        border: "1px solid #344",
                      }}
                    />
                    <Bar
                      dataKey="latency_ms"
                      fill="#62d8bb"
                      radius={[4, 4, 0, 0]}
                    />
                  </BarChart>
                </ResponsiveContainer>
              ) : (
                <p className="muted">No measurements yet.</p>
              )}
            </section>
            <section className="panel pad">
              <h2>Execution history</h2>
              {analytics?.recent.map((r) => (
                <div
                  className="row between"
                  key={r.run_id}
                  style={{ padding: "10px 0" }}
                >
                  <small>
                    {r.run_id} · {r.status} · {fmt(r.latency_ms, " ms")}
                  </small>
                  <button
                    className="secondary"
                    disabled={busy}
                    onClick={() => loadRun(r.run_id)}
                  >
                    Inspect
                  </button>
                </div>
              ))}
            </section>
          </div>
        )}
        {tab === tabs[4] && <BenchmarkArchive token={token} />}
        {tab === tabs[5] && (
          <section className="panel pad">
            <h2>Connection & policy</h2>
            <label htmlFor="auth">
              Development bearer token (memory only, never stored in browser
              storage)
            </label>
            <input
              id="auth"
              type="password"
              autoComplete="off"
              value={tokenDraft}
              disabled={busy}
              onChange={(e) => setTokenDraft(e.target.value)}
              style={{ display: "block", width: "100%", margin: "12px 0" }}
            />
            <button
              className="secondary"
              disabled={busy || token === tokenDraft}
              onClick={() => {
                setToken(tokenDraft);
                setDocs([]);
                setEvents([]);
                setSelection(null);
                setResult(null);
                setAnalytics(null);
                setInspectId("");
                setError("");
              }}
            >
              Apply token
            </button>
            <p className="muted">
              Leave empty only for loopback local-development mode. Provider API
              keys belong exclusively in backend environment variables.
            </p>
            <p className="muted">
              Policy: evidence-routing-v2 · maximum 8 nodes · maximum 1 evidence
              escalation · external transfer disabled. Routing modes adjust
              heuristic utility weights. Production RBAC and settings management
              are not implemented.
            </p>
            <button
              className="secondary"
              onClick={() => refresh().catch((e) => setError(String(e)))}
            >
              Refresh backend data
            </button>
          </section>
        )}
        <footer>
          NeuroRoute / Self-Optimizing AI Inference Architecture · Predicted
          metrics and actual measurements remain separate.
        </footer>
      </main>
    </div>
  );
}

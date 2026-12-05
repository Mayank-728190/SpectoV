import { useEffect, useState } from "react";
import { apiError } from "../lib/stream";

type Diagnostic = {
  generated_at: string;
  mode: string;
  dataset_sha256: string;
  source_sha256: string;
  scoring: string;
  summary: {
    correct: number;
    examples: number;
    median_ms: number;
    p95_ms: number;
  };
  rows: {
    case_id: string;
    category: string;
    correct: boolean;
    status: string;
    attempts: number;
  }[];
};
type Smoke = {
  summary: Record<
    string,
    {
      runs: number;
      fixture_task_success: number;
      median_latency_ms: number;
      mean_component_calls: number;
    }
  >;
};
type Bundle = { before: Diagnostic; after: Diagnostic; smoke: Smoke };

export function BenchmarkArchive({ token }: { token: string }) {
  const [bundle, setBundle] = useState<Bundle | null>(null);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setError("");
    setBundle(null);
    async function load(id: string) {
      const response = await fetch("/api/v1/benchmarks/" + id, {
        signal: controller.signal,
        headers: token ? { Authorization: "Bearer " + token } : {},
      });
      if (!response.ok) throw await apiError(response);
      return response.json();
    }
    Promise.all([
      load("grounding-before"),
      load("grounding-after"),
      load("local-smoke-verified"),
    ])
      .then(([before, after, smoke]) => {
        if (controller.signal.aborted) return;
        if (
          before.dataset_sha256 !== after.dataset_sha256 ||
          before.scoring !== after.scoring ||
          before.mode !== after.mode
        )
          throw new Error("Diagnostic conditions differ; comparison withheld.");
        setBundle({ before, after, smoke });
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(String(e));
      });
    return () => controller.abort();
  }, [token, revision]);
  async function download(id: string, format: string) {
    try {
      const response = await fetch(
        "/api/v1/benchmarks/" + id + "?format=" + format,
        { headers: token ? { Authorization: "Bearer " + token } : {} },
      );
      if (!response.ok) throw await apiError(response);
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = id + "." + format;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      setError(String(e));
    }
  }
  return (
    <div className="stack">
      <section className="panel pad">
        <div className="row between">
          <h2>Document grounding diagnostic</h2>
          <span className="badge">Recorded evaluation</span>
        </div>
        <p className="muted">
          Synthetic cases run through the real local API. A pass requires the
          exact labeled passage and source, or a correct abstention. These are
          diagnostic fixtures, not held-out accuracy estimates.
        </p>
        {error && (
          <p className="error" role="alert">
            {error}{" "}
            <button
              className="secondary"
              onClick={() => setRevision((x) => x + 1)}
            >
              Retry
            </button>
          </p>
        )}
        {!bundle && !error && (
          <p role="status">Loading archived measurements…</p>
        )}
        {bundle && (
          <>
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Policy</th>
                    <th>Passed</th>
                    <th>Median (ms)</th>
                    <th>p95 (ms)</th>
                    <th>Raw evidence</th>
                  </tr>
                </thead>
                <tbody>
                  {(["before", "after"] as const).map((k) => (
                    <tr key={k}>
                      <td>
                        {k === "before" ? "Earlier policy" : "Revised policy"}
                      </td>
                      <td>
                        {bundle[k].summary.correct} /{" "}
                        {bundle[k].summary.examples}
                      </td>
                      <td>{bundle[k].summary.median_ms.toFixed(1)}</td>
                      <td>{bundle[k].summary.p95_ms.toFixed(1)}</td>
                      <td>
                        <button
                          className="secondary"
                          onClick={() => download("grounding-" + k, "json")}
                        >
                          JSON
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <details>
              <summary>Cases and reproducibility</summary>
              <p className="muted hash">
                Dataset SHA-256: {bundle.after.dataset_sha256}
              </p>
              <p className="muted">{bundle.after.scoring}</p>
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr>
                      <th>Case</th>
                      <th>Before</th>
                      <th>After</th>
                      <th>Attempts (after)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {bundle.after.rows.map((row) => {
                      const old = bundle.before.rows.find(
                        (x) => x.case_id === row.case_id,
                      );
                      return (
                        <tr key={row.case_id}>
                          <td>{row.case_id}</td>
                          <td>{old ? (old.correct ? "Pass" : "Miss") : "—"}</td>
                          <td>{row.correct ? "Pass" : "Miss"}</td>
                          <td>{row.attempts}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </details>
          </>
        )}
      </section>
      {bundle && (
        <section className="panel pad">
          <h2>Historical local smoke comparison</h2>
          <p className="muted">
            v1 fixed local components versus adaptive routing. Separate dataset
            and run conditions; not comparable to the diagnostic above. Neither
            policy incurred provider charges.
          </p>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Policy</th>
                  <th>Runs</th>
                  <th>Fixture success</th>
                  <th>Mean calls</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(bundle.smoke.summary).map(([name, row]) => (
                  <tr key={name}>
                    <td>{name}</td>
                    <td>{row.runs}</td>
                    <td>{(100 * row.fixture_task_success).toFixed(1)}%</td>
                    <td>{row.mean_component_calls.toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <button
            className="secondary"
            onClick={() => download("local-smoke-verified", "csv")}
          >
            Download run-level CSV
          </button>
        </section>
      )}
    </div>
  );
}

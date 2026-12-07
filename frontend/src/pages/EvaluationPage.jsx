import { useCallback, useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { apiRequest } from "../api/client";
import { SeriesChart } from "../components/common/SeriesChart";
import {
  ErrorBanner,
  LoadingSpinner,
  SuccessBanner,
} from "../components/common/Feedback";

export function EvaluationPage() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [runningBenchmark, setRunningBenchmark] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const loadResults = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await apiRequest("/evaluations/results");
      setData(res);
    } catch (err) {
      setError(err.message || "Failed to load evaluation dashboard.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadResults();
  }, [loadResults]);

  const handleRunBenchmark = async () => {
    setRunningBenchmark(true);
    setError("");
    setSuccess("");
    try {
      const run = await apiRequest("/evaluations/run", { method: "POST" });
      setSuccess(
        `Benchmark completed: ${run.passed_cases}/${run.total_cases} passed (${run.accuracy_pct}% accuracy, avg ${run.avg_response_time_ms} ms).`
      );
      await loadResults();
    } catch (err) {
      setError(err.message || "Failed to run benchmark.");
    } finally {
      setRunningBenchmark(false);
    }
  };

  if (loading) return <LoadingSpinner label="Loading experiment & system metrics..." />;

  const summary = data?.summary || {};
  const latestBenchmark = data?.benchmark_runs?.[0];
  const mlLatencyChart = (data?.recent_ml_runs || []).slice(0, 8).map((r) => ({
    name: r.best_model_name || r.task_type,
    ms: r.training_time_ms || 0,
  }));

  const benchmarkRuns = data?.benchmark_runs || [];
  const dimChart =
    benchmarkRuns.length > 0
      ? [
          { label: "Interpretation", value: Number(summary.interpretation_accuracy_pct ?? 0) },
          { label: "Calculation", value: Number(summary.calculation_accuracy_pct ?? 0) },
          { label: "Numerical Display", value: Number(summary.displayed_numerical_accuracy_pct ?? 0) },
          { label: "Explanation", value: Number(summary.explanation_factuality_pct ?? 0) },
          { label: "Security", value: Number(summary.security_pass_rate_pct ?? 0) },
        ]
      : [];

  const queryStatusCounts = (data?.recent_queries || []).reduce((acc, q) => {
    const key = q.status || "unknown";
    acc[key] = (acc[key] || 0) + 1;
    return acc;
  }, {});
  const queryStatusChart = Object.entries(queryStatusCounts).map(([label, value]) => ({
    label: label.charAt(0).toUpperCase() + label.slice(1),
    value,
  }));

  const benchmarkTrendChart = benchmarkRuns
    .slice(0, 10)
    .reverse()
    .map((b, idx) => ({
      label: `Run #${idx + 1}`,
      value: Number(b.accuracy_pct ?? 0),
    }));

  return (
    <div>
      <ErrorBanner message={error} />
      <SuccessBanner message={success} />

      <div className="stats-grid">
        <div className="stat-card">
          <div className="stat-label">ML Runs</div>
          <div className="stat-value">{summary.total_ml_runs ?? 0}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Avg ML Train Time</div>
          <div className="stat-value">{summary.avg_ml_training_time_ms ?? 0} ms</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Forecasts</div>
          <div className="stat-value">{summary.total_forecasts ?? 0}</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">NL Avg Latency</div>
          <div className="stat-value">{summary.avg_nl_response_time_ms ?? 0} ms</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Report Factuality Pass</div>
          <div className="stat-value">
            {summary.report_factuality_pass_rate_pct !== null &&
            summary.report_factuality_pass_rate_pct !== undefined
              ? `${summary.report_factuality_pass_rate_pct}%`
              : "N/A"}
          </div>
        </div>
      </div>

      {/* Labelled NL Benchmark */}
      <div className="card">
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: 12,
            marginBottom: 14,
          }}
        >
          <div>
            <h2 className="card-title" style={{ margin: 0 }}>
              Labelled NL Analytics Benchmark Suite
            </h2>
            <p style={{ margin: "4px 0 0", color: "var(--text-muted)", fontSize: "0.88rem" }}>
              Tests analytical correctness, unknown-column rejection, and unsafe-input
              blocking against ground-truth Python answers across 12 verified cases
              (deterministic benchmark; not a measure of live external LLM accuracy).
            </p>
          </div>
          <button
            type="button"
            className="btn btn-primary"
            onClick={handleRunBenchmark}
            disabled={runningBenchmark}
          >
            {runningBenchmark ? "Running Suite..." : "Run Evaluation Benchmark"}
          </button>
        </div>

        {latestBenchmark && (
          <>
            <p style={{ fontWeight: 500, fontSize: "0.92rem" }}>
              Latest Run: {latestBenchmark.passed_cases}/{latestBenchmark.total_cases}{" "}
              passed ({latestBenchmark.accuracy_pct}%) — Avg Latency:{" "}
              {latestBenchmark.avg_response_time_ms} ms
            </p>
            <div className="stats-grid" style={{ marginBottom: 14 }}>
              <div className="stat-card">
                <div className="stat-label">Interpretation</div>
                <div className="stat-value" style={{ fontSize: "1.2rem" }}>
                  {summary.interpretation_accuracy_pct ?? "—"}%
                </div>
              </div>
              <div className="stat-card">
                <div className="stat-label">Python Math</div>
                <div className="stat-value" style={{ fontSize: "1.2rem" }}>
                  {summary.calculation_accuracy_pct ?? "—"}%
                </div>
              </div>
              <div className="stat-card">
                <div className="stat-label">Displayed Numbers</div>
                <div className="stat-value" style={{ fontSize: "1.2rem" }}>
                  {summary.displayed_numerical_accuracy_pct ?? "—"}%
                </div>
              </div>
              <div className="stat-card">
                <div className="stat-label">Explanation Factuality</div>
                <div className="stat-value" style={{ fontSize: "1.2rem" }}>
                  {summary.explanation_factuality_pct ?? "—"}%
                </div>
              </div>
              <div className="stat-card">
                <div className="stat-label">Security Checks</div>
                <div className="stat-value" style={{ fontSize: "1.2rem" }}>
                  {summary.security_pass_rate_pct ?? "—"}%
                </div>
              </div>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Case</th>
                    <th>Question</th>
                    <th>Result</th>
                    <th>Latency</th>
                  </tr>
                </thead>
                <tbody>
                  {(latestBenchmark.results_json || []).map((c) => (
                    <tr key={c.case_id}>
                      <td>{c.case_id}</td>
                      <td style={{ whiteSpace: "normal" }}>{c.question}</td>
                      <td>
                        <span className="badge">{c.passed ? "PASS" : "FAIL"}</span>
                      </td>
                      <td>{c.latency_ms} ms</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>

      {/* Analytics & Benchmark Visuals */}
      {(dimChart.length > 0 || queryStatusChart.length > 0 || benchmarkTrendChart.length > 0) && (
        <div className="charts-grid-2">
          {dimChart.length > 0 && (
            <div className="card">
              <h2 className="card-title">Benchmark Dimensions Breakdown (%)</h2>
              <SeriesChart
                data={dimChart}
                type="horizontalBar"
                height={260}
                seriesLabel="Score (%)"
              />
            </div>
          )}
          {queryStatusChart.length > 0 && (
            <div className="card">
              <h2 className="card-title">NL Query Status Breakdown</h2>
              <SeriesChart
                data={queryStatusChart}
                type="pie"
                height={260}
                seriesLabel="Queries"
              />
            </div>
          )}
          {benchmarkTrendChart.length > 1 && (
            <div className="card">
              <h2 className="card-title">Benchmark Accuracy Trend (%)</h2>
              <SeriesChart
                data={benchmarkTrendChart}
                type="area"
                height={260}
                seriesLabel="Accuracy (%)"
              />
            </div>
          )}
        </div>
      )}

      {/* ML Training Time Chart */}
      {mlLatencyChart.length > 0 && (
        <div className="card">
          <h2 className="card-title">Recent ML Model Training Latency (ms)</h2>
          <div style={{ width: "100%", height: 260 }}>
            <ResponsiveContainer>
              <BarChart data={mlLatencyChart}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="name" />
                <YAxis />
                <Tooltip />
                <Bar dataKey="ms" name="Train Time (ms)" fill="#2563eb" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      {/* Recent Experiment Comparison */}
      <div className="card">
        <h2 className="card-title">Recent ML Experiments</h2>
        {(data?.recent_ml_runs || []).length === 0 ? (
          <p style={{ color: "var(--text-muted)", margin: 0 }}>
            No ML experiments recorded yet.
          </p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Task</th>
                  <th>Target</th>
                  <th>Best Model</th>
                  <th>Test Score</th>
                  <th>Train Time</th>
                </tr>
              </thead>
              <tbody>
                {data.recent_ml_runs.map((r) => (
                  <tr key={r.id}>
                    <td>{r.task_type}</td>
                    <td>{r.target_column || "—"}</td>
                    <td>{r.best_model_name || "—"}</td>
                    <td>
                      {r.selection_metric}: {r.best_test_score ?? "—"}
                    </td>
                    <td>{r.training_time_ms ?? "—"} ms</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

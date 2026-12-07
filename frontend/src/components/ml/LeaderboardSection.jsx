import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

export function LeaderboardSection({ leaderboard }) {
  if (!leaderboard) return null;

  const bestMetricRow =
    leaderboard.metrics?.find((m) => m.is_best) || leaderboard.metrics?.[0];

  const chartData = (leaderboard.metrics || []).map((m) => ({
    name: m.model_name.replace(" Regressor", "").replace(" Classifier", ""),
    test: m.test_metrics_json?.[leaderboard.selection_metric] ?? 0,
    cv: m.cv_metrics_json?.[leaderboard.selection_metric] ?? null,
  }));

  return (
    <>
      <div className="card">
        <h2 className="card-title">
          Model Leaderboard ({leaderboard.task_type.toUpperCase()} — Best:{" "}
          {leaderboard.best_model_name})
        </h2>
        <p style={{ color: "var(--text-muted)", fontSize: "0.88rem" }}>
          Best model is selected via cross-validation when available (never training
          score), leaving the held-out test split as an unbiased final check.
        </p>
        {leaderboard.split_config_json?.warnings?.length > 0 && (
          <div className="alert alert-warning">
            {leaderboard.split_config_json.warnings.join(" ")}
          </div>
        )}

        <div className="table-wrap" style={{ marginBottom: 20 }}>
          <table>
            <thead>
              <tr>
                <th>Model</th>
                <th>Role</th>
                <th>Held-Out Test Metrics</th>
                <th>CV Metrics</th>
                <th>Train Metrics</th>
                <th>Train / Pred (ms)</th>
                <th>Warnings &amp; Limitations</th>
              </tr>
            </thead>
            <tbody>
              {leaderboard.metrics.map((m) => (
                <tr key={m.id}>
                  <td>
                    <strong>{m.model_name}</strong>
                  </td>
                  <td>
                    {m.is_best && <span className="badge">Best</span>}{" "}
                    {m.is_baseline && <span className="badge">Baseline</span>}
                    {!m.is_best && !m.is_baseline && "Candidate"}
                  </td>
                  <td style={{ whiteSpace: "normal", fontSize: "0.85rem" }}>
                    {Object.entries(m.test_metrics_json || {})
                      .map(([k, v]) => `${k}: ${v}`)
                      .join(" | ")}
                  </td>
                  <td style={{ whiteSpace: "normal", fontSize: "0.85rem" }}>
                    {m.cv_metrics_json
                      ? Object.entries(m.cv_metrics_json)
                          .map(([k, v]) => `${k}: ${v}`)
                          .join(" | ")
                      : "—"}
                  </td>
                  <td style={{ whiteSpace: "normal", fontSize: "0.85rem" }}>
                    {Object.entries(m.train_metrics_json || {})
                      .map(([k, v]) => `${k}: ${v}`)
                      .join(" | ")}
                  </td>
                  <td>
                    {m.training_time_ms} / {m.prediction_time_ms}
                  </td>
                  <td style={{ whiteSpace: "normal", fontSize: "0.84rem" }}>
                    {m.overfitting_warning && (
                      <div style={{ color: "var(--danger)", marginBottom: 4 }}>
                        {m.overfitting_warning}
                      </div>
                    )}
                    <span style={{ color: "var(--text-muted)" }}>
                      {m.limitations_text}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div style={{ width: "100%", height: 280 }}>
          <ResponsiveContainer>
            <BarChart data={chartData}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="name" />
              <YAxis />
              <Tooltip />
              <Legend />
              <Bar dataKey="test" name="Held-Out Test" fill="#2563eb" />
              {leaderboard.task_type !== "clustering" && (
                <Bar dataKey="cv" name="Cross-Validation" fill="#16a34a" />
              )}
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {bestMetricRow?.feature_importance_json?.length > 0 && (
        <div className="card">
          <h2 className="card-title">
            Explainable AI — Feature Importance ({bestMetricRow.model_name})
          </h2>
          <p style={{ color: "var(--warning)", fontSize: "0.88rem", fontWeight: 500 }}>
            {leaderboard.causation_note}
          </p>
          <div style={{ width: "100%", height: 260 }}>
            <ResponsiveContainer>
              <BarChart
                data={bestMetricRow.feature_importance_json}
                layout="vertical"
                margin={{ left: 40 }}
              >
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis type="number" unit="%" />
                <YAxis type="category" dataKey="feature" width={140} />
                <Tooltip />
                <Bar dataKey="importance_pct" name="Contribution %" fill="#2563eb" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      {bestMetricRow?.confusion_matrix_json && (
        <div className="card">
          <h2 className="card-title">
            Confusion Matrix ({bestMetricRow.model_name})
          </h2>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Actual \ Predicted</th>
                  {bestMetricRow.confusion_matrix_json.labels.map((lbl) => (
                    <th key={lbl}>{lbl}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {bestMetricRow.confusion_matrix_json.matrix.map((row, i) => (
                  <tr key={i}>
                    <th>{bestMetricRow.confusion_matrix_json.labels[i]}</th>
                    {row.map((cell, j) => (
                      <td key={j}>{cell}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {bestMetricRow?.cluster_summary_json?.segments && (
        <div className="card">
          <h2 className="card-title">
            Cluster Segment Breakdown ({bestMetricRow.model_name})
          </h2>
          <ul style={{ paddingLeft: 20, margin: 0 }}>
            {bestMetricRow.cluster_summary_json.segments.map((seg) => (
              <li key={seg.cluster_id} style={{ marginBottom: 8 }}>
                {seg.summary}
              </li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}

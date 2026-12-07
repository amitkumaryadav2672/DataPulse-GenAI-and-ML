import { useCallback, useEffect, useState } from "react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { apiRequest } from "../api/client";
import { DatasetSelector } from "../components/common/DatasetSelector";
import {
  ErrorBanner,
  LoadingSpinner,
  SuccessBanner,
} from "../components/common/Feedback";

export function ForecastingPage() {
  const [datasetId, setDatasetId] = useState("");
  const [versionId, setVersionId] = useState("");
  const [versions, setVersions] = useState([]);
  const [columns, setColumns] = useState([]);
  const [dateColumn, setDateColumn] = useState("");
  const [targetColumn, setTargetColumn] = useState("");
  const [horizon, setHorizon] = useState(6);
  const [frequency, setFrequency] = useState("auto");
  const [aggregation, setAggregation] = useState("sum");

  const [forecast, setForecast] = useState(null);
  const [history, setHistory] = useState([]);
  const [loadingCols, setLoadingCols] = useState(false);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const loadColumnsAndHistory = useCallback(async (dsId, verId = "") => {
    if (!dsId) return;
    setLoadingCols(true);
    setError("");
    setForecast(null);
    try {
      const qs = verId ? `?version_id=${verId}` : "";
      const [profile, hist] = await Promise.all([
        apiRequest(`/datasets/${dsId}/profile${qs}`),
        apiRequest(`/forecasts?dataset_id=${dsId}&limit=10`),
      ]);
      const cols = profile.columns || [];
      setColumns(cols);
      setVersions(profile.versions || []);
      setVersionId(profile.version?.id || verId || "");
      setHistory(hist || []);

      const dt = cols.find((c) => c.inferred_type === "datetime");
      const num = cols.find(
        (c) => c.inferred_type === "numeric" && !c.is_potential_id
      );
      setDateColumn(dt ? dt.column_name : cols[0]?.column_name || "");
      setTargetColumn(num ? num.column_name : cols[0]?.column_name || "");
    } catch (err) {
      setError(err.message || "Failed to load dataset columns.");
    } finally {
      setLoadingCols(false);
    }
  }, []);

  useEffect(() => {
    if (datasetId) {
      loadColumnsAndHistory(datasetId, "");
    }
  }, [datasetId, loadColumnsAndHistory]);

  const handleTrainForecast = async (e) => {
    e.preventDefault();
    setRunning(true);
    setError("");
    setSuccess("");
    try {
      const res = await apiRequest("/forecasts/train", {
        method: "POST",
        body: {
          dataset_id: datasetId,
          version_id: versionId || null,
          date_column: dateColumn,
          target_column: targetColumn,
          horizon: Number(horizon),
          frequency,
          aggregation,
        },
      });
      setForecast(res);
      setSuccess(
        `Forecast generated using ${res.model_used} (${res.detected_frequency} frequency, ${res.horizon} periods ahead).`
      );
      const hist = await apiRequest(`/forecasts?dataset_id=${datasetId}&limit=10`);
      setHistory(hist || []);
    } catch (err) {
      setError(err.message || "Forecasting failed.");
    } finally {
      setRunning(false);
    }
  };

  const chartSeries = (forecast?.series_json || []).map((pt) => ({
    period: pt.period,
    actual: pt.actual,
    predicted: pt.predicted,
    ciRange:
      pt.lower_ci !== null && pt.upper_ci !== null
        ? [pt.lower_ci, pt.upper_ci]
        : null,
  }));

  const futurePoints = (forecast?.series_json || []).filter(
    (pt) => pt.kind === "forecast"
  );

  return (
    <div>
      <DatasetSelector
        selectedId={datasetId}
        onSelect={(id) => {
          setDatasetId(id);
          setVersionId("");
        }}
        label="Select Dataset for Time-Series Forecasting"
      />

      <ErrorBanner message={error} />
      <SuccessBanner message={success} />

      {loadingCols && <LoadingSpinner label="Inspecting date and numeric columns..." />}

      {!loadingCols && columns.length > 0 && (
        <div className="card">
          <h2 className="card-title">Configure Forecasting &amp; Backtesting</h2>
          <form onSubmit={handleTrainForecast}>
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fit, minmax(175px, 1fr))",
                gap: 14,
                marginBottom: 16,
              }}
            >
              {versions.length > 1 && (
                <div>
                  <label className="form-label" htmlFor="fc-version">
                    Dataset Version
                  </label>
                  <select
                    id="fc-version"
                    className="form-input"
                    value={versionId}
                    onChange={(e) => loadColumnsAndHistory(datasetId, e.target.value)}
                  >
                    {versions.map((v) => (
                      <option key={v.id} value={v.id}>
                        v{v.version_number} ({v.version_type})
                      </option>
                    ))}
                  </select>
                </div>
              )}
              <div>
                <label className="form-label" htmlFor="fc-date">
                  Date Column
                </label>
                <select
                  id="fc-date"
                  className="form-input"
                  value={dateColumn}
                  onChange={(e) => setDateColumn(e.target.value)}
                >
                  {columns.map((c) => (
                    <option key={c.column_name} value={c.column_name}>
                      {c.column_name} ({c.inferred_type})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="form-label" htmlFor="fc-target">
                  Target Metric
                </label>
                <select
                  id="fc-target"
                  className="form-input"
                  value={targetColumn}
                  onChange={(e) => setTargetColumn(e.target.value)}
                >
                  {columns.map((c) => (
                    <option key={c.column_name} value={c.column_name}>
                      {c.column_name} ({c.inferred_type})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="form-label" htmlFor="fc-freq">
                  Frequency
                </label>
                <select
                  id="fc-freq"
                  className="form-input"
                  value={frequency}
                  onChange={(e) => setFrequency(e.target.value)}
                >
                  <option value="auto">Auto-detect</option>
                  <option value="D">Daily</option>
                  <option value="W">Weekly</option>
                  <option value="M">Monthly</option>
                  <option value="Q">Quarterly</option>
                  <option value="Y">Yearly</option>
                </select>
              </div>

              <div>
                <label className="form-label" htmlFor="fc-agg">
                  Duplicate Date Aggregation
                </label>
                <select
                  id="fc-agg"
                  className="form-input"
                  value={aggregation}
                  onChange={(e) => setAggregation(e.target.value)}
                >
                  <option value="sum">Sum</option>
                  <option value="mean">Mean</option>
                </select>
              </div>

              <div>
                <label className="form-label" htmlFor="fc-horizon">
                  Forecast Horizon
                </label>
                <input
                  id="fc-horizon"
                  type="number"
                  min={1}
                  max={36}
                  className="form-input"
                  value={horizon}
                  onChange={(e) => setHorizon(Number(e.target.value))}
                />
              </div>
            </div>

            <button type="submit" className="btn btn-primary" disabled={running}>
              {running ? "Running Chronological Backtest..." : "Run Forecast"}
            </button>
          </form>
        </div>
      )}

      {forecast && (
        <>
          <div className="stats-grid">
            <div className="stat-card">
              <div className="stat-label">Winning Model</div>
              <div className="stat-value" style={{ fontSize: "1.15rem" }}>
                {forecast.model_used}
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Backtest RMSE</div>
              <div className="stat-value">
                {forecast.backtest_metrics_json?.winner_metrics?.rmse}
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Backtest MAE</div>
              <div className="stat-value">
                {forecast.backtest_metrics_json?.winner_metrics?.mae}
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Backtest sMAPE</div>
              <div className="stat-value">
                {forecast.backtest_metrics_json?.winner_metrics?.smape_pct}%
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Historical Trend</div>
              <div
                className="stat-value"
                style={{ fontSize: "1.25rem", textTransform: "capitalize" }}
              >
                {forecast.diagnostics_json?.trend_direction}
              </div>
            </div>
          </div>

          <div className="card">
            <h2 className="card-title">
              Actual vs. Backtest &amp; Future Forecast ({forecast.detected_frequency})
            </h2>
            <div style={{ width: "100%", height: 340 }}>
              <ResponsiveContainer>
                <ComposedChart data={chartSeries}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="period" />
                  <YAxis />
                  <Tooltip />
                  <Legend />
                  {forecast.diagnostics_json?.confidence_intervals_supported && (
                    <Area
                      type="monotone"
                      dataKey="ciRange"
                      name="95% Confidence Interval"
                      fill="#bfdbfe"
                      stroke="none"
                      fillOpacity={0.5}
                    />
                  )}
                  <Line
                    type="monotone"
                    dataKey="actual"
                    name="Actual"
                    stroke="var(--text)"
                    strokeWidth={2}
                    dot={false}
                  />
                  <Line
                    type="monotone"
                    dataKey="predicted"
                    name="Backtest / Forecast"
                    stroke="#2563eb"
                    strokeWidth={2}
                    strokeDasharray="4 2"
                  />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </div>

          {futurePoints.length > 0 && (
            <div className="card">
              <h2 className="card-title">Projected Future Periods ({futurePoints.length})</h2>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Period</th>
                      <th>Projected Value</th>
                      <th>Lower 95% CI</th>
                      <th>Upper 95% CI</th>
                    </tr>
                  </thead>
                  <tbody>
                    {futurePoints.map((pt) => (
                      <tr key={pt.period}>
                        <td>{pt.period}</td>
                        <td>
                          <strong>{pt.predicted}</strong>
                        </td>
                        <td>{pt.lower_ci !== null ? pt.lower_ci : "—"}</td>
                        <td>{pt.upper_ci !== null ? pt.upper_ci : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          <div className="card">
            <h2 className="card-title">Backtest Model Comparison &amp; Diagnostics</h2>
            <div className="table-wrap" style={{ marginBottom: 16 }}>
              <table>
                <thead>
                  <tr>
                    <th>Model</th>
                    <th>MAE</th>
                    <th>RMSE</th>
                    <th>sMAPE %</th>
                    <th>MAPE %</th>
                    <th>Confidence Intervals</th>
                  </tr>
                </thead>
                <tbody>
                  {(forecast.backtest_metrics_json?.models || []).map((m) => (
                    <tr key={m.model_name}>
                      <td>
                        <strong>{m.model_name}</strong>{" "}
                        {m.model_name === forecast.model_used && (
                          <span className="badge">Selected</span>
                        )}
                      </td>
                      <td>{m.metrics.mae}</td>
                      <td>{m.metrics.rmse}</td>
                      <td>{m.metrics.smape_pct}%</td>
                      <td>{m.metrics.mape_pct !== null ? `${m.metrics.mape_pct}%` : "N/A (zeros)"}</td>
                      <td>{m.supports_ci ? "Supported" : "Not supported"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {forecast.diagnostics_json?.warnings?.length > 0 && (
              <ul style={{ paddingLeft: 18, margin: 0, color: "var(--warning)", fontSize: "0.9rem" }}>
                {forecast.diagnostics_json.warnings.map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
            )}
          </div>
        </>
      )}

      {history.length > 0 && (
        <div className="card">
          <h2 className="card-title">Previous Forecasts</h2>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Target</th>
                  <th>Date Col</th>
                  <th>Model</th>
                  <th>Freq</th>
                  <th>Horizon</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {history.map((h) => (
                  <tr key={h.id}>
                    <td>{h.target_column}</td>
                    <td>{h.date_column}</td>
                    <td>{h.model_used}</td>
                    <td>{h.detected_frequency}</td>
                    <td>{h.horizon}</td>
                    <td>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => setForecast(h)}
                      >
                        Load
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

import { useCallback, useEffect, useMemo, useState } from "react";
import { apiRequest } from "../api/client";
import { DatasetSelector } from "../components/common/DatasetSelector";
import { ErrorBanner, LoadingSpinner } from "../components/common/Feedback";
import { SeriesChart } from "../components/common/SeriesChart";

export function ProfilingPage() {
  const [datasetId, setDatasetId] = useState("");
  const [versionId, setVersionId] = useState("");
  const [profile, setProfile] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  // Auto-BI board states (generated dynamically from real dataset columns)
  const [autoGroupChart, setAutoGroupChart] = useState(null);
  const [autoTrendChart, setAutoTrendChart] = useState(null);

  // Column Explorer state
  const [colSearch, setColSearch] = useState("");
  const [colTypeFilter, setColTypeFilter] = useState("all");
  const [selectedColName, setSelectedColName] = useState("");

  // Workbench state
  const [analysisType, setAnalysisType] = useState("groupby");
  const [groupBy, setGroupBy] = useState("");
  const [dateCol, setDateCol] = useState("");
  const [metric, setMetric] = useState("");
  const [aggregation, setAggregation] = useState("sum");
  const [frequency, setFrequency] = useState("M");
  const [chartResult, setChartResult] = useState(null);
  const [analyzing, setAnalyzing] = useState(false);

  const loadAutoInsights = useCallback(async (dsId, verId, cols, rowCount = 0) => {
    setAutoGroupChart(null);
    setAutoTrendChart(null);
    const cat = cols.find(
      (c) =>
        c.inferred_type === "categorical" &&
        !c.is_potential_id &&
        c.unique_count >= 2 &&
        c.unique_count <= 25
    );
    const num = cols.find(
      (c) => c.inferred_type === "numeric" && !c.is_constant && !c.is_potential_id
    );
    const dt = cols.find((c) => c.inferred_type === "datetime" && !c.is_constant);

    const runGroup = () =>
      cat && num
        ? apiRequest(`/datasets/${dsId}/workbench/analyze`, {
            method: "POST",
            body: {
              version_id: verId || null,
              analysis_type: "groupby",
              group_by: cat.column_name,
              metric: num.column_name,
              aggregation: "sum",
              limit: 8,
            },
          })
            .then((res) => setAutoGroupChart(res))
            .catch(() => setAutoGroupChart(null))
        : Promise.resolve();

    const runTrend = () =>
      dt && num
        ? apiRequest(`/datasets/${dsId}/workbench/analyze`, {
            method: "POST",
            body: {
              version_id: verId || null,
              analysis_type: "trend",
              date_column: dt.column_name,
              metric: num.column_name,
              aggregation: "sum",
              frequency: "M",
              limit: 24,
            },
          })
            .then((res) => setAutoTrendChart(res))
            .catch(() => setAutoTrendChart(null))
        : Promise.resolve();

    // Run sequentially on large datasets to avoid loading two DataFrames into RAM at once
    if (rowCount > 50000) {
      await runGroup();
      await runTrend();
    } else {
      await Promise.all([runGroup(), runTrend()]);
    }
  }, []);

  const loadProfile = useCallback(
    async (dsId, verId = "", refresh = false) => {
      if (!dsId) return;
      setLoading(true);
      setError("");
      setChartResult(null);
      try {
        const params = new URLSearchParams();
        if (verId) params.set("version_id", verId);
        if (refresh) params.set("refresh", "true");
        const qs = params.toString() ? `?${params.toString()}` : "";
        const data = await apiRequest(`/datasets/${dsId}/profile${qs}`);
        setProfile(data);
        setVersionId(data.version.id);

        const cols = data.columns || [];
        const cat = cols.find((c) => c.inferred_type === "categorical" && !c.is_potential_id);
        const num = cols.find((c) => c.inferred_type === "numeric" && !c.is_potential_id);
        const dt = cols.find((c) => c.inferred_type === "datetime");

        setGroupBy(cat ? cat.column_name : cols[0]?.column_name || "");
        setMetric(num ? num.column_name : cols[0]?.column_name || "");
        setDateCol(dt ? dt.column_name : "");
        setSelectedColName((prev) =>
          cols.some((c) => c.column_name === prev) ? prev : cols[0]?.column_name || ""
        );
        loadAutoInsights(dsId, data.version.id, cols, data.summary?.row_count || 0);
      } catch (err) {
        setError(err.message || "Failed to load dataset profile.");
      } finally {
        setLoading(false);
      }
    },
    [loadAutoInsights]
  );

  useEffect(() => {
    if (datasetId) {
      loadProfile(datasetId, "");
    }
  }, [datasetId, loadProfile]);

  const handleVersionChange = (nextVersionId) => {
    setVersionId(nextVersionId);
    loadProfile(datasetId, nextVersionId);
  };

  const handleAnalyze = async (e) => {
    e.preventDefault();
    if (!datasetId || !metric) return;
    setAnalyzing(true);
    setError("");
    try {
      const res = await apiRequest(`/datasets/${datasetId}/workbench/analyze`, {
        method: "POST",
        body: {
          version_id: versionId || null,
          analysis_type: analysisType,
          group_by: analysisType === "groupby" ? groupBy : null,
          date_column: analysisType === "trend" ? dateCol : null,
          metric,
          aggregation,
          frequency,
          limit: 15,
        },
      });
      setChartResult(res);
    } catch (err) {
      setError(err.message || "Workbench analysis failed.");
    } finally {
      setAnalyzing(false);
    }
  };

  const columns = useMemo(() => profile?.columns || [], [profile]);
  const numericCols = columns.filter((c) => c.inferred_type === "numeric");
  const dateCols = columns.filter((c) => c.inferred_type === "datetime");

  const filteredExplorerCols = useMemo(() => {
    const q = colSearch.trim().toLowerCase();
    return columns.filter((c) => {
      if (colTypeFilter !== "all" && c.inferred_type !== colTypeFilter) return false;
      if (q && !c.column_name.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [columns, colSearch, colTypeFilter]);

  const inspectedCol =
    columns.find((c) => c.column_name === selectedColName) ||
    filteredExplorerCols[0] ||
    columns[0] ||
    null;

  const inspectedDistribution = useMemo(() => {
    if (!inspectedCol?.stats) return [];
    if (Array.isArray(inspectedCol.stats.histogram) && inspectedCol.stats.histogram.length > 0) {
      return inspectedCol.stats.histogram.map((b) => ({
        label: b.range,
        value: b.count,
      }));
    }
    if (Array.isArray(inspectedCol.stats.top_values)) {
      return inspectedCol.stats.top_values.map((tv) => ({
        label: tv.value,
        value: tv.count,
      }));
    }
    return [];
  }, [inspectedCol]);

  const inspectedCorrelations = useMemo(() => {
    if (!inspectedCol || !profile?.correlations?.matrix?.[inspectedCol.column_name]) {
      return [];
    }
    const row = profile.correlations.matrix[inspectedCol.column_name];
    return Object.entries(row)
      .filter(([colName, val]) => colName !== inspectedCol.column_name && val !== null)
      .map(([colName, val]) => ({ label: colName, value: val }))
      .sort((a, b) => Math.abs(b.value) - Math.abs(a.value))
      .slice(0, 6);
  }, [inspectedCol, profile]);

  return (
    <div>
      <DatasetSelector
        selectedId={datasetId}
        onSelect={(id) => {
          setDatasetId(id);
          setVersionId("");
        }}
        label="Select Dataset to Profile & Analyze"
      />

      <ErrorBanner message={error} />

      {loading && <LoadingSpinner label="Computing statistics and correlations..." />}

      {profile && !loading && (
        <>
          {/* Version selector bar + refresh */}
          <div
            className="card"
            style={{
              padding: "12px 20px",
              display: "flex",
              alignItems: "flex-end",
              justifyContent: "space-between",
              gap: 12,
              flexWrap: "wrap",
            }}
          >
            {profile.versions?.length > 0 && (
              <div>
                <label className="form-label" htmlFor="profile-version-select">
                  Dataset Version
                </label>
                <select
                  id="profile-version-select"
                  className="form-input"
                  style={{ maxWidth: 360 }}
                  value={versionId}
                  onChange={(e) => handleVersionChange(e.target.value)}
                >
                  {profile.versions.map((v) => (
                    <option key={v.id} value={v.id}>
                      v{v.version_number} ({v.version_type}) — {v.row_count.toLocaleString()} rows
                      {v.is_active ? " [Active]" : ""}
                    </option>
                  ))}
                </select>
              </div>
            )}
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => loadProfile(datasetId, versionId, true)}
            >
              Rerun Profile
            </button>
          </div>

          {/* Summary KPI cards */}
          <div className="stats-grid">
            <div className="stat-card">
              <div className="stat-label">Rows</div>
              <div className="stat-value">
                {profile.summary.row_count.toLocaleString()}
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Columns</div>
              <div className="stat-value">{profile.summary.column_count}</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Missing Cells</div>
              <div className="stat-value">{profile.summary.overall_missing_pct}%</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Duplicate Rows</div>
              <div className="stat-value">
                {profile.summary.duplicate_row_count.toLocaleString()}
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Data Quality Score</div>
              <div className="stat-value">{profile.quality_score} / 100</div>
            </div>
          </div>

          {/* Auto-Insights Multi-Chart BI Board */}
          {(autoGroupChart?.series?.length > 0 || autoTrendChart?.series?.length > 0) && (
            <div className="charts-grid-2">
              {autoGroupChart?.series?.length > 0 && (
                <div className="card" style={{ marginBottom: 0 }}>
                  <h2 className="card-title">
                    {autoGroupChart.metric} Share by {autoGroupChart.group_by}
                  </h2>
                  <SeriesChart
                    data={autoGroupChart.series}
                    type="pie"
                    height={260}
                    seriesLabel={autoGroupChart.metric}
                  />
                </div>
              )}
              {autoGroupChart?.series?.length > 0 && (
                <div className="card" style={{ marginBottom: 0 }}>
                  <h2 className="card-title">
                    Top {autoGroupChart.group_by} by Total {autoGroupChart.metric}
                  </h2>
                  <SeriesChart
                    data={autoGroupChart.series}
                    type="horizontalBar"
                    height={260}
                    seriesLabel={autoGroupChart.metric}
                  />
                </div>
              )}
              {autoTrendChart?.series?.length > 0 && (
                <div className="card" style={{ marginBottom: 0, gridColumn: "1 / -1" }}>
                  <h2 className="card-title">
                    {autoTrendChart.metric} Trend Over Time ({autoTrendChart.date_column})
                  </h2>
                  <SeriesChart
                    data={autoTrendChart.series}
                    type="area"
                    height={250}
                    seriesLabel={autoTrendChart.metric}
                  />
                </div>
              )}
            </div>
          )}

          {/* Column Explorer & Distribution Inspector */}
          {inspectedCol && (
            <div className="card">
              <h2 className="card-title">
                Column Explorer &amp; Value Distribution ({columns.length} Columns)
              </h2>
              <div className="explorer-split">
                <div className="explorer-sidebar">
                  <input
                    type="text"
                    className="form-input"
                    style={{ padding: "7px 10px", fontSize: "0.85rem" }}
                    placeholder="Find column..."
                    value={colSearch}
                    onChange={(e) => setColSearch(e.target.value)}
                    aria-label="Find column"
                  />
                  <div className="type-tabs">
                    {["all", "numeric", "categorical", "datetime", "text"].map((t) => (
                      <button
                        key={t}
                        type="button"
                        className={`type-tab${colTypeFilter === t ? " active" : ""}`}
                        onClick={() => setColTypeFilter(t)}
                      >
                        {t === "all" ? `All (${columns.length})` : t}
                      </button>
                    ))}
                  </div>
                  <div className="explorer-list">
                    {filteredExplorerCols.map((c) => (
                      <button
                        key={c.column_name}
                        type="button"
                        className={`explorer-item${
                          inspectedCol.column_name === c.column_name ? " active" : ""
                        }`}
                        onClick={() => setSelectedColName(c.column_name)}
                      >
                        <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                          {c.column_name}
                        </span>
                        <span className="badge" style={{ fontSize: "0.68rem" }}>
                          {c.inferred_type.slice(0, 3)}
                        </span>
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      flexWrap: "wrap",
                      gap: 10,
                      marginBottom: 12,
                    }}
                  >
                    <div>
                      <h3 style={{ margin: 0, fontSize: "1.05rem" }}>{inspectedCol.column_name}</h3>
                      <span style={{ fontSize: "0.84rem", color: "var(--text-muted)" }}>
                        Type: <strong>{inspectedCol.inferred_type}</strong> | Unique values:{" "}
                        <strong>{inspectedCol.unique_count.toLocaleString()}</strong>
                        {inspectedCol.is_potential_id ? " | Potential Unique ID" : ""}
                      </span>
                    </div>
                    <span className="badge">
                      Valid: {(100 - Number(inspectedCol.missing_pct || 0)).toFixed(1)}%
                    </span>
                  </div>

                  <div style={{ marginBottom: 16 }}>
                    <div className="health-bar-track">
                      <div
                        className="health-bar-fill"
                        style={{
                          width: `${Math.max(0, Math.min(100, 100 - Number(inspectedCol.missing_pct || 0)))}%`,
                        }}
                      />
                    </div>
                    <div style={{ fontSize: "0.8rem", color: "var(--text-muted)" }}>
                      Missing cells: {inspectedCol.missing_count.toLocaleString()} ({inspectedCol.missing_pct}%)
                    </div>
                  </div>

                  {inspectedCol.inferred_type === "numeric" && inspectedCol.stats?.mean !== undefined && (
                    <div className="stats-grid" style={{ marginBottom: 16 }}>
                      <div className="stat-card" style={{ padding: 12 }}>
                        <div className="stat-label">Min / Max</div>
                        <div className="stat-value" style={{ fontSize: "1.05rem" }}>
                          {inspectedCol.stats.min} – {inspectedCol.stats.max}
                        </div>
                      </div>
                      <div className="stat-card" style={{ padding: 12 }}>
                        <div className="stat-label">Median / Mean</div>
                        <div className="stat-value" style={{ fontSize: "1.05rem" }}>
                          {inspectedCol.stats.median} / {inspectedCol.stats.mean}
                        </div>
                      </div>
                      <div className="stat-card" style={{ padding: 12 }}>
                        <div className="stat-label">Std Dev</div>
                        <div className="stat-value" style={{ fontSize: "1.05rem" }}>
                          {inspectedCol.stats.std}
                        </div>
                      </div>
                      <div className="stat-card" style={{ padding: 12 }}>
                        <div className="stat-label">Outliers (IQR)</div>
                        <div className="stat-value" style={{ fontSize: "1.05rem" }}>
                          {inspectedCol.stats.outlier_count} ({inspectedCol.stats.outlier_pct}%)
                        </div>
                      </div>
                    </div>
                  )}

                  <div className="charts-grid-2" style={{ marginBottom: 0 }}>
                    {inspectedDistribution.length > 0 && (
                      <div>
                        <h4 style={{ margin: "0 0 8px", fontSize: "0.9rem" }}>
                          {inspectedCol.inferred_type === "numeric"
                            ? "Value Distribution (Buckets)"
                            : "Top Frequent Values"}
                        </h4>
                        <SeriesChart
                          data={inspectedDistribution}
                          type="bar"
                          height={220}
                          seriesLabel="Count"
                        />
                      </div>
                    )}
                    {inspectedCorrelations.length > 0 && (
                      <div>
                        <h4 style={{ margin: "0 0 8px", fontSize: "0.9rem" }}>
                          Strongest Links with {inspectedCol.column_name}
                        </h4>
                        <SeriesChart
                          data={inspectedCorrelations}
                          type="horizontalBar"
                          height={220}
                          seriesLabel="Pearson r"
                        />
                      </div>
                    )}
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* Recommendations & Suggested Questions */}
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))",
              gap: 16,
              marginBottom: 20,
            }}
          >
            <div className="card" style={{ marginBottom: 0 }}>
              <h2 className="card-title">Recommended ML &amp; Forecasting Tasks</h2>
              {(profile.recommendations?.ml_tasks || []).length === 0 ? (
                <p style={{ color: "var(--text-muted)", fontSize: "0.9rem" }}>
                  No standard ML tasks recommended for this dataset shape yet.
                </p>
              ) : (
                <ul style={{ paddingLeft: 18, margin: "0 0 12px" }}>
                  {profile.recommendations.ml_tasks.map((task) => (
                    <li key={task.task_type} style={{ marginBottom: 8 }}>
                      <strong style={{ textTransform: "capitalize" }}>
                        {task.task_type}
                      </strong>
                      {task.recommended_target
                        ? ` (suggested target: ${task.recommended_target})`
                        : ""}
                      <div style={{ fontSize: "0.85rem", color: "var(--text-muted)" }}>
                        {task.reason}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
              {profile.recommendations?.forecasting && (
                <div style={{ fontSize: "0.88rem", color: "var(--text-muted)" }}>
                  <strong>Forecasting:</strong>{" "}
                  {profile.recommendations.forecasting.reason}
                </div>
              )}
            </div>

            <div className="card" style={{ marginBottom: 0 }}>
              <h2 className="card-title">Suggested Business Questions</h2>
              <ul style={{ paddingLeft: 18, margin: 0 }}>
                {(profile.recommendations?.suggested_questions || []).map(
                  (q, idx) => (
                    <li key={idx} style={{ marginBottom: 8, fontSize: "0.92rem" }}>
                      {q}
                    </li>
                  )
                )}
              </ul>
            </div>
          </div>

          {/* Analytics Workbench */}
          <div className="card">
            <h2 className="card-title">Data Analytics Workbench</h2>
            <form onSubmit={handleAnalyze}>
              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))",
                  gap: 12,
                  marginBottom: 14,
                }}
              >
                <div>
                  <label className="form-label" htmlFor="wb-type">
                    Analysis Type
                  </label>
                  <select
                    id="wb-type"
                    className="form-input"
                    value={analysisType}
                    onChange={(e) => setAnalysisType(e.target.value)}
                  >
                    <option value="groupby">Group-Wise Comparison</option>
                    <option value="trend" disabled={dateCols.length === 0}>
                      Time-Trend Analysis {dateCols.length === 0 ? "(No date col)" : ""}
                    </option>
                  </select>
                </div>

                {analysisType === "groupby" ? (
                  <div>
                    <label className="form-label" htmlFor="wb-groupby">
                      Group By
                    </label>
                    <select
                      id="wb-groupby"
                      className="form-input"
                      value={groupBy}
                      onChange={(e) => setGroupBy(e.target.value)}
                    >
                      {columns.map((c) => (
                        <option key={c.column_name} value={c.column_name}>
                          {c.column_name}
                        </option>
                      ))}
                    </select>
                  </div>
                ) : (
                  <>
                    <div>
                      <label className="form-label" htmlFor="wb-datecol">
                        Date Column
                      </label>
                      <select
                        id="wb-datecol"
                        className="form-input"
                        value={dateCol}
                        onChange={(e) => setDateCol(e.target.value)}
                      >
                        {dateCols.map((c) => (
                          <option key={c.column_name} value={c.column_name}>
                            {c.column_name}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="form-label" htmlFor="wb-freq">
                        Frequency
                      </label>
                      <select
                        id="wb-freq"
                        className="form-input"
                        value={frequency}
                        onChange={(e) => setFrequency(e.target.value)}
                      >
                        <option value="D">Daily</option>
                        <option value="W">Weekly</option>
                        <option value="M">Monthly</option>
                        <option value="Q">Quarterly</option>
                        <option value="Y">Yearly</option>
                      </select>
                    </div>
                  </>
                )}

                <div>
                  <label className="form-label" htmlFor="wb-metric">
                    Metric Column
                  </label>
                  <select
                    id="wb-metric"
                    className="form-input"
                    value={metric}
                    onChange={(e) => setMetric(e.target.value)}
                  >
                    {(aggregation === "count" ? columns : numericCols.length ? numericCols : columns).map(
                      (c) => (
                        <option key={c.column_name} value={c.column_name}>
                          {c.column_name}
                        </option>
                      )
                    )}
                  </select>
                </div>

                <div>
                  <label className="form-label" htmlFor="wb-agg">
                    Aggregation
                  </label>
                  <select
                    id="wb-agg"
                    className="form-input"
                    value={aggregation}
                    onChange={(e) => setAggregation(e.target.value)}
                  >
                    <option value="sum">Sum</option>
                    <option value="mean">Mean</option>
                    <option value="median">Median</option>
                    <option value="count">Count</option>
                    <option value="min">Min</option>
                    <option value="max">Max</option>
                  </select>
                </div>
              </div>

              <button type="submit" className="btn btn-primary" disabled={analyzing}>
                {analyzing ? "Calculating..." : "Run Analysis"}
              </button>
            </form>

            {chartResult && (
              <div style={{ marginTop: 22 }}>
                <SeriesChart
                  data={chartResult.series}
                  type={chartResult.analysis_type === "groupby" ? "bar" : "line"}
                  height={320}
                />
              </div>
            )}
          </div>

          {/* Column Statistics Table */}
          <div className="card">
            <h2 className="card-title">Column Statistics &amp; Outliers</h2>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Column</th>
                    <th>Type</th>
                    <th>Missing</th>
                    <th>Unique</th>
                    <th>Min</th>
                    <th>Max</th>
                    <th>Mean</th>
                    <th>Median</th>
                    <th>Std Dev</th>
                    <th>Outliers (IQR)</th>
                  </tr>
                </thead>
                <tbody>
                  {columns.map((col) => (
                    <tr key={col.column_name}>
                      <td>{col.column_name}</td>
                      <td>
                        <span className="badge">{col.inferred_type}</span>
                      </td>
                      <td>
                        {col.missing_count} ({col.missing_pct}%)
                      </td>
                      <td>{col.unique_count}</td>
                      <td>{col.stats?.min ?? col.stats?.min_date ?? "—"}</td>
                      <td>{col.stats?.max ?? col.stats?.max_date ?? "—"}</td>
                      <td>{col.stats?.mean ?? "—"}</td>
                      <td>{col.stats?.median ?? "—"}</td>
                      <td>{col.stats?.std ?? "—"}</td>
                      <td>
                        {col.stats?.outlier_count !== undefined
                          ? `${col.stats.outlier_count} (${col.stats.outlier_pct}%)`
                          : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Top Correlations */}
          <div className="card">
            <h2 className="card-title">Strongest Numeric Correlations (Pearson)</h2>
            {(profile.correlations?.top_pairs || []).length === 0 ? (
              <p style={{ color: "var(--text-muted)", fontSize: "0.9rem" }}>
                At least 2 non-constant numeric columns are required for correlation analysis.
              </p>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Column A</th>
                      <th>Column B</th>
                      <th>Correlation (r)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {profile.correlations.top_pairs.map((pair, idx) => (
                      <tr key={idx}>
                        <td>{pair.column_a}</td>
                        <td>{pair.column_b}</td>
                        <td>{pair.correlation}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}

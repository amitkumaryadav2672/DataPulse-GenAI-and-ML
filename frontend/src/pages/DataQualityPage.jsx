import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Download } from "lucide-react";
import { apiDownload, apiRequest } from "../api/client";
import { DatasetSelector } from "../components/common/DatasetSelector";
import {
  ErrorBanner,
  LoadingSpinner,
  SuccessBanner,
} from "../components/common/Feedback";

export function DataQualityPage() {
  const [datasetId, setDatasetId] = useState("");
  const [versionId, setVersionId] = useState("");
  const [versions, setVersions] = useState([]);
  const [quality, setQuality] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  // Cleaning selection state
  const [dropDuplicates, setDropDuplicates] = useState(true);
  const [dropConstantCols, setDropConstantCols] = useState(true);
  const [fillNumeric, setFillNumeric] = useState(true);
  const [numericStrategy, setNumericStrategy] = useState("median");
  const [fillCategorical, setFillCategorical] = useState(true);
  const [categoricalStrategy, setCategoricalStrategy] = useState("mode");
  const [normalizeCategories, setNormalizeCategories] = useState(false);
  const [clipOutliers, setClipOutliers] = useState(false);
  const [dropMissingRows, setDropMissingRows] = useState(false);

  const [preview, setPreview] = useState(null);
  const [previewing, setPreviewing] = useState(false);
  const [applying, setApplying] = useState(false);

  const loadQualityAndVersions = useCallback(async (dsId, verId = "") => {
    if (!dsId) return;
    setLoading(true);
    setError("");
    setPreview(null);
    try {
      const qs = verId ? `?version_id=${verId}` : "";
      const [qData, vData] = await Promise.all([
        apiRequest(`/datasets/${dsId}/quality${qs}`),
        apiRequest(`/datasets/${dsId}/versions`),
      ]);
      setQuality(qData);
      setVersions(vData);
      setVersionId(qData.version.id);
    } catch (err) {
      setError(err.message || "Failed to load data quality report.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (datasetId) {
      loadQualityAndVersions(datasetId, "");
    }
  }, [datasetId, loadQualityAndVersions]);

  const buildOperations = () => {
    const ops = [];
    if (dropDuplicates) ops.push({ operation: "drop_duplicates" });
    if (dropConstantCols) ops.push({ operation: "drop_constant_columns" });
    if (fillNumeric) {
      ops.push({ operation: "fill_numeric_missing", strategy: numericStrategy });
    }
    if (fillCategorical) {
      ops.push({
        operation: "fill_categorical_missing",
        strategy: categoricalStrategy,
      });
    }
    if (normalizeCategories) ops.push({ operation: "normalize_categories" });
    if (clipOutliers) ops.push({ operation: "clip_outliers_iqr" });
    if (dropMissingRows) ops.push({ operation: "drop_rows_with_missing" });
    return ops;
  };

  const handlePreview = async () => {
    const ops = buildOperations();
    if (ops.length === 0) {
      setError("Select at least one cleaning operation to preview.");
      return;
    }
    setPreviewing(true);
    setError("");
    setSuccess("");
    try {
      const res = await apiRequest(`/datasets/${datasetId}/clean/preview`, {
        method: "POST",
        body: { version_id: versionId || null, operations: ops },
      });
      setPreview(res);
    } catch (err) {
      setError(err.message || "Failed to preview cleaning.");
    } finally {
      setPreviewing(false);
    }
  };

  const handleApply = async () => {
    const ops = buildOperations();
    if (ops.length === 0) {
      setError("Select at least one cleaning operation to apply.");
      return;
    }
    setApplying(true);
    setError("");
    setSuccess("");
    try {
      const res = await apiRequest(`/datasets/${datasetId}/clean/apply`, {
        method: "POST",
        body: { version_id: versionId || null, operations: ops },
      });
      setSuccess(
        `Saved cleaned version v${res.new_version.version_number} (New Quality Score: ${res.quality_score}/100). Original upload remains untouched.`
      );
      await loadQualityAndVersions(datasetId, res.new_version.id);
    } catch (err) {
      setError(err.message || "Failed to apply cleaning.");
    } finally {
      setApplying(false);
    }
  };

  const handleActivateVersion = async (targetVersionId) => {
    setError("");
    setSuccess("");
    try {
      const activated = await apiRequest(
        `/datasets/${datasetId}/versions/${targetVersionId}/activate`,
        { method: "POST" }
      );
      setSuccess(`Version v${activated.version_number} is now active.`);
      await loadQualityAndVersions(datasetId, activated.id);
    } catch (err) {
      setError(err.message || "Failed to switch active version.");
    }
  };

  const handleDownloadVersion = async () => {
    setError("");
    try {
      const verNum = quality?.version?.version_number || 1;
      const qs = versionId ? `?version_id=${versionId}` : "";
      await apiDownload(
        `/datasets/${datasetId}/download${qs}`,
        `datapulse-${quality?.dataset_name || datasetId}-v${verNum}.csv`
      );
    } catch (err) {
      setError(err.message || "Failed to download dataset version.");
    }
  };

  const potentialGain = quality
    ? Math.max(0, Number((100 - Number(quality.quality_score)).toFixed(2)))
    : 0;
  const columnIssues = quality?.summary?.column_issues || [];

  return (
    <div>
      <DatasetSelector
        selectedId={datasetId}
        onSelect={(id) => {
          setDatasetId(id);
          setVersionId("");
        }}
        label="Select Dataset for Quality & Cleaning"
      />

      <ErrorBanner message={error} />
      <SuccessBanner message={success} />

      {loading && <LoadingSpinner label="Evaluating data quality rules..." />}

      {quality && !loading && (
        <>
          <div className="stats-grid">
            <div className="stat-card">
              <div className="stat-label">Quality Score</div>
              <div className="stat-value">{quality.quality_score} / 100</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Improvable By</div>
              <div className="stat-value" style={{ color: potentialGain > 0 ? "var(--primary)" : "var(--success)" }}>
                +{potentialGain} pts
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Active / Inspected Version</div>
              <div className="stat-value" style={{ fontSize: "1.25rem" }}>
                v{quality.version.version_number} ({quality.version.version_type})
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Duplicate Rows</div>
              <div className="stat-value">
                {quality.duplicate_row_count.toLocaleString()}
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Overall Missing %</div>
              <div className="stat-value">{quality.summary.overall_missing_pct}%</div>
            </div>
          </div>

          {/* Visual Data Quality Issue Cards */}
          {columnIssues.length > 0 && (
            <div className="card">
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: 10,
                  marginBottom: 14,
                  flexWrap: "wrap",
                }}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <AlertTriangle size={18} style={{ color: "var(--warning)" }} aria-hidden="true" />
                  <h2 className="card-title" style={{ margin: 0 }}>
                    Data Quality Issues Detected ({columnIssues.length})
                  </h2>
                </div>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={handleDownloadVersion}
                >
                  <Download size={14} aria-hidden="true" /> Download v{quality.version.version_number} CSV
                </button>
              </div>
              <div className="issue-grid">
                {columnIssues.map((iss, idx) => (
                  <div
                    key={`${iss.column}-${iss.issue_type}-${idx}`}
                    className={`issue-card${
                      iss.severity === "medium"
                        ? " issue-card-medium"
                        : iss.severity === "low"
                        ? " issue-card-low"
                        : ""
                    }`}
                  >
                    <div className="issue-card-title">{iss.issue_type}</div>
                    <div style={{ fontSize: "0.84rem", fontWeight: 600 }}>
                      Column: {iss.column}
                    </div>
                    <div className="issue-card-detail">{iss.detail}</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Score Deductions */}
          <div className="card">
            <h2 className="card-title">Quality Score Deduction Breakdown</h2>
            {quality.deductions.length === 0 ? (
              <p style={{ color: "var(--success)", fontWeight: 500, margin: 0 }}>
                No quality deductions found! Score is 100 / 100.
              </p>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Rule</th>
                      <th>Target</th>
                      <th>Penalty</th>
                      <th>Explanation</th>
                    </tr>
                  </thead>
                  <tbody>
                    {quality.deductions.map((d, idx) => (
                      <tr key={idx}>
                        <td>
                          <span className="badge">{d.rule}</span>
                        </td>
                        <td>{d.target}</td>
                        <td style={{ color: "var(--danger)", fontWeight: 600 }}>
                          -{d.penalty}
                        </td>
                        <td style={{ whiteSpace: "normal" }}>{d.reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Version History */}
          {versions.length > 0 && (
            <div className="card">
              <h2 className="card-title">Dataset Versions (Original Preserved)</h2>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Version</th>
                      <th>Type</th>
                      <th>Rows × Cols</th>
                      <th>Status</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {versions.map((v) => (
                      <tr key={v.id}>
                        <td>v{v.version_number}</td>
                        <td>
                          <span className="badge">{v.version_type}</span>
                        </td>
                        <td>
                          {v.row_count.toLocaleString()} × {v.column_count}
                        </td>
                        <td>{v.is_active ? "Active" : "Saved"}</td>
                        <td style={{ display: "flex", gap: 8 }}>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => loadQualityAndVersions(datasetId, v.id)}
                          >
                            Inspect
                          </button>
                          {!v.is_active && (
                            <button
                              type="button"
                              className="btn btn-primary btn-sm"
                              onClick={() => handleActivateVersion(v.id)}
                            >
                              Set Active
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Non-Destructive Cleaning Builder */}
          <div className="card">
            <h2 className="card-title">Non-Destructive Data Cleaning</h2>
            <p style={{ color: "var(--text-muted)", fontSize: "0.9rem" }}>
              Preview changes before saving. Applying creates a new cleaned version
              without overwriting your original uploaded dataset.
            </p>

            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))",
                gap: 14,
                marginBottom: 18,
              }}
            >
              <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <input
                  type="checkbox"
                  checked={dropDuplicates}
                  onChange={(e) => setDropDuplicates(e.target.checked)}
                />
                Remove duplicate rows
              </label>

              <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <input
                  type="checkbox"
                  checked={dropConstantCols}
                  onChange={(e) => setDropConstantCols(e.target.checked)}
                />
                Drop constant (zero-variance) columns
              </label>

              <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <input
                  type="checkbox"
                  checked={clipOutliers}
                  onChange={(e) => setClipOutliers(e.target.checked)}
                />
                Clip numeric outliers (1.5 × IQR fences)
              </label>

              <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <input
                  type="checkbox"
                  checked={normalizeCategories}
                  onChange={(e) => setNormalizeCategories(e.target.checked)}
                />
                Normalize category casing &amp; whitespace
              </label>

              <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <input
                  type="checkbox"
                  checked={dropMissingRows}
                  onChange={(e) => setDropMissingRows(e.target.checked)}
                />
                Drop rows with missing values
              </label>

              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <input
                  type="checkbox"
                  checked={fillNumeric}
                  onChange={(e) => setFillNumeric(e.target.checked)}
                />
                <span>Impute numeric missing:</span>
                <select
                  className="form-input"
                  style={{ width: 120, padding: "4px 8px" }}
                  value={numericStrategy}
                  onChange={(e) => setNumericStrategy(e.target.value)}
                  disabled={!fillNumeric}
                >
                  <option value="median">Median</option>
                  <option value="mean">Mean</option>
                  <option value="zero">Zero</option>
                </select>
              </div>

              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <input
                  type="checkbox"
                  checked={fillCategorical}
                  onChange={(e) => setFillCategorical(e.target.checked)}
                />
                <span>Impute categorical missing:</span>
                <select
                  className="form-input"
                  style={{ width: 120, padding: "4px 8px" }}
                  value={categoricalStrategy}
                  onChange={(e) => setCategoricalStrategy(e.target.value)}
                  disabled={!fillCategorical}
                >
                  <option value="mode">Mode</option>
                  <option value="unknown">&quot;Unknown&quot;</option>
                </select>
              </div>
            </div>

            <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={handlePreview}
                disabled={previewing || applying}
              >
                {previewing ? "Simulating..." : "Preview Cleaning"}
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={handleApply}
                disabled={previewing || applying}
              >
                {applying ? "Saving New Version..." : "Apply & Save Cleaned Version"}
              </button>
            </div>

            {preview && (
              <div
                style={{
                  marginTop: 22,
                  padding: 16,
                  background: "var(--surface-muted)",
                  borderRadius: 8,
                  border: "1px solid var(--border)",
                }}
              >
                <h3 style={{ margin: "0 0 12px", fontSize: "1rem" }}>
                  Cleaning Preview Summary
                </h3>
                <div className="stats-grid" style={{ marginBottom: 14 }}>
                  <div className="stat-card">
                    <div className="stat-label">Rows</div>
                    <div className="stat-value" style={{ fontSize: "1.2rem" }}>
                      {preview.rows_before} → {preview.rows_after}
                    </div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-label">Missing Cells</div>
                    <div className="stat-value" style={{ fontSize: "1.2rem" }}>
                      {preview.missing_cells_before} → {preview.missing_cells_after}
                    </div>
                  </div>
                  <div className="stat-card">
                    <div className="stat-label">Projected Quality Score</div>
                    <div className="stat-value" style={{ fontSize: "1.2rem" }}>
                      {preview.quality_score_before} → {preview.quality_score_after}
                    </div>
                  </div>
                </div>
                <p style={{ fontSize: "0.88rem", color: "var(--text-muted)", margin: 0 }}>
                  Duplicates removed: {preview.duplicates_removed} | Dropped columns:{" "}
                  {preview.dropped_columns.length
                    ? preview.dropped_columns.join(", ")
                    : "None"}{" "}
                  | Outliers clipped: {preview.outliers_clipped}
                </p>
                {preview.warnings?.length > 0 && (
                  <ul style={{ marginTop: 10, marginBottom: 0, paddingLeft: 18, color: "var(--warning)", fontSize: "0.86rem" }}>
                    {preview.warnings.map((w, idx) => (
                      <li key={idx}>{w}</li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}

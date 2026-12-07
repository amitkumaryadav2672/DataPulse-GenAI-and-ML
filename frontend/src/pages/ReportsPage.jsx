import { useCallback, useEffect, useState } from "react";
import { apiDownload, apiFetchText, apiRequest } from "../api/client";
import { DatasetSelector } from "../components/common/DatasetSelector";
import {
  EmptyState,
  ErrorBanner,
  LoadingSpinner,
  SuccessBanner,
} from "../components/common/Feedback";
import { formatUserDate, getPreferences } from "../utils/preferences";

export function ReportsPage() {
  const [datasetId, setDatasetId] = useState("");
  const [versionId, setVersionId] = useState("");
  const [versions, setVersions] = useState([]);
  const [title, setTitle] = useState("");
  const [format, setFormat] = useState("markdown");
  const [reports, setReports] = useState([]);
  const [selectedReport, setSelectedReport] = useState(null);
  const [reportContent, setReportContent] = useState("");
  const [loading, setLoading] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const dateFormat = getPreferences().dateFormat;

  const loadReports = useCallback(async (dsId) => {
    setLoading(true);
    setError("");
    try {
      const qs = dsId ? `?dataset_id=${dsId}&limit=25` : "?limit=25";
      const [list, verList] = await Promise.all([
        apiRequest(`/reports${qs}`),
        dsId ? apiRequest(`/datasets/${dsId}/versions`).catch(() => []) : Promise.resolve([]),
      ]);
      setReports(list || []);
      setVersions(Array.isArray(verList) ? verList : []);
    } catch (err) {
      setError(err.message || "Failed to load reports.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadReports(datasetId);
  }, [datasetId, loadReports]);

  const handleGenerate = async (e) => {
    e.preventDefault();
    if (!datasetId) return;
    setGenerating(true);
    setError("");
    setSuccess("");
    try {
      const created = await apiRequest("/reports/generate", {
        method: "POST",
        body: {
          dataset_id: datasetId,
          version_id: versionId || null,
          title: title.trim() || null,
          format,
        },
      });
      setSelectedReport(created);
      setReportContent("");
      setTitle("");
      setSuccess(
        `Generated "${created.title}" — Factuality check: ${
          created.factuality_passed ? "PASSED" : "FAILED"
        }.`
      );
      await loadReports(datasetId);
    } catch (err) {
      setError(err.message || "Failed to generate report.");
    } finally {
      setGenerating(false);
    }
  };

  const handleDownload = async (rep) => {
    setError("");
    try {
      const ext = rep.format === "pdf" ? "pdf" : rep.format === "json" ? "json" : "md";
      await apiDownload(`/reports/${rep.id}/download`, `datapulse-report-${rep.id}.${ext}`);
    } catch (err) {
      setError(err.message || "Download failed.");
    }
  };

  const handleInspectReport = async (rep) => {
    setSelectedReport(rep);
    setError("");
    if (rep.format === "pdf") {
      setReportContent("");
      return;
    }
    try {
      const content = await apiFetchText(`/reports/${rep.id}/download`);
      setReportContent(content);
    } catch (err) {
      setReportContent("");
      setError(err.message || "Failed to load report preview.");
    }
  };

  return (
    <div>
      <DatasetSelector
        selectedId={datasetId}
        onSelect={(id) => {
          setDatasetId(id);
          setVersionId("");
        }}
        label="Select Dataset for Business Report"
      />

      <ErrorBanner message={error} />
      <SuccessBanner message={success} />

      {datasetId && (
        <div className="card">
          <h2 className="card-title">Generate Factuality-Verified Business Report</h2>
          <p style={{ color: "var(--text-muted)", fontSize: "0.88rem" }}>
            Compiles complete column statistics, quality improvement points, ML leaderboard,
            feature importance, and forecasts in simple English strictly from verified backend calculations.
          </p>
          <form onSubmit={handleGenerate}>
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))",
                gap: 14,
                marginBottom: 14,
              }}
            >
              <div>
                <label className="form-label" htmlFor="rep-title">
                  Report Title (optional)
                </label>
                <input
                  id="rep-title"
                  type="text"
                  className="form-input"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="Executive Analytics Report"
                  maxLength={255}
                />
              </div>
              <div>
                <label className="form-label" htmlFor="rep-format">
                  Format
                </label>
                <select
                  id="rep-format"
                  className="form-input"
                  value={format}
                  onChange={(e) => setFormat(e.target.value)}
                >
                  <option value="markdown">Markdown (.md)</option>
                  <option value="json">Structured JSON (.json)</option>
                  <option value="pdf">Simple English PDF (.pdf)</option>
                </select>
              </div>
              {versions.length > 1 && (
                <div>
                  <label className="form-label" htmlFor="rep-version">
                    Dataset Version
                  </label>
                  <select
                    id="rep-version"
                    className="form-input"
                    value={versionId}
                    onChange={(e) => setVersionId(e.target.value)}
                  >
                    <option value="">Active Version (Default)</option>
                    {versions.map((v) => (
                      <option key={v.id} value={v.id}>
                        v{v.version_number} ({v.version_type})
                      </option>
                    ))}
                  </select>
                </div>
              )}
            </div>

            <button type="submit" className="btn btn-primary" disabled={generating}>
              {generating ? "Compiling & Verifying Numbers..." : "Generate Report"}
            </button>
          </form>
        </div>
      )}

      {selectedReport && (
        <div className="card">
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              marginBottom: 12,
            }}
          >
            <h2 className="card-title" style={{ margin: 0 }}>
              Factuality Audit: {selectedReport.title}
            </h2>
            <span className="badge">
              {selectedReport.factuality_passed ? "Factuality Passed" : "Review Needed"}
            </span>
          </div>

          <p style={{ fontSize: "0.9rem", color: "var(--text-muted)" }}>
            Verified {selectedReport.factuality_report_json?.matched_count} of{" "}
            {selectedReport.factuality_report_json?.total_checked} backend metrics in the
            generated output.
          </p>

          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Metric</th>
                  <th>Backend Value</th>
                  <th>Verified in Report</th>
                </tr>
              </thead>
              <tbody>
                {(selectedReport.factuality_report_json?.checks || []).map((c, idx) => (
                  <tr key={idx}>
                    <td>{c.metric}</td>
                    <td>{String(c.expected)}</td>
                    <td>{c.matched ? "Matched" : "Mismatch"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {selectedReport?.format === "pdf" && (
            <div
              style={{
                marginTop: 18,
                padding: "14px 16px",
                background: "var(--surface-muted)",
                border: "1px solid var(--border)",
                borderRadius: 8,
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: 12,
                flexWrap: "wrap",
              }}
            >
              <span style={{ fontSize: "0.9rem", color: "var(--text)" }}>
                PDF report ready — click Download PDF to open or save.
              </span>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => handleDownload(selectedReport)}
              >
                Download PDF
              </button>
            </div>
          )}

          {reportContent && (
            <div style={{ marginTop: 18 }}>
              <h3 style={{ fontSize: "0.95rem", marginBottom: 8 }}>Report Preview</h3>
              <pre
                style={{
                  background: "var(--surface-muted)",
                  border: "1px solid var(--border)",
                  borderRadius: 8,
                  padding: 14,
                  maxHeight: 380,
                  overflow: "auto",
                  fontSize: "0.84rem",
                  whiteSpace: "pre-wrap",
                }}
              >
                {reportContent}
              </pre>
            </div>
          )}
        </div>
      )}

      <div className="card">
        <h2 className="card-title">Generated Reports</h2>
        {loading ? (
          <LoadingSpinner label="Loading reports..." />
        ) : reports.length === 0 ? (
          <EmptyState
            title="No reports generated yet"
            description="Generate your first report above to verify and download insights."
          />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Title</th>
                  <th>Format</th>
                  <th>Factuality</th>
                  <th>Generated</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {reports.map((rep) => (
                  <tr key={rep.id}>
                    <td>{rep.title}</td>
                    <td>
                      <span className="badge">{rep.format.toUpperCase()}</span>
                    </td>
                    <td>{rep.factuality_passed ? "Passed" : "Failed"}</td>
                    <td>{formatUserDate(rep.created_at, dateFormat)}</td>
                    <td style={{ display: "flex", gap: 8 }}>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => handleInspectReport(rep)}
                      >
                        Audit &amp; Preview
                      </button>
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        onClick={() => handleDownload(rep)}
                      >
                        Download
                      </button>
                    </td>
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

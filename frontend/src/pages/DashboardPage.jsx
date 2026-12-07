import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { apiRequest } from "../api/client";
import {
  EmptyState,
  ErrorBanner,
  LoadingSpinner,
} from "../components/common/Feedback";
import { SeriesChart } from "../components/common/SeriesChart";
import { formatUserDate, getPreferences } from "../utils/preferences";

export function DashboardPage() {
  const [datasets, setDatasets] = useState([]);
  const [total, setTotal] = useState(0);
  const [evalData, setEvalData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const [dsRes, evalRes] = await Promise.all([
          apiRequest("/datasets?limit=50&offset=0"),
          apiRequest("/evaluations/results"),
        ]);
        if (active) {
          setDatasets(dsRes.items || []);
          setTotal(dsRes.total || 0);
          setEvalData(evalRes || null);
        }
      } catch (err) {
        if (active) {
          setError(err.message || "Failed to load workspace summary.");
        }
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, []);

  const evalSummary = evalData?.summary || null;
  const totalRows =
    evalSummary?.total_rows_indexed ??
    datasets.reduce((acc, item) => acc + (item.row_count || 0), 0);
  const dateFormat = getPreferences().dateFormat;

  const formatCounts = Object.entries(
    datasets.reduce((acc, d) => {
      const key = (d.file_format || "unknown").toUpperCase();
      acc[key] = (acc[key] || 0) + 1;
      return acc;
    }, {})
  ).map(([label, value]) => ({ label, value }));

  const rowComparison = datasets.slice(0, 6).map((d) => ({
    label: d.name.length > 16 ? `${d.name.slice(0, 14)}…` : d.name,
    value: d.row_count || 0,
  }));

  return (
    <div>
      <ErrorBanner message={error} />

      {loading ? (
        <LoadingSpinner label="Loading workspace summary..." />
      ) : (
        <>
          <div className="stats-grid">
            <div className="stat-card">
              <div className="stat-label">Uploaded Datasets</div>
              <div className="stat-value">{total}</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Total Rows Indexed</div>
              <div className="stat-value">{totalRows.toLocaleString()}</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">ML Runs</div>
              <div className="stat-value">{evalSummary?.total_ml_runs ?? 0}</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Forecasts</div>
              <div className="stat-value">{evalSummary?.total_forecasts ?? 0}</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">AI Queries</div>
              <div className="stat-value">{evalSummary?.total_nl_queries ?? 0}</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">Verified Reports</div>
              <div className="stat-value">{evalSummary?.total_reports ?? 0}</div>
            </div>
          </div>

          {datasets.length > 0 && (
            <div className="charts-grid-2">
              <div className="card" style={{ marginBottom: 0 }}>
                <h2 className="card-title">Datasets by Format</h2>
                <SeriesChart data={formatCounts} type="pie" height={230} seriesLabel="Datasets" />
              </div>
              <div className="card" style={{ marginBottom: 0 }}>
                <h2 className="card-title">Rows Indexed per Dataset</h2>
                <SeriesChart data={rowComparison} type="bar" height={230} seriesLabel="Rows" />
              </div>
            </div>
          )}

          <div className="card">
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                marginBottom: 14,
              }}
            >
              <h2 className="card-title" style={{ margin: 0 }}>
                Recent Datasets
              </h2>
              <Link to="/datasets" className="btn btn-primary btn-sm">
                Upload / Manage Datasets
              </Link>
            </div>

            {datasets.length === 0 ? (
              <EmptyState
                title="No datasets uploaded yet"
                description="Upload a CSV or Excel (.xlsx) file to profile data, train ML models, forecast trends, and ask AI questions."
                action={
                  <Link to="/datasets" className="btn btn-primary">
                    Upload Your First Dataset
                  </Link>
                }
              />
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Name</th>
                      <th>Format</th>
                      <th>Rows</th>
                      <th>Columns</th>
                      <th>Status</th>
                      <th>Uploaded</th>
                    </tr>
                  </thead>
                  <tbody>
                    {datasets.slice(0, 5).map((ds) => (
                      <tr key={ds.id}>
                        <td>{ds.name}</td>
                        <td>
                          <span className="badge">{ds.file_format.toUpperCase()}</span>
                        </td>
                        <td>{ds.row_count.toLocaleString()}</td>
                        <td>{ds.column_count}</td>
                        <td>{ds.status}</td>
                        <td>{formatUserDate(ds.created_at, dateFormat)}</td>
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

import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { apiRequest } from "../../api/client";
import { EmptyState, ErrorBanner, LoadingSpinner } from "./Feedback";

export function DatasetSelector({ selectedId, onSelect, label = "Select Dataset" }) {
  const [datasets, setDatasets] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;
  const selectedIdRef = useRef(selectedId);
  selectedIdRef.current = selectedId;

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const res = await apiRequest("/datasets?limit=100&offset=0");
        const items = res.items || [];
        if (active) {
          setDatasets(items);
          if (!selectedIdRef.current && items.length > 0) {
            onSelectRef.current(items[0].id);
          }
        }
      } catch (err) {
        if (active) setError(err.message || "Failed to load datasets.");
      } finally {
        if (active) setLoading(false);
      }
    }
    load();
    return () => {
      active = false;
    };
  }, []);

  if (loading) return <LoadingSpinner label="Loading your datasets..." />;
  if (error) return <ErrorBanner message={error} />;

  if (datasets.length === 0) {
    return (
      <div className="card">
        <EmptyState
          title="No datasets uploaded yet"
          description="Upload a CSV or Excel dataset first to run analytics and models."
          action={
            <Link to="/datasets" className="btn btn-primary">
              Go to Datasets
            </Link>
          }
        />
      </div>
    );
  }

  return (
    <div className="card" style={{ padding: "16px 20px" }}>
      <div style={{ maxWidth: 480 }}>
        <label className="form-label" htmlFor="shared-dataset-select">
          {label}
        </label>
        <select
          id="shared-dataset-select"
          className="form-input"
          value={selectedId || ""}
          onChange={(e) => onSelect(e.target.value)}
        >
          {datasets.map((ds) => (
            <option key={ds.id} value={ds.id}>
              {ds.name} ({ds.row_count.toLocaleString()} rows × {ds.column_count} cols)
            </option>
          ))}
        </select>
      </div>
    </div>
  );
}

import { useCallback, useEffect, useRef, useState } from "react";
import { Download, FileSpreadsheet, UploadCloud } from "lucide-react";
import { apiDownload, apiRequest, apiUpload } from "../api/client";
import {
  ConfirmModal,
  EmptyState,
  ErrorBanner,
  LoadingSpinner,
  SuccessBanner,
} from "../components/common/Feedback";

const MAX_SIZE_MB = Number(import.meta.env.VITE_MAX_UPLOAD_SIZE_MB) || 100;
const MAX_SIZE_BYTES = MAX_SIZE_MB * 1024 * 1024;

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function DatasetsPage() {
  const [datasets, setDatasets] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  // Upload form state
  const [selectedFile, setSelectedFile] = useState(null);
  const [datasetName, setDatasetName] = useState("");
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(null);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [dragging, setDragging] = useState(false);
  const fileInputRef = useRef(null);
  const uploadAbortRef = useRef(null);

  // Detail preview state
  const [detail, setDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);

  // Delete confirmation modal state
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    if (!uploading) {
      setElapsedSec(0);
      return undefined;
    }
    const startedAt = Date.now();
    const timer = setInterval(() => {
      setElapsedSec(Math.floor((Date.now() - startedAt) / 1000));
    }, 1000);
    return () => clearInterval(timer);
  }, [uploading]);

  useEffect(() => {
    return () => {
      uploadAbortRef.current?.abort();
    };
  }, []);

  const fetchDatasets = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await apiRequest("/datasets?limit=50&offset=0");
      setDatasets(res.items || []);
    } catch (err) {
      setError(err.message || "Failed to load datasets.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchDatasets();
  }, [fetchDatasets]);

  const validateAndSelectFile = (file) => {
    setError("");
    setSuccess("");
    if (!file) {
      setSelectedFile(null);
      return;
    }
    const lower = file.name.toLowerCase();
    if (!lower.endsWith(".csv") && !lower.endsWith(".xlsx")) {
      setError("Only .csv and .xlsx files are supported.");
      setSelectedFile(null);
      return;
    }
    if (file.size === 0) {
      setError("Selected file is empty (0 bytes).");
      setSelectedFile(null);
      return;
    }
    if (file.size > MAX_SIZE_BYTES) {
      setError(`File exceeds maximum allowed size of ${MAX_SIZE_MB} MB.`);
      setSelectedFile(null);
      return;
    }
    setSelectedFile(file);
  };

  const handleFileChange = (e) => {
    validateAndSelectFile(e.target.files?.[0] || null);
  };

  const handleDrop = (e) => {
    e.preventDefault();
    setDragging(false);
    const dropped = e.dataTransfer?.files?.[0] || null;
    if (dropped) {
      validateAndSelectFile(dropped);
    }
  };

  const handleUpload = async (e) => {
    e.preventDefault();
    setError("");
    setSuccess("");

    if (!selectedFile) {
      setError("Please select a .csv or .xlsx file to upload.");
      return;
    }

    const formData = new FormData();
    formData.append("file", selectedFile);
    if (datasetName.trim()) {
      formData.append("name", datasetName.trim());
    }

    const controller = new AbortController();
    uploadAbortRef.current = controller;
    setUploading(true);
    setUploadProgress({
      phase: "uploading",
      loaded: 0,
      total: selectedFile.size,
      percent: 0,
    });

    try {
      const created = await apiUpload("/datasets/upload", formData, {
        signal: controller.signal,
        onProgress: (progress) => setUploadProgress(progress),
      });
      setUploadProgress({
        phase: "preview",
        loaded: selectedFile.size,
        total: selectedFile.size,
        percent: 100,
      });
      setSuccess(
        `Uploaded "${created.name}" (${created.row_count.toLocaleString()} rows, ${created.column_count} columns).`
      );
      setSelectedFile(null);
      setDatasetName("");
      if (fileInputRef.current) fileInputRef.current.value = "";
      await fetchDatasets();
      await handleInspect(created.id);
    } catch (err) {
      if (err?.isAborted) {
        setError("Upload cancelled.");
      } else {
        setError(err.message || "Dataset upload failed.");
      }
    } finally {
      uploadAbortRef.current = null;
      setUploading(false);
      setUploadProgress(null);
    }
  };

  const handleCancelUpload = () => {
    uploadAbortRef.current?.abort();
  };

  const handleInspect = async (datasetId) => {
    setDetailLoading(true);
    setError("");
    try {
      const res = await apiRequest(`/datasets/${datasetId}`);
      setDetail(res);
    } catch (err) {
      setError(err.message || "Failed to load dataset preview.");
    } finally {
      setDetailLoading(false);
    }
  };

  const handleDownloadCsv = async (ds) => {
    setError("");
    try {
      await apiDownload(`/datasets/${ds.id}/download`, `datapulse-${ds.name || ds.id}.csv`);
    } catch (err) {
      setError(err.message || "Failed to download dataset CSV.");
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    setError("");
    try {
      await apiRequest(`/datasets/${deleteTarget.id}`, { method: "DELETE" });
      if (detail?.id === deleteTarget.id) {
        setDetail(null);
      }
      setSuccess(`Deleted dataset "${deleteTarget.name}".`);
      setDeleteTarget(null);
      await fetchDatasets();
    } catch (err) {
      setError(err.message || "Failed to delete dataset.");
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div>
      <ErrorBanner message={error} />
      <SuccessBanner message={success} />

      <div className="card">
        <h2 className="card-title">Import Spreadsheet or CSV Dataset</h2>
        <p style={{ color: "var(--text-muted)", fontSize: "0.88rem", marginTop: -6 }}>
          Upload any `.csv` or Excel (`.xlsx`) dataset up to {MAX_SIZE_MB} MB to profile, clean, model, forecast, and query.
        </p>
        <form onSubmit={handleUpload}>
          <div
            className={`dropzone${dragging ? " dragging" : ""}`}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={handleDrop}
            onClick={() => fileInputRef.current?.click()}
            style={{ marginBottom: 16 }}
          >
            <UploadCloud size={34} style={{ color: "var(--primary)" }} aria-hidden="true" />
            <div style={{ fontWeight: 600, fontSize: "0.96rem" }}>
              Click or drag file here to upload
            </div>
            <div style={{ fontSize: "0.82rem", color: "var(--text-muted)" }}>
              Supported formats: .xlsx, .csv
            </div>
            <label
              htmlFor="dataset-file-input"
              className="btn btn-primary btn-sm"
              style={{ marginTop: 4 }}
              onClick={(e) => e.stopPropagation()}
            >
              Choose File
            </label>
            <input
              ref={fileInputRef}
              id="dataset-file-input"
              aria-label="CSV or Excel (.xlsx) File"
              type="file"
              accept=".csv,.xlsx"
              onChange={handleFileChange}
              style={{ position: "absolute", width: 1, height: 1, opacity: 0, overflow: "hidden" }}
            />
            {selectedFile && (
              <div className="dropzone-file-pill" onClick={(e) => e.stopPropagation()}>
                <FileSpreadsheet size={15} aria-hidden="true" />
                <span>
                  {selectedFile.name} ({formatBytes(selectedFile.size)})
                </span>
              </div>
            )}
          </div>

          <div
            style={{
              display: "flex",
              alignItems: "flex-end",
              gap: 14,
              flexWrap: "wrap",
            }}
          >
            <div style={{ flex: "1 1 260px" }}>
              <label className="form-label" htmlFor="dataset-name-input">
                Dataset Name (optional)
              </label>
              <input
                id="dataset-name-input"
                type="text"
                className="form-input"
                value={datasetName}
                onChange={(e) => setDatasetName(e.target.value)}
                placeholder="e.g. Monthly Sales 2026"
                maxLength={255}
              />
            </div>

            <button type="submit" className="btn btn-primary" disabled={uploading}>
              {uploading
                ? uploadProgress?.phase === "processing"
                  ? `Processing on server (${elapsedSec}s)...`
                  : uploadProgress?.phase === "preview"
                  ? "Loading preview..."
                  : `Uploading ${uploadProgress?.percent ?? 0}%...`
                : "Upload Dataset"}
            </button>
          </div>

          {selectedFile &&
            selectedFile.name.toLowerCase().endsWith(".xlsx") &&
            selectedFile.size > 5 * 1024 * 1024 &&
            !uploading && (
              <div className="upload-tip">
                Large Excel file ({formatBytes(selectedFile.size)}): server parsing
                may take 15–60s on first upload. Downstream profiling, ML, and
                queries will use a fast cached copy automatically. For even faster
                uploads, export as <code>.csv</code>.
              </div>
            )}

          {uploading && uploadProgress && (
            <div className="upload-progress-box" aria-live="polite">
              <div className="upload-progress-header">
                <span className="upload-progress-label">
                  {uploadProgress.phase === "processing"
                    ? `File uploaded (100%). Validating & indexing rows on server... (${elapsedSec}s)`
                    : uploadProgress.phase === "preview"
                    ? "Loading dataset preview..."
                    : `Uploading file... ${uploadProgress.percent}% (${formatBytes(
                        uploadProgress.loaded
                      )} / ${formatBytes(
                        uploadProgress.total || selectedFile?.size || 0
                      )})`}
                </span>
                {uploadProgress.phase !== "preview" && (
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={handleCancelUpload}
                  >
                    Cancel
                  </button>
                )}
              </div>
              <div
                className="upload-progress-track"
                role="progressbar"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={uploadProgress.percent}
              >
                <div
                  className={`upload-progress-fill${
                    uploadProgress.phase === "processing" ? " indeterminate" : ""
                  }`}
                  style={{ width: `${uploadProgress.percent}%` }}
                />
              </div>
            </div>
          )}
        </form>
      </div>

      <div className="card">
        <h2 className="card-title">Your Datasets</h2>
        {loading ? (
          <LoadingSpinner label="Loading datasets..." />
        ) : datasets.length === 0 ? (
          <EmptyState
            title="No datasets found"
            description="Upload a CSV or Excel file above to get started."
          />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Original File</th>
                  <th>Format</th>
                  <th>Size</th>
                  <th>Rows</th>
                  <th>Columns</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {datasets.map((ds) => (
                  <tr key={ds.id}>
                    <td>{ds.name}</td>
                    <td>{ds.original_filename}</td>
                    <td>
                      <span className="badge">{ds.file_format.toUpperCase()}</span>
                    </td>
                    <td>{formatBytes(ds.file_size_bytes)}</td>
                    <td>{ds.row_count.toLocaleString()}</td>
                    <td>{ds.column_count}</td>
                    <td style={{ display: "flex", gap: 8 }}>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => handleInspect(ds.id)}
                      >
                        Inspect
                      </button>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => handleDownloadCsv(ds)}
                      >
                        <Download size={13} aria-hidden="true" /> CSV
                      </button>
                      <button
                        type="button"
                        className="btn btn-danger btn-sm"
                        onClick={() => setDeleteTarget(ds)}
                      >
                        Delete
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {detailLoading && (
        <div className="card">
          <LoadingSpinner label="Loading dataset columns and sample rows..." />
        </div>
      )}

      {detail && !detailLoading && (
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
              Dataset Preview: {detail.name}
            </h2>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setDetail(null)}
            >
              Close Preview
            </button>
          </div>

          <h3 style={{ fontSize: "0.95rem", marginBottom: 8 }}>
            Detected Columns ({detail.columns.length})
          </h3>
          <div className="table-wrap" style={{ marginBottom: 20 }}>
            <table>
              <thead>
                <tr>
                  <th>#</th>
                  <th>Column Name</th>
                  <th>Inferred Type</th>
                  <th>Missing</th>
                  <th>Unique</th>
                  <th>Flags</th>
                </tr>
              </thead>
              <tbody>
                {detail.columns.map((col) => (
                  <tr key={col.id}>
                    <td>{col.column_index + 1}</td>
                    <td>{col.column_name}</td>
                    <td>
                      <span className="badge">{col.inferred_type}</span>
                    </td>
                    <td>
                      {col.missing_count} ({col.missing_pct}%)
                    </td>
                    <td>{col.unique_count}</td>
                    <td>
                      {col.is_constant ? "Constant " : ""}
                      {col.is_potential_id ? "Potential ID" : ""}
                      {!col.is_constant && !col.is_potential_id ? "—" : ""}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <h3 style={{ fontSize: "0.95rem", marginBottom: 8 }}>
            Sample Rows (First {detail.preview_rows.length})
          </h3>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  {detail.columns.map((col) => (
                    <th key={col.id}>{col.column_name}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {detail.preview_rows.map((row, idx) => (
                  <tr key={idx}>
                    {detail.columns.map((col) => (
                      <td key={col.id}>
                        {row[col.column_name] === null ||
                        row[col.column_name] === undefined
                          ? "—"
                          : String(row[col.column_name])}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <ConfirmModal
        open={Boolean(deleteTarget)}
        title="Delete Dataset"
        message={
          deleteTarget
            ? `Are you sure you want to permanently delete "${deleteTarget.name}"? This cannot be undone.`
            : ""
        }
        confirmLabel="Delete Dataset"
        loading={deleting}
        onConfirm={handleConfirmDelete}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}

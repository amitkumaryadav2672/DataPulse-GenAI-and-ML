import { useState } from "react";

export function ModelPredictionCard({
  leaderboard,
  predictValues,
  predictResult,
  predicting,
  onValueChange,
  onSubmit,
}) {
  const [mode, setMode] = useState("single");
  const [batchJson, setBatchJson] = useState("[]");
  const [batchError, setBatchError] = useState("");

  if (!leaderboard?.artifacts?.length) return null;

  const featureCols = leaderboard.feature_columns_json || [];
  const featureTypes = leaderboard.split_config_json?.feature_types || {};

  const handleBatchSubmit = (e) => {
    e.preventDefault();
    setBatchError("");
    try {
      const parsed = JSON.parse(batchJson);
      if (!Array.isArray(parsed) || parsed.length === 0 || parsed.length > 100) {
        setBatchError("Provide a JSON array of 1 to 100 record objects.");
        return;
      }
      onSubmit(e, parsed);
    } catch {
      setBatchError("Invalid JSON syntax. Example: [{\"col\": 10}]");
    }
  };

  return (
    <div className="card">
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          gap: 10,
          flexWrap: "wrap",
          marginBottom: 14,
        }}
      >
        <h2 className="card-title" style={{ margin: 0 }}>
          Run Prediction on Saved Model ({leaderboard.best_model_name})
        </h2>
        <div style={{ display: "flex", gap: 6 }}>
          <button
            type="button"
            className={`btn btn-sm ${mode === "single" ? "btn-primary" : "btn-secondary"}`}
            onClick={() => setMode("single")}
          >
            Single Record
          </button>
          <button
            type="button"
            className={`btn btn-sm ${mode === "batch" ? "btn-primary" : "btn-secondary"}`}
            onClick={() => {
              if (batchJson === "[]") {
                const sample = {};
                featureCols.forEach((c) => {
                  sample[c] = featureTypes[c] === "numeric" ? 0 : "";
                });
                setBatchJson(JSON.stringify([sample], null, 2));
              }
              setMode("batch");
            }}
          >
            Batch JSON (1–100)
          </button>
        </div>
      </div>

      {mode === "single" ? (
        <form onSubmit={onSubmit}>
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))",
              gap: 12,
              marginBottom: 14,
            }}
          >
            {featureCols.map((col) => (
              <div key={col}>
                <label className="form-label" htmlFor={`pred-${col}`}>
                  {col}{" "}
                  {featureTypes[col] && (
                    <span style={{ color: "var(--text-muted)", fontWeight: 400 }}>
                      ({featureTypes[col]})
                    </span>
                  )}
                </label>
                <input
                  id={`pred-${col}`}
                  type="text"
                  className="form-input"
                  value={predictValues[col] ?? ""}
                  onChange={(e) => onValueChange(col, e.target.value)}
                  placeholder="Value (optional)"
                />
              </div>
            ))}
          </div>
          <button type="submit" className="btn btn-primary" disabled={predicting}>
            {predicting ? "Predicting..." : "Predict"}
          </button>
        </form>
      ) : (
        <form onSubmit={handleBatchSubmit}>
          {batchError && (
            <div className="alert alert-error" role="alert">
              {batchError}
            </div>
          )}
          <div className="form-group">
            <label className="form-label" htmlFor="pred-batch-json">
              JSON Array of Input Records (max 100)
            </label>
            <textarea
              id="pred-batch-json"
              className="form-input"
              rows={5}
              style={{ fontFamily: "ui-monospace, monospace", fontSize: "0.84rem" }}
              value={batchJson}
              onChange={(e) => setBatchJson(e.target.value)}
            />
          </div>
          <button type="submit" className="btn btn-primary" disabled={predicting}>
            {predicting ? "Predicting Batch..." : "Run Batch Prediction"}
          </button>
        </form>
      )}

      {predictResult && (
        <div
          style={{
            marginTop: 14,
            padding: 12,
            background: "var(--surface-muted)",
            borderRadius: 8,
            border: "1px solid var(--border)",
          }}
        >
          {predictResult.predictions?.length === 1 ? (
            <>
              <strong>Prediction:</strong> {String(predictResult.predictions?.[0])}
              {predictResult.probabilities?.[0] && (
                <div style={{ fontSize: "0.86rem", color: "var(--text-muted)", marginTop: 4 }}>
                  Class Probabilities:{" "}
                  {Object.entries(predictResult.probabilities[0])
                    .map(([k, v]) => `${k}: ${(v * 100).toFixed(1)}%`)
                    .join(" | ")}
                </div>
              )}
            </>
          ) : (
            <div>
              <strong>Batch Predictions ({predictResult.predictions?.length || 0} rows):</strong>
              <ul style={{ margin: "6px 0 0", paddingLeft: 18, fontSize: "0.88rem" }}>
                {(predictResult.predictions || []).map((val, idx) => (
                  <li key={idx}>
                    Row {idx + 1}: <strong>{String(val)}</strong>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

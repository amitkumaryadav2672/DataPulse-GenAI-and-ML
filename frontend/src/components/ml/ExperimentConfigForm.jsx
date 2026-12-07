export function ExperimentConfigForm({
  suggestion,
  taskType,
  targetColumn,
  selectionMetric,
  testSize,
  cvFolds,
  randomSeed,
  nClusters,
  selectedFeatures,
  training,
  onTaskChange,
  onTargetChange,
  onSelectionMetricChange,
  onTestSizeChange,
  onCvFoldsChange,
  onRandomSeedChange,
  onNClustersChange,
  onToggleFeature,
  onSubmit,
}) {
  const metricOptions =
    taskType === "regression"
      ? [
          { value: "r2", label: "R² (Higher is better)" },
          { value: "rmse", label: "RMSE (Lower is better)" },
          { value: "mae", label: "MAE (Lower is better)" },
        ]
      : taskType === "classification"
      ? [
          { value: "f1", label: "F1 Score (Weighted)" },
          { value: "accuracy", label: "Accuracy" },
          { value: "precision", label: "Precision" },
          { value: "recall", label: "Recall" },
        ]
      : [{ value: "silhouette", label: "Silhouette Score" }];

  return (
    <div className="card">
      <h2 className="card-title">Configure Experiment</h2>
      <form onSubmit={onSubmit}>
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
            gap: 14,
            marginBottom: 16,
          }}
        >
          <div>
            <label className="form-label" htmlFor="ml-task">
              ML Task
            </label>
            <select
              id="ml-task"
              className="form-input"
              value={taskType}
              onChange={(e) => onTaskChange(e.target.value)}
            >
              <option value="regression">Regression</option>
              <option value="classification">Classification</option>
              <option value="clustering">Clustering (K-Means)</option>
            </select>
          </div>

          {taskType !== "clustering" ? (
            <div>
              <label className="form-label" htmlFor="ml-target">
                Target Column
              </label>
              <select
                id="ml-target"
                className="form-input"
                value={targetColumn}
                onChange={(e) => onTargetChange(e.target.value)}
              >
                {(suggestion.usable_features || []).map((col) => (
                  <option key={col} value={col}>
                    {col}
                  </option>
                ))}
              </select>
            </div>
          ) : (
            <div>
              <label className="form-label" htmlFor="ml-clusters">
                Clusters (k, blank = auto)
              </label>
              <input
                id="ml-clusters"
                type="number"
                min={2}
                max={12}
                className="form-input"
                value={nClusters}
                onChange={(e) => onNClustersChange(e.target.value)}
                placeholder="Auto (2–5)"
              />
            </div>
          )}

          <div>
            <label className="form-label" htmlFor="ml-metric">
              Selection Metric
            </label>
            <select
              id="ml-metric"
              className="form-input"
              value={selectionMetric}
              onChange={(e) => onSelectionMetricChange(e.target.value)}
            >
              {metricOptions.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          {taskType !== "clustering" && (
            <>
              <div>
                <label className="form-label" htmlFor="ml-test-size">
                  Test Split
                </label>
                <select
                  id="ml-test-size"
                  className="form-input"
                  value={testSize}
                  onChange={(e) => onTestSizeChange(Number(e.target.value))}
                >
                  <option value={0.2}>20% Held-out</option>
                  <option value={0.25}>25% Held-out</option>
                  <option value={0.3}>30% Held-out</option>
                </select>
              </div>
              <div>
                <label className="form-label" htmlFor="ml-cv">
                  CV Folds
                </label>
                <input
                  id="ml-cv"
                  type="number"
                  min={2}
                  max={10}
                  className="form-input"
                  value={cvFolds}
                  onChange={(e) => onCvFoldsChange(Number(e.target.value))}
                />
              </div>
            </>
          )}

          <div>
            <label className="form-label" htmlFor="ml-seed">
              Random Seed
            </label>
            <input
              id="ml-seed"
              type="number"
              className="form-input"
              value={randomSeed}
              onChange={(e) => onRandomSeedChange(Number(e.target.value))}
            />
          </div>
        </div>

        {suggestion.usable_features?.length > 0 && (
          <div style={{ marginBottom: 16 }}>
            <div className="form-label">Feature Columns</div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 10 }}>
              {suggestion.usable_features
                .filter((f) => taskType === "clustering" || f !== targetColumn)
                .map((col) => {
                  const checked = selectedFeatures.includes(col);
                  return (
                    <label
                      key={col}
                      className={`feature-chip${checked ? " checked" : ""}`}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={(e) => onToggleFeature(col, e.target.checked)}
                      />
                      {col}
                    </label>
                  );
                })}
            </div>
          </div>
        )}

        <button type="submit" className="btn btn-primary" disabled={training}>
          {training ? "Training & Cross-Validating..." : "Train & Compare Models"}
        </button>
      </form>
    </div>
  );
}

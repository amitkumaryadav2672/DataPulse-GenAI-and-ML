import { useCallback, useEffect, useState } from "react";
import { apiRequest } from "../api/client";
import { DatasetSelector } from "../components/common/DatasetSelector";
import {
  ErrorBanner,
  LoadingSpinner,
  SuccessBanner,
} from "../components/common/Feedback";
import { ExperimentConfigForm } from "../components/ml/ExperimentConfigForm";
import { LeaderboardSection } from "../components/ml/LeaderboardSection";
import { ModelPredictionCard } from "../components/ml/ModelPredictionCard";
import { formatUserDate, getPreferences } from "../utils/preferences";

export function ModelArenaPage() {
  const [datasetId, setDatasetId] = useState("");
  const [versionId, setVersionId] = useState("");
  const [versions, setVersions] = useState([]);
  const [suggestion, setSuggestion] = useState(null);
  const [taskType, setTaskType] = useState("regression");
  const [targetColumn, setTargetColumn] = useState("");
  const [selectionMetric, setSelectionMetric] = useState("r2");
  const [testSize, setTestSize] = useState(0.2);
  const [cvFolds, setCvFolds] = useState(5);
  const [randomSeed, setRandomSeed] = useState(42);
  const [nClusters, setNClusters] = useState("");
  const [selectedFeatures, setSelectedFeatures] = useState([]);

  const [runs, setRuns] = useState([]);
  const [leaderboard, setLeaderboard] = useState(null);
  const [predictValues, setPredictValues] = useState({});
  const [predictResult, setPredictResult] = useState(null);
  const [predicting, setPredicting] = useState(false);
  const [loadingSuggest, setLoadingSuggest] = useState(false);
  const [training, setTraining] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const dateFormat = getPreferences().dateFormat;

  const loadRuns = useCallback(async (dsId) => {
    if (!dsId) return;
    try {
      const list = await apiRequest(`/models/runs?dataset_id=${dsId}&limit=15`);
      setRuns(list || []);
    } catch {
      setRuns([]);
    }
  }, []);

  const loadSuggestion = useCallback(
    async (dsId, verId = "") => {
      if (!dsId) return;
      setLoadingSuggest(true);
      setError("");
      setLeaderboard(null);
      try {
        const qs = verId ? `?version_id=${verId}` : "";
        const [res, verList] = await Promise.all([
          apiRequest(`/models/suggest/${dsId}${qs}`),
          apiRequest(`/datasets/${dsId}/versions`).catch(() => []),
        ]);
        setSuggestion(res);
        setVersions(Array.isArray(verList) ? verList : []);
        setVersionId(res.version_id || verId || "");
        const recTask = res.recommended_task || "regression";
        setTaskType(recTask);
        const matched = (res.tasks || []).find((t) => t.task_type === recTask);
        const defaultTarget = matched?.default_target || res.usable_features?.[0] || "";
        setTargetColumn(defaultTarget);
        setSelectedFeatures(
          (res.usable_features || []).filter((f) => f !== defaultTarget)
        );
        setPredictResult(null);
        setPredictValues({});
        setSelectionMetric(
          recTask === "regression"
            ? "r2"
            : recTask === "classification"
            ? "f1"
            : "silhouette"
        );
        await loadRuns(dsId);
      } catch (err) {
        setError(err.message || "Failed to analyze ML options for this dataset.");
      } finally {
        setLoadingSuggest(false);
      }
    },
    [loadRuns]
  );

  useEffect(() => {
    if (datasetId) {
      loadSuggestion(datasetId, "");
    }
  }, [datasetId, loadSuggestion]);

  const handleVersionChange = (nextVerId) => {
    setVersionId(nextVerId);
    loadSuggestion(datasetId, nextVerId);
  };

  const handleTaskChange = (nextTask) => {
    setTaskType(nextTask);
    const matched = (suggestion?.tasks || []).find((t) => t.task_type === nextTask);
    if (nextTask === "clustering") {
      setTargetColumn("");
      setSelectionMetric("silhouette");
    } else if (nextTask === "regression") {
      setTargetColumn(matched?.default_target || suggestion?.usable_features?.[0] || "");
      setSelectionMetric("r2");
    } else {
      setTargetColumn(matched?.default_target || suggestion?.usable_features?.[0] || "");
      setSelectionMetric("f1");
    }
  };

  const handleToggleFeature = (col, checked) => {
    setSelectedFeatures((prev) =>
      checked ? [...prev, col] : prev.filter((item) => item !== col)
    );
  };

  const handleTrain = async (e) => {
    e.preventDefault();
    setTraining(true);
    setError("");
    setSuccess("");
    setPredictResult(null);
    try {
      const useAsync = (suggestion?.row_count || 0) >= 5000;
      const body = {
        dataset_id: datasetId,
        version_id: versionId || null,
        task_type: taskType,
        target_column: taskType === "clustering" ? null : targetColumn,
        feature_columns:
          selectedFeatures.length > 0
            ? selectedFeatures.filter((f) => f !== targetColumn)
            : null,
        selection_metric: selectionMetric,
        test_size: Number(testSize),
        cv_folds: Number(cvFolds),
        random_seed: Number(randomSeed),
        n_clusters: taskType === "clustering" && nClusters ? Number(nClusters) : null,
        async_mode: useAsync,
      };
      let result = await apiRequest("/models/train", {
        method: "POST",
        body,
      });

      if (result.status === "running") {
        for (let attempt = 0; attempt < 40; attempt += 1) {
          await new Promise((r) => setTimeout(r, 1500));
          result = await apiRequest(`/models/runs/${result.id}/leaderboard`);
          if (result.status !== "running") break;
        }
      }

      if (result.status === "failed") {
        throw new Error(result.error_message || "Background model training failed.");
      }

      setLeaderboard(result);
      setPredictValues({});
      setSuccess(
        `Training complete. Best model (by CV / held-out ${result.selection_metric.toUpperCase()}): ${result.best_model_name}.`
      );
      await loadRuns(datasetId);
    } catch (err) {
      setError(err.message || "Model training failed.");
    } finally {
      setTraining(false);
    }
  };

  const handlePredict = async (e, batchRecords = null) => {
    e.preventDefault();
    if (!leaderboard) return;
    setPredicting(true);
    setError("");
    try {
      let recordsPayload;
      if (Array.isArray(batchRecords)) {
        recordsPayload = batchRecords;
      } else {
        const record = {};
        const featureTypes = leaderboard.split_config_json?.feature_types || {};
        (leaderboard.feature_columns_json || []).forEach((col) => {
          const raw = predictValues[col];
          if (raw !== undefined && raw !== "") {
            if (featureTypes[col] === "categorical") {
              record[col] = String(raw);
            } else {
              const num = Number(raw);
              record[col] = Number.isNaN(num) ? raw : num;
            }
          }
        });
        recordsPayload = [record];
      }
      const res = await apiRequest(`/models/runs/${leaderboard.id}/predict`, {
        method: "POST",
        body: { records: recordsPayload },
      });
      setPredictResult(res);
    } catch (err) {
      setError(err.message || "Prediction failed.");
    } finally {
      setPredicting(false);
    }
  };

  const handleSelectRun = async (runId) => {
    setError("");
    try {
      const res = await apiRequest(`/models/runs/${runId}/leaderboard`);
      setLeaderboard(res);
    } catch (err) {
      setError(err.message || "Failed to load run details.");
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
        label="Select Dataset for Machine Learning"
      />

      {versions.length > 1 && (
        <div className="card" style={{ padding: "12px 20px" }}>
          <label className="form-label" htmlFor="ml-version-select">
            Dataset Version
          </label>
          <select
            id="ml-version-select"
            className="form-input"
            style={{ maxWidth: 360 }}
            value={versionId}
            onChange={(e) => handleVersionChange(e.target.value)}
          >
            {versions.map((v) => (
              <option key={v.id} value={v.id}>
                v{v.version_number} ({v.version_type}) — {v.row_count.toLocaleString()} rows
                {v.is_active ? " [Active]" : ""}
              </option>
            ))}
          </select>
        </div>
      )}

      <ErrorBanner message={error} />
      <SuccessBanner message={success} />

      {loadingSuggest && <LoadingSpinner label="Analyzing candidate ML tasks & features..." />}

      {suggestion && !loadingSuggest && (
        <ExperimentConfigForm
          suggestion={suggestion}
          taskType={taskType}
          targetColumn={targetColumn}
          selectionMetric={selectionMetric}
          testSize={testSize}
          cvFolds={cvFolds}
          randomSeed={randomSeed}
          nClusters={nClusters}
          selectedFeatures={selectedFeatures}
          training={training}
          onTaskChange={handleTaskChange}
          onTargetChange={setTargetColumn}
          onSelectionMetricChange={setSelectionMetric}
          onTestSizeChange={setTestSize}
          onCvFoldsChange={setCvFolds}
          onRandomSeedChange={setRandomSeed}
          onNClustersChange={setNClusters}
          onToggleFeature={handleToggleFeature}
          onSubmit={handleTrain}
        />
      )}

      <LeaderboardSection leaderboard={leaderboard} />

      <ModelPredictionCard
        leaderboard={leaderboard}
        predictValues={predictValues}
        predictResult={predictResult}
        predicting={predicting}
        onValueChange={(col, val) =>
          setPredictValues((prev) => ({ ...prev, [col]: val }))
        }
        onSubmit={handlePredict}
      />

      {runs.length > 0 && (
        <div className="card">
          <h2 className="card-title">Previous Experiment Runs</h2>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Task</th>
                  <th>Target</th>
                  <th>Best Model</th>
                  <th>Metric</th>
                  <th>Status</th>
                  <th>Created</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((r) => (
                  <tr key={r.id}>
                    <td>{r.task_type}</td>
                    <td>{r.target_column || "—"}</td>
                    <td>{r.best_model_name || "—"}</td>
                    <td>{r.selection_metric}</td>
                    <td>{r.status}</td>
                    <td>{formatUserDate(r.created_at, dateFormat)}</td>
                    <td>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => handleSelectRun(r.id)}
                      >
                        View Leaderboard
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

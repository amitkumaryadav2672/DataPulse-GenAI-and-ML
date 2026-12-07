import { useCallback, useEffect, useState } from "react";
import { Send } from "lucide-react";
import { apiRequest } from "../api/client";
import { DatasetSelector } from "../components/common/DatasetSelector";
import { ErrorBanner, LoadingSpinner } from "../components/common/Feedback";
import { SeriesChart } from "../components/common/SeriesChart";
import { formatUserDate, getPreferences } from "../utils/preferences";

export function AnalyticsAssistantPage() {
  const [datasetId, setDatasetId] = useState("");
  const [versionId, setVersionId] = useState("");
  const [versions, setVersions] = useState([]);
  const [suggestedQuestions, setSuggestedQuestions] = useState([]);
  const [question, setQuestion] = useState("");
  const [previousQuestion, setPreviousQuestion] = useState(null);
  const [chatThread, setChatThread] = useState([]);
  const [chartOverride, setChartOverride] = useState({});
  const [history, setHistory] = useState([]);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState("");

  const loadContext = useCallback(async (dsId, verId = "") => {
    if (!dsId) return;
    setError("");
    setChatThread([]);
    setPreviousQuestion(null);
    try {
      const qs = verId ? `?version_id=${verId}` : "";
      const [profile, hist] = await Promise.all([
        apiRequest(`/datasets/${dsId}/profile${qs}`),
        apiRequest(`/analytics/history?dataset_id=${dsId}&limit=15`),
      ]);
      setSuggestedQuestions(profile.recommendations?.suggested_questions || []);
      setVersions(profile.versions || []);
      setVersionId(profile.version?.id || verId || "");
      setHistory(hist || []);
    } catch (err) {
      setError(err.message || "Failed to load assistant context.");
    }
  }, []);

  useEffect(() => {
    if (datasetId) {
      loadContext(datasetId, "");
    }
  }, [datasetId, loadContext]);

  const submitQuestion = async (qText) => {
    const trimmed = qText.trim();
    if (!trimmed || !datasetId) return;
    setAsking(true);
    setError("");
    try {
      const res = await apiRequest("/analytics/ask", {
        method: "POST",
        body: {
          dataset_id: datasetId,
          version_id: versionId || null,
          question: trimmed,
          previous_question: previousQuestion,
        },
      });
      setChatThread((prev) => [...prev, res]);
      setPreviousQuestion(trimmed);
      setQuestion("");
      const hist = await apiRequest(`/analytics/history?dataset_id=${dsIdOr(datasetId)}&limit=15`);
      setHistory(hist || []);
    } catch (err) {
      setError(err.message || "Unable to process analytical question.");
    } finally {
      setAsking(false);
    }
  };

  function dsIdOr(id) {
    return id;
  }

  const handleSubmit = (e) => {
    e.preventDefault();
    submitQuestion(question);
  };

  const dateFormat = getPreferences().dateFormat;

  return (
    <div>
      <DatasetSelector
        selectedId={datasetId}
        onSelect={(id) => {
          setDatasetId(id);
          setVersionId("");
        }}
        label="Select Dataset for AI Analytics Assistant"
      />

      <ErrorBanner message={error} />

      {datasetId && (
        <div className="card">
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "flex-end",
              gap: 12,
              flexWrap: "wrap",
              marginBottom: 8,
            }}
          >
            <div>
              <h2 className="card-title" style={{ marginBottom: 4 }}>
                Ask a Business Question in Plain English
              </h2>
              <p style={{ color: "var(--text-muted)", fontSize: "0.88rem", margin: 0 }}>
                Gemini translates your question into a validated analytical request. Python executes every calculation directly on your dataset.
              </p>
            </div>
            {versions.length > 1 && (
              <div>
                <label className="form-label" htmlFor="ai-version-select">
                  Version
                </label>
                <select
                  id="ai-version-select"
                  className="form-input"
                  value={versionId}
                  onChange={(e) => loadContext(datasetId, e.target.value)}
                >
                  {versions.map((v) => (
                    <option key={v.id} value={v.id}>
                      v{v.version_number} ({v.version_type})
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>

          {suggestedQuestions.length > 0 && (
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8, margin: "12px 0 14px" }}>
              {suggestedQuestions.map((sq, idx) => (
                <button
                  key={idx}
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => submitQuestion(sq)}
                  disabled={asking}
                >
                  {sq}
                </button>
              ))}
            </div>
          )}

          <form onSubmit={handleSubmit} style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
            <input
              type="text"
              className="form-input"
              style={{ flex: "1 1 320px" }}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="e.g. Which group generated the highest total?"
              maxLength={600}
            />
            <button type="submit" className="btn btn-primary" disabled={asking || !question.trim()}>
              <Send size={15} aria-hidden="true" />
              {asking ? "Analyzing..." : "Ask DataPulse"}
            </button>
          </form>
        </div>
      )}

      {asking && <LoadingSpinner label="Interpreting question and computing verified answer..." />}

      {chatThread.length > 0 && (
        <div className="chat-thread">
          {chatThread.map((item, idx) => {
            const rows = item?.result_json?.rows || [];
            const defaultType = item?.result_json?.chart_type || "table";
            const activeType = chartOverride[item.id || idx] || defaultType;
            const topRow = rows[0];
            const hasLabelValue =
              topRow && topRow.label !== undefined && topRow.value !== undefined;

            return (
              <div key={item.id || idx} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                <div className="chat-bubble-user">{item.question}</div>
                <div className="chat-bubble-assistant">
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      marginBottom: 10,
                      gap: 10,
                    }}
                  >
                    <h3 style={{ margin: 0, fontSize: "1rem" }}>Verified Answer</h3>
                    <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                      {(defaultType === "bar" || defaultType === "line") && rows.length > 0 && (
                        <>
                          {["bar", "line", "pie"].map((t) => (
                            <button
                              key={t}
                              type="button"
                              className={`type-tab${activeType === t ? " active" : ""}`}
                              onClick={() =>
                                setChartOverride((prev) => ({ ...prev, [item.id || idx]: t }))
                              }
                            >
                              {t}
                            </button>
                          ))}
                        </>
                      )}
                      <span className="badge">{item.status}</span>
                    </div>
                  </div>

                  <div
                    style={{
                      padding: 13,
                      background: "var(--surface-muted)",
                      borderRadius: 8,
                      border: "1px solid var(--border)",
                      marginBottom: rows.length > 0 ? 16 : 0,
                    }}
                  >
                    {item.explanation}
                  </div>

                  {hasLabelValue && (
                    <div className="stat-card" style={{ marginBottom: 16, maxWidth: 320 }}>
                      <div className="stat-label">
                        Top {item.result_json?.group_by || "Period"} ({item.result_json?.metric || "Metric"})
                      </div>
                      <div className="stat-value" style={{ fontSize: "1.3rem" }}>
                        {topRow.label}: {Number(topRow.value).toLocaleString()}
                      </div>
                    </div>
                  )}

                  {(activeType === "bar" || activeType === "line" || activeType === "pie") &&
                    rows.length > 0 && (
                      <div style={{ marginBottom: 16 }}>
                        <SeriesChart
                          data={rows}
                          type={activeType}
                          height={260}
                          seriesLabel={item.result_json?.metric || "Value"}
                        />
                      </div>
                    )}

                  {rows.length > 0 && (
                    <div className="table-wrap">
                      <table>
                        <thead>
                          <tr>
                            {Object.keys(rows[0]).map((col) => (
                              <th key={col}>{col}</th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {rows.map((r, rIdx) => (
                            <tr key={rIdx}>
                              {Object.keys(rows[0]).map((col) => (
                                <td key={col}>
                                  {r[col] === null || r[col] === undefined ? "—" : String(r[col])}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {history.length > 0 && (
        <div className="card">
          <h2 className="card-title">Query History</h2>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Question</th>
                  <th>Status</th>
                  <th>Latency (ms)</th>
                  <th>Asked At</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {history.map((item) => (
                  <tr key={item.id}>
                    <td style={{ whiteSpace: "normal" }}>{item.question}</td>
                    <td>
                      <span className="badge">{item.status}</span>
                    </td>
                    <td>{item.response_time_ms}</td>
                    <td>{formatUserDate(item.created_at, dateFormat)}</td>
                    <td>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() =>
                          setChatThread((prev) =>
                            prev.some((x) => x.id === item.id) ? prev : [...prev, item]
                          )
                        }
                      >
                        View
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

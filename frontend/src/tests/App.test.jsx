import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../context/AuthContext";
import { AppRoutes } from "../App";

function renderAt(route = "/login") {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>
  );
}

describe("DataPulse Phase 1 Frontend", () => {
  it("redirects unauthenticated user from protected dashboard to login", async () => {
    renderAt("/");
    expect(
      await screen.findByRole("heading", { name: /sign in to datapulse/i })
    ).toBeInTheDocument();
  });

  it("validates login form before calling backend", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    renderAt("/login");

    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));
    expect(
      await screen.findByText(/please enter both email and password/i)
    ).toBeInTheDocument();
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("validates signup password mismatch", async () => {
    renderAt("/signup");

    fireEvent.change(screen.getByLabelText(/full name/i), {
      target: { value: "Jane Doe" },
    });
    fireEvent.change(screen.getByLabelText(/email address/i), {
      target: { value: "jane@test.com" },
    });
    fireEvent.change(screen.getByLabelText(/^password$/i), {
      target: { value: "StrongPass1" },
    });
    fireEvent.change(screen.getByLabelText(/confirm password/i), {
      target: { value: "Different1" },
    });
    fireEvent.click(screen.getByRole("button", { name: /create account/i }));

    expect(await screen.findByText(/passwords do not match/i)).toBeInTheDocument();
  });

  it("renders authenticated datasets page from backend API response", async () => {
    localStorage.setItem("datapulse_access_token", "fake-jwt-token");

    vi.spyOn(globalThis, "fetch").mockImplementation(async (url) => {
      if (String(url).endsWith("/auth/me")) {
        return new Response(
          JSON.stringify({
            id: "u-1",
            email: "alice@test.com",
            full_name: "Alice Analyst",
            is_active: true,
            created_at: "2026-12-07T00:00:00Z",
          }),
          { status: 200, headers: { "content-type": "application/json" } }
        );
      }
      if (String(url).includes("/datasets")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                id: "d-1",
                name: "Q1 Sales",
                original_filename: "sales.csv",
                file_format: "csv",
                file_size_bytes: 2048,
                row_count: 150,
                column_count: 5,
                status: "uploaded",
                created_at: "2026-12-07T00:00:00Z",
              },
            ],
            total: 1,
            limit: 50,
            offset: 0,
          }),
          { status: 200, headers: { "content-type": "application/json" } }
        );
      }
      return new Response(JSON.stringify({ detail: "Not found" }), {
        status: 404,
        headers: { "content-type": "application/json" },
      });
    });

    renderAt("/datasets");

    await waitFor(() => {
      expect(screen.getByText("Q1 Sales")).toBeInTheDocument();
      expect(screen.getByText("sales.csv")).toBeInTheDocument();
    });
  });

  it("renders Data Quality score and deduction rules from backend API", async () => {
    localStorage.setItem("datapulse_access_token", "fake-jwt-token");

    vi.spyOn(globalThis, "fetch").mockImplementation(async (url) => {
      const target = String(url);
      if (target.endsWith("/auth/me")) {
        return new Response(
          JSON.stringify({
            id: "u-1",
            email: "alice@test.com",
            full_name: "Alice Analyst",
            is_active: true,
            created_at: "2026-12-07T00:00:00Z",
          }),
          { status: 200, headers: { "content-type": "application/json" } }
        );
      }
      if (target.includes("/datasets?") || target.endsWith("/datasets")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                id: "d-1",
                name: "Sales Data",
                original_filename: "sales.csv",
                file_format: "csv",
                file_size_bytes: 2048,
                row_count: 100,
                column_count: 4,
                status: "profiled",
                created_at: "2026-12-07T00:00:00Z",
              },
            ],
            total: 1,
            limit: 100,
            offset: 0,
          }),
          { status: 200, headers: { "content-type": "application/json" } }
        );
      }
      if (target.includes("/datasets/d-1/quality")) {
        return new Response(
          JSON.stringify({
            dataset_id: "d-1",
            dataset_name: "Sales Data",
            version: {
              id: "v-1",
              dataset_id: "d-1",
              version_number: 1,
              version_type: "original",
              file_format: "csv",
              row_count: 100,
              column_count: 4,
              is_active: true,
              created_at: "2026-12-07T00:00:00Z",
            },
            quality_score: 84.5,
            duplicate_row_count: 3,
            deductions: [
              {
                rule: "duplicate_rows",
                target: "rows",
                penalty: 2.4,
                reason: "3 duplicate row(s) found.",
              },
            ],
            summary: { overall_missing_pct: 1.5 },
          }),
          { status: 200, headers: { "content-type": "application/json" } }
        );
      }
      if (target.includes("/datasets/d-1/versions")) {
        return new Response(
          JSON.stringify([
            {
              id: "v-1",
              dataset_id: "d-1",
              version_number: 1,
              version_type: "original",
              file_format: "csv",
              row_count: 100,
              column_count: 4,
              is_active: true,
              created_at: "2026-12-07T00:00:00Z",
            },
          ]),
          { status: 200, headers: { "content-type": "application/json" } }
        );
      }
      return new Response(JSON.stringify({ detail: "Not found" }), {
        status: 404,
        headers: { "content-type": "application/json" },
      });
    });

    renderAt("/quality");

    await waitFor(() => {
      expect(screen.getByText("84.5 / 100")).toBeInTheDocument();
      expect(screen.getByText("duplicate_rows")).toBeInTheDocument();
      expect(screen.getByText("3 duplicate row(s) found.")).toBeInTheDocument();
    });
  });

  it("renders Evaluation Dashboard benchmark results from backend API", async () => {
    localStorage.setItem("datapulse_access_token", "fake-jwt-token");

    vi.spyOn(globalThis, "fetch").mockImplementation(async (url) => {
      const target = String(url);
      if (target.endsWith("/auth/me")) {
        return new Response(
          JSON.stringify({
            id: "u-1",
            email: "alice@test.com",
            full_name: "Alice Analyst",
            is_active: true,
            created_at: "2026-12-07T00:00:00Z",
          }),
          { status: 200, headers: { "content-type": "application/json" } }
        );
      }
      if (target.includes("/evaluations/results")) {
        return new Response(
          JSON.stringify({
            summary: {
              total_datasets: 2,
              total_ml_runs: 3,
              avg_ml_training_time_ms: 42.5,
              total_forecasts: 1,
              total_nl_queries: 4,
              nl_completion_rate_pct: 100,
              avg_nl_response_time_ms: 120.3,
              total_reports: 2,
              report_factuality_pass_rate_pct: 100,
            },
            recent_ml_runs: [],
            recent_forecasts: [],
            recent_queries: [],
            recent_reports: [],
            benchmark_runs: [
              {
                id: "ev-1",
                evaluation_type: "nl_benchmark",
                total_cases: 5,
                passed_cases: 5,
                accuracy_pct: 100,
                avg_response_time_ms: 4.2,
                results_json: [
                  {
                    case_id: "Q1_top_region_revenue",
                    question: "Which region generated highest revenue?",
                    passed: true,
                    latency_ms: 3.1,
                  },
                ],
                created_at: "2026-12-07T00:00:00Z",
              },
            ],
          }),
          { status: 200, headers: { "content-type": "application/json" } }
        );
      }
      return new Response(JSON.stringify({ detail: "Not found" }), {
        status: 404,
        headers: { "content-type": "application/json" },
      });
    });

    renderAt("/evaluation");

    await waitFor(
      () => {
        expect(screen.getByText("Q1_top_region_revenue")).toBeInTheDocument();
        expect(screen.getByText("42.5 ms")).toBeInTheDocument();
      },
      { timeout: 5000 }
    );
  });

  it("inspects dataset preview rows and columns on DatasetsPage", async () => {
    localStorage.setItem("datapulse_access_token", "fake-jwt-token");

    vi.spyOn(globalThis, "fetch").mockImplementation(async (url) => {
      const target = String(url);
      if (target.endsWith("/auth/me")) {
        return new Response(
          JSON.stringify({
            id: "u-1",
            email: "alice@test.com",
            full_name: "Alice Analyst",
            is_active: true,
            created_at: "2026-12-07T00:00:00Z",
          }),
          { status: 200, headers: { "content-type": "application/json" } }
        );
      }
      if (target.endsWith("/datasets/d-1")) {
        return new Response(
          JSON.stringify({
            id: "d-1",
            name: "Q1 Sales",
            original_filename: "sales.csv",
            file_format: "csv",
            file_size_bytes: 2048,
            row_count: 150,
            column_count: 2,
            status: "uploaded",
            created_at: "2026-12-07T00:00:00Z",
            columns: [
              {
                id: "c-1",
                column_index: 0,
                column_name: "region",
                inferred_type: "categorical",
                missing_count: 0,
                missing_pct: 0,
                unique_count: 3,
                is_constant: false,
                is_potential_id: false,
              },
              {
                id: "c-2",
                column_index: 1,
                column_name: "revenue",
                inferred_type: "numeric",
                missing_count: 0,
                missing_pct: 0,
                unique_count: 100,
                is_constant: false,
                is_potential_id: false,
              },
            ],
            preview_rows: [{ region: "North", revenue: 420.5 }],
          }),
          { status: 200, headers: { "content-type": "application/json" } }
        );
      }
      if (target.includes("/datasets")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                id: "d-1",
                name: "Q1 Sales",
                original_filename: "sales.csv",
                file_format: "csv",
                file_size_bytes: 2048,
                row_count: 150,
                column_count: 2,
                status: "uploaded",
                created_at: "2026-12-07T00:00:00Z",
              },
            ],
            total: 1,
            limit: 50,
            offset: 0,
          }),
          { status: 200, headers: { "content-type": "application/json" } }
        );
      }
      return new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
    });

    renderAt("/datasets");
    const inspectBtn = await screen.findByRole(
      "button",
      { name: /inspect/i },
      { timeout: 5000 }
    );
    fireEvent.click(inspectBtn);

    await waitFor(
      () => {
        expect(screen.getByText(/Dataset Preview: Q1 Sales/i)).toBeInTheDocument();
        expect(screen.getByText("420.5")).toBeInTheDocument();
      },
      { timeout: 5000 }
    );
  });

  it("renders Model Arena feature checkboxes and saved-model prediction output", async () => {
    localStorage.setItem("datapulse_access_token", "fake-jwt-token");

    vi.spyOn(globalThis, "fetch").mockImplementation(async (url, opts) => {
      const target = String(url);
      if (target.endsWith("/auth/me")) {
        return new Response(
          JSON.stringify({
            id: "u-1",
            email: "alice@test.com",
            full_name: "Alice Analyst",
            is_active: true,
            created_at: "2026-12-07T00:00:00Z",
          }),
          { status: 200, headers: { "content-type": "application/json" } }
        );
      }
      if (target.includes("/datasets")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                id: "d-1",
                name: "Sales ML",
                original_filename: "ml.csv",
                file_format: "csv",
                file_size_bytes: 1024,
                row_count: 60,
                column_count: 3,
                status: "profiled",
                created_at: "2026-12-07T00:00:00Z",
              },
            ],
            total: 1,
          }),
          { status: 200, headers: { "content-type": "application/json" } }
        );
      }
      if (target.includes("/models/suggest/d-1")) {
        return new Response(
          JSON.stringify({
            dataset_id: "d-1",
            version_id: "v-1",
            recommended_task: "regression",
            tasks: [
              {
                task_type: "regression",
                suitable: true,
                candidate_targets: ["revenue"],
                default_target: "revenue",
                reason: "Continuous numeric target.",
              },
            ],
            usable_features: ["units", "spend", "revenue"],
            excluded_columns: [],
            row_count: 60,
          }),
          { status: 200, headers: { "content-type": "application/json" } }
        );
      }
      if (target.includes("/models/runs?") || target.endsWith("/models/runs")) {
        return new Response(JSON.stringify([]), {
          status: 200,
          headers: { "content-type": "application/json" },
        });
      }
      if (target.endsWith("/models/train") && opts?.method === "POST") {
        return new Response(
          JSON.stringify({
            id: "run-1",
            dataset_id: "d-1",
            task_type: "regression",
            target_column: "revenue",
            feature_columns_json: ["units", "spend"],
            split_config_json: {},
            best_model_name: "Linear Regression",
            selection_metric: "r2",
            status: "completed",
            created_at: "2026-12-07T00:00:00Z",
            metrics: [
              {
                id: "m-1",
                model_name: "Linear Regression",
                is_baseline: false,
                parameters_json: {},
                train_metrics_json: { r2: 0.99 },
                test_metrics_json: { r2: 0.98 },
                cv_metrics_json: { r2: 0.97 },
                training_time_ms: 4.5,
                prediction_time_ms: 0.5,
                limitations_text: "Assumes linearity.",
                is_best: true,
              },
            ],
            artifacts: [
              {
                id: "a-1",
                model_name: "Linear Regression",
                serializer: "joblib",
                size_bytes: 1200,
                created_at: "2026-12-07T00:00:00Z",
              },
            ],
            causation_note: "Does not prove causation.",
          }),
          { status: 200, headers: { "content-type": "application/json" } }
        );
      }
      if (target.endsWith("/models/runs/run-1/predict") && opts?.method === "POST") {
        return new Response(
          JSON.stringify({
            model_run_id: "run-1",
            model_name: "Linear Regression",
            task_type: "regression",
            feature_columns: ["units", "spend"],
            predictions: [745.25],
            probabilities: null,
          }),
          { status: 200, headers: { "content-type": "application/json" } }
        );
      }
      return new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
    });

    renderAt("/models");

    const trainBtn = await screen.findByRole(
      "button",
      { name: /train & compare models/i },
      { timeout: 5000 }
    );
    expect(screen.getByText("Feature Columns")).toBeInTheDocument();
    fireEvent.click(trainBtn);

    const predictBtn = await screen.findByRole(
      "button",
      { name: /^predict$/i },
      { timeout: 5000 }
    );
    fireEvent.change(document.getElementById("pred-units"), {
      target: { value: "20" },
    });
    fireEvent.click(predictBtn);

    await waitFor(
      () => {
        expect(screen.getByText(/745\.25/)).toBeInTheDocument();
      },
      { timeout: 5000 }
    );
  });
});

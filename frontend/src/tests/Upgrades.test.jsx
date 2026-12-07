import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { DatasetsPage } from "../pages/DatasetsPage";
import { ModelPredictionCard } from "../components/ml/ModelPredictionCard";
import { normalizeApiBaseUrl } from "../api/client";

function mockJsonResponse(body, status = 200) {
  return Promise.resolve({
    ok: status >= 200 && status < 300,
    status,
    headers: { get: () => "application/json" },
    json: () => Promise.resolve(body),
  });
}

describe("DataPulse UI Upgrades", () => {
  it("renders drag-and-drop upload zone and CSV download on DatasetsPage", async () => {
    const fetchMock = vi.fn((url) => {
      if (url.includes("/datasets?limit=50")) {
        return mockJsonResponse({
          items: [
            {
              id: "ds-10",
              name: "Weekly Sales",
              original_filename: "weekly.csv",
              file_format: "csv",
              row_count: 120,
              column_count: 5,
              file_size_bytes: 2048,
            },
          ],
          total: 1,
        });
      }
      if (url.includes("/datasets/ds-10/download")) {
        return Promise.resolve({
          ok: true,
          status: 200,
          blob: () => Promise.resolve(new Blob(["a,b\n1,2\n"], { type: "text/csv" })),
        });
      }
      return mockJsonResponse({});
    });
    vi.stubGlobal("fetch", fetchMock);
    if (!URL.createObjectURL) {
      URL.createObjectURL = vi.fn(() => "blob:mock");
      URL.revokeObjectURL = vi.fn();
    } else {
      vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock");
      vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    }

    render(
      <MemoryRouter>
        <DatasetsPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText(/Click or drag file here to upload/i)).toBeInTheDocument();
      expect(screen.getByText("Weekly Sales")).toBeInTheDocument();
    });

    const input = screen.getByLabelText(/CSV or Excel/i);
    const file = new File(["col1,col2\n1,2\n"], "test_upload.csv", { type: "text/csv" });
    fireEvent.change(input, { target: { files: [file] } });

    await waitFor(() => {
      expect(screen.getByText(/test_upload\.csv/i)).toBeInTheDocument();
    });

    const csvBtn = screen.getByRole("button", { name: /CSV/i });
    fireEvent.click(csvBtn);

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(([u]) => String(u).includes("/datasets/ds-10/download"))
      ).toBe(true);
    });
  });

  it("supports single-record type hints and batch JSON submission in ModelPredictionCard", async () => {
    const onSubmit = vi.fn((e) => e.preventDefault());
    const leaderboard = {
      id: "run-1",
      best_model_name: "Random Forest",
      feature_columns_json: ["prod_code", "qty"],
      split_config_json: {
        feature_types: { prod_code: "categorical", qty: "numeric" },
      },
      artifacts: [{ id: "art-1", model_name: "Random Forest" }],
    };

    render(
      <ModelPredictionCard
        leaderboard={leaderboard}
        predictValues={{ prod_code: "001", qty: "5" }}
        predictResult={null}
        predicting={false}
        onValueChange={vi.fn()}
        onSubmit={onSubmit}
      />
    );

    expect(screen.getByText("(categorical)")).toBeInTheDocument();
    expect(screen.getByText("(numeric)")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Batch JSON/i }));
    const textarea = screen.getByLabelText(/JSON Array of Input Records/i);
    fireEvent.change(textarea, {
      target: { value: '[{"prod_code": "001", "qty": 12}]' },
    });
    fireEvent.click(screen.getByRole("button", { name: /Run Batch Prediction/i }));

    expect(onSubmit).toHaveBeenCalledTimes(1);
    expect(onSubmit.mock.calls[0][1]).toEqual([{ prod_code: "001", qty: 12 }]);
  });

  it("normalizes VITE_API_BASE_URL with or without trailing slash and /api/v1", () => {
    expect(normalizeApiBaseUrl("https://datapulse-db.onrender.com/")).toBe(
      "https://datapulse-db.onrender.com/api/v1"
    );
    expect(normalizeApiBaseUrl("https://datapulse-db.onrender.com")).toBe(
      "https://datapulse-db.onrender.com/api/v1"
    );
    expect(normalizeApiBaseUrl("https://datapulse-db.onrender.com/api/v1/")).toBe(
      "https://datapulse-db.onrender.com/api/v1"
    );
    expect(normalizeApiBaseUrl("")).toBe("http://localhost:8000/api/v1");
  });

  it("shows large Excel advisory and live upload progress with cancel support", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(() =>
      mockJsonResponse({ items: [], total: 0, limit: 50, offset: 0 })
    );

    const OriginalXHR = globalThis.XMLHttpRequest;
    let capturedXhr = null;
    class MockXHR {
      constructor() {
        this.upload = {};
        this.status = 0;
        this.responseText = "";
        capturedXhr = this;
      }
      open() {}
      setRequestHeader() {}
      send() {
        if (this.upload.onprogress) {
          this.upload.onprogress({
            lengthComputable: true,
            loaded: 3 * 1024 * 1024,
            total: 6 * 1024 * 1024,
          });
        }
      }
      abort() {
        if (this.onabort) this.onabort();
      }
    }
    globalThis.XMLHttpRequest = MockXHR;

    try {
      render(
        <MemoryRouter>
          <DatasetsPage />
        </MemoryRouter>
      );

      const input = await screen.findByLabelText(/CSV or Excel \(\.xlsx\) File/i);
      const largeExcel = new File([new Uint8Array(6 * 1024 * 1024)], "big.xlsx", {
        type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      });
      fireEvent.change(input, { target: { files: [largeExcel] } });

      expect(screen.getByText(/Large Excel file/i)).toBeInTheDocument();

      fireEvent.click(screen.getByRole("button", { name: /Upload Dataset/i }));
      expect(await screen.findByRole("progressbar")).toHaveAttribute(
        "aria-valuenow",
        "50"
      );
      expect(screen.getByText(/Uploading file\.\.\. 50%/i)).toBeInTheDocument();

      fireEvent.click(screen.getByRole("button", { name: /Cancel/i }));
      expect(capturedXhr).not.toBeNull();
      expect(await screen.findByText(/Upload cancelled\./i)).toBeInTheDocument();
    } finally {
      globalThis.XMLHttpRequest = OriginalXHR;
    }
  });
});

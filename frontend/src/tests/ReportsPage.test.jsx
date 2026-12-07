import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../context/AuthContext";
import "../pages/ReportsPage";

function renderReportsPage() {
  return render(
    <MemoryRouter initialEntries={["/reports"]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>
  );
}

const USER = {
  id: "11111111-1111-1111-1111-111111111111",
  email: "analyst@datapulse.io",
  full_name: "Priya Sharma",
  is_active: true,
  created_at: "2026-11-15T10:30:00Z",
};

const DATASET = {
  id: "22222222-2222-2222-2222-222222222222",
  name: "Weekly Sales",
  row_count: 811,
  column_count: 107,
};

describe("ReportsPage PDF generation and preview", () => {
  beforeEach(() => {
    localStorage.clear();
    localStorage.setItem("datapulse_access_token", "valid-jwt");
    vi.restoreAllMocks();
  });

  it("allows selecting Simple English PDF (.pdf), generating, auditing, and downloading", async () => {
    const generatedReport = {
      id: "rep-pdf-1",
      title: "Executive Report — Weekly Sales",
      format: "pdf",
      factuality_passed: true,
      created_at: "2026-12-07T15:00:00Z",
      factuality_details: {
        total_checked: 5,
        matched: 5,
        checks: [
          {
            metric: "row_count",
            backend_value: 811,
            found_in_report: true,
          },
        ],
      },
    };

    const reportsList = [];
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (url, opts = {}) => {
      const urlStr = String(url);
      if (urlStr.endsWith("/auth/me")) {
        return new Response(JSON.stringify(USER), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (urlStr.includes("/datasets?") || urlStr.endsWith("/datasets")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                ...DATASET,
                original_filename: "weekly_sales.csv",
                file_format: "csv",
                file_size_bytes: 2048,
                status: "profiled",
                created_at: "2026-12-07T00:00:00Z",
              },
            ],
            total: 1,
            limit: 100,
            offset: 0,
          }),
          {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }
        );
      }
      if (urlStr.includes("/reports/generate") && opts.method === "POST") {
        reportsList.unshift(generatedReport);
        return new Response(JSON.stringify(generatedReport), {
          status: 201,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (urlStr.includes("/reports/rep-pdf-1/download")) {
        return new Response(new Blob(["%PDF-1.4\n%%EOF\n"], { type: "application/pdf" }), {
          status: 200,
          headers: { "Content-Type": "application/pdf" },
        });
      }
      if (urlStr.endsWith("/reports") || urlStr.includes("/reports?")) {
        return new Response(JSON.stringify(reportsList), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response("{}", { status: 404 });
    });

    const createObjectUrlSpy = vi.fn(() => "blob:mock-pdf");
    const revokeObjectUrlSpy = vi.fn();
    globalThis.URL.createObjectURL = createObjectUrlSpy;
    globalThis.URL.revokeObjectURL = revokeObjectUrlSpy;
    const anchorClickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    renderReportsPage();

    const formatSelect = await screen.findByLabelText(/format/i);
    expect(screen.getByRole("option", { name: /simple english pdf \(\.pdf\)/i })).toBeInTheDocument();

    fireEvent.change(formatSelect, { target: { value: "pdf" } });
    fireEvent.click(screen.getByRole("button", { name: /generate report/i }));

    await waitFor(() => {
      expect(screen.getByText(/factuality check: passed/i)).toBeInTheDocument();
    });

    const generateCall = fetchMock.mock.calls.find(([u]) => String(u).includes("/reports/generate"));
    expect(generateCall).toBeTruthy();
    expect(JSON.parse(generateCall[1].body)).toMatchObject({
      dataset_id: DATASET.id,
      format: "pdf",
    });

    const downloadCallsBeforeAudit = fetchMock.mock.calls.filter(([u]) =>
      String(u).includes("/download")
    ).length;
    fireEvent.click(screen.getByRole("button", { name: /audit & preview/i }));

    expect(
      await screen.findByText(/pdf report ready — click download pdf to open or save/i)
    ).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.filter(([u]) => String(u).includes("/download")).length
    ).toBe(downloadCallsBeforeAudit);

    fireEvent.click(screen.getByRole("button", { name: /^download pdf$/i }));
    await waitFor(() => {
      expect(createObjectUrlSpy).toHaveBeenCalledTimes(1);
      expect(anchorClickSpy).toHaveBeenCalledTimes(1);
    });
  });
});

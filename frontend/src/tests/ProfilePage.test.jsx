import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../context/AuthContext";
import "../pages/ProfilePage";

function renderAtRoute(route = "/profile") {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>
  );
}

const BASE_USER = {
  id: "11111111-1111-1111-1111-111111111111",
  email: "analyst@datapulse.io",
  full_name: "Priya Sharma",
  is_active: true,
  created_at: "2026-11-15T10:30:00Z",
};

describe("ProfilePage / Account Settings", () => {
  beforeEach(() => {
    localStorage.clear();
    document.documentElement.dataset.theme = "light";
    vi.restoreAllMocks();
  });

  it("redirects unauthenticated user from /profile to /login", async () => {
    renderAtRoute("/profile");
    expect(await screen.findByText(/sign in to datapulse/i)).toBeInTheDocument();
  });

  it(
    "renders profile overview, personal info, preferences, and privacy sections from API",
    async () => {
      localStorage.setItem("datapulse_access_token", "valid-jwt");
      vi.spyOn(globalThis, "fetch").mockImplementation(async (url) => {
        if (String(url).endsWith("/auth/me")) {
          return new Response(JSON.stringify(BASE_USER), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        return new Response("{}", { status: 404 });
      });

      renderAtRoute("/profile");

      await waitFor(
        () => {
          expect(
            screen.getByRole("heading", { level: 2, name: /account settings/i })
          ).toBeInTheDocument();
        },
        { timeout: 10000 }
      );

      expect(screen.getAllByText("Priya Sharma").length).toBeGreaterThanOrEqual(2);
      expect(screen.getAllByText("analyst@datapulse.io").length).toBeGreaterThanOrEqual(2);
      expect(screen.getByText(BASE_USER.id)).toBeInTheDocument();
      expect(screen.getByText("PS")).toBeInTheDocument();
      expect(screen.getAllByText("Active").length).toBeGreaterThanOrEqual(1);
      expect(screen.queryByText(/enterprise plan|pro plan/i)).not.toBeInTheDocument();
    },
    15000
  );

  it(
    "validates and updates full name via PATCH /auth/me and handles API errors",
    async () => {
      localStorage.setItem("datapulse_access_token", "valid-jwt");
      let currentUser = { ...BASE_USER };
      let failNextPatch = true;

      vi.spyOn(globalThis, "fetch").mockImplementation(async (url, opts) => {
        const target = String(url);
        if (target.endsWith("/auth/me") && (!opts?.method || opts.method === "GET")) {
          return new Response(JSON.stringify(currentUser), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (target.endsWith("/auth/me") && opts?.method === "PATCH") {
          if (failNextPatch) {
            return new Response(JSON.stringify({ detail: "Unable to save profile." }), {
              status: 500,
              headers: { "Content-Type": "application/json" },
            });
          }
          const body = JSON.parse(opts.body);
          currentUser = { ...currentUser, full_name: body.full_name };
          return new Response(JSON.stringify(currentUser), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        return new Response("{}", { status: 404 });
      });

      renderAtRoute("/profile");

      await waitFor(
        () => {
          expect(screen.getByRole("button", { name: /edit profile/i })).toBeInTheDocument();
        },
        { timeout: 5000 }
      );

      fireEvent.click(screen.getByRole("button", { name: /edit profile/i }));

      const nameInput = screen.getByLabelText(/full name/i);
      fireEvent.change(nameInput, { target: { value: "A" } });
      fireEvent.click(screen.getByRole("button", { name: /save changes/i }));
      expect(await screen.findByText(/at least 2 characters/i)).toBeInTheDocument();

      fireEvent.change(nameInput, { target: { value: "Priya K. Sharma" } });
      fireEvent.click(screen.getByRole("button", { name: /save changes/i }));
      expect(await screen.findByText(/unable to save profile/i)).toBeInTheDocument();

      failNextPatch = false;
      fireEvent.click(screen.getByRole("button", { name: /save changes/i }));
      expect(await screen.findByText(/profile details updated/i)).toBeInTheDocument();
      expect(screen.getAllByText("Priya K. Sharma").length).toBeGreaterThanOrEqual(2);
    },
    10000
  );

  it(
    "validates password change, rotates token on success, and supports preferences & export",
    async () => {
      localStorage.setItem("datapulse_access_token", "old-jwt");
      const createObjectUrlSpy = vi.fn(() => "blob:mock-export");
      const revokeObjectUrlSpy = vi.fn();
      globalThis.URL.createObjectURL = createObjectUrlSpy;
      globalThis.URL.revokeObjectURL = revokeObjectUrlSpy;

      vi.spyOn(globalThis, "fetch").mockImplementation(async (url, opts) => {
        const target = String(url);
        if (target.endsWith("/auth/me")) {
          return new Response(JSON.stringify(BASE_USER), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (target.endsWith("/auth/change-password") && opts?.method === "POST") {
          return new Response(
            JSON.stringify({ access_token: "rotated-jwt", token_type: "bearer", user: BASE_USER }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          );
        }
        if (target.includes("/auth/me/export")) {
          return new Response("%PDF-1.4\n%%EOF\n", {
            status: 200,
            headers: { "Content-Type": "application/pdf" },
          });
        }
        return new Response("{}", { status: 404 });
      });

      renderAtRoute("/profile");
      await waitFor(
        () => {
          expect(screen.getByLabelText(/current password/i)).toBeInTheDocument();
        },
        { timeout: 5000 }
      );

      fireEvent.change(screen.getByLabelText(/current password/i), {
        target: { value: "Password123" },
      });
      fireEvent.change(screen.getByLabelText(/^new password$/i), {
        target: { value: "NewPass123" },
      });
      fireEvent.change(screen.getByLabelText(/confirm new password/i), {
        target: { value: "Mismatch123" },
      });
      fireEvent.click(screen.getByRole("button", { name: /update password/i }));
      expect(await screen.findByText(/do not match/i)).toBeInTheDocument();

      fireEvent.change(screen.getByLabelText(/confirm new password/i), {
        target: { value: "NewPass123" },
      });
      fireEvent.click(screen.getByRole("button", { name: /update password/i }));
      expect(await screen.findByText(/previous sessions invalidated/i)).toBeInTheDocument();
      expect(localStorage.getItem("datapulse_access_token")).toBe("rotated-jwt");

      fireEvent.click(screen.getByRole("button", { name: /^dark$/i }));
      expect(document.documentElement.dataset.theme).toBe("dark");
      fireEvent.change(screen.getByLabelText(/date & time format/i), {
        target: { value: "iso" },
      });
      expect(screen.getAllByText(/2026-11-15 10:30 UTC/).length).toBeGreaterThanOrEqual(2);

      fireEvent.click(screen.getByRole("button", { name: /export account data \(pdf\)/i }));
      expect(await screen.findByText(/account data pdf export downloaded/i)).toBeInTheDocument();
      expect(createObjectUrlSpy).toHaveBeenCalledTimes(1);
    },
    10000
  );

  it(
    "handles sign out from security settings",
    async () => {
      localStorage.setItem("datapulse_access_token", "valid-jwt");
      let logoutCalled = false;
      vi.spyOn(globalThis, "fetch").mockImplementation(async (url, opts) => {
        const target = String(url);
        if (target.endsWith("/auth/me")) {
          return new Response(JSON.stringify(BASE_USER), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (target.endsWith("/auth/logout") && opts?.method === "POST") {
          logoutCalled = true;
          return new Response(JSON.stringify({ message: "Logged out." }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        return new Response("{}", { status: 404 });
      });

      renderAtRoute("/profile");
      await waitFor(
        () => {
          expect(screen.getByRole("button", { name: /^sign out$/i })).toBeInTheDocument();
        },
        { timeout: 5000 }
      );

      fireEvent.click(screen.getByRole("button", { name: /^sign out$/i }));
      await waitFor(() => {
        expect(screen.getByText(/sign in to datapulse/i)).toBeInTheDocument();
      });
      expect(logoutCalled).toBe(true);
      expect(localStorage.getItem("datapulse_access_token")).toBeNull();
    },
    10000
  );

  it(
    "validates and executes confirmed account deletion",
    async () => {
      localStorage.setItem("datapulse_access_token", "valid-jwt");
      let deletedCalled = false;
      vi.spyOn(globalThis, "fetch").mockImplementation(async (url, opts) => {
        const target = String(url);
        if (target.endsWith("/auth/me") && (!opts?.method || opts.method === "GET")) {
          return new Response(JSON.stringify(BASE_USER), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (target.endsWith("/auth/me") && opts?.method === "DELETE") {
          deletedCalled = true;
          return new Response(JSON.stringify({ message: "Deleted." }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        return new Response("{}", { status: 404 });
      });

      renderAtRoute("/profile");
      await waitFor(
        () => {
          expect(screen.getByRole("button", { name: /delete account/i })).toBeInTheDocument();
        },
        { timeout: 5000 }
      );

      fireEvent.click(screen.getByRole("button", { name: /delete account/i }));
      expect(screen.getByRole("dialog")).toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: /permanently delete/i }));
      expect(await screen.findByText(/type delete exactly/i)).toBeInTheDocument();

      fireEvent.change(screen.getByPlaceholderText("DELETE"), {
        target: { value: "DELETE" },
      });
      fireEvent.change(screen.getAllByLabelText(/current password/i).at(-1), {
        target: { value: "Password123" },
      });
      fireEvent.click(screen.getByRole("button", { name: /permanently delete/i }));

      await waitFor(() => {
        expect(screen.getByText(/sign in to datapulse/i)).toBeInTheDocument();
      });
      expect(deletedCalled).toBe(true);
      expect(localStorage.getItem("datapulse_access_token")).toBeNull();
    },
    10000
  );
});

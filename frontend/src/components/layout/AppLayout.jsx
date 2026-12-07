import { useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../../context/AuthContext";

const NAV_ITEMS = [
  { to: "/", label: "Dashboard" },
  { to: "/datasets", label: "Datasets" },
  { to: "/profiling", label: "Profiling" },
  { to: "/quality", label: "Data Quality" },
  { to: "/models", label: "ML Arena" },
  { to: "/forecasting", label: "Forecasting" },
  { to: "/assistant", label: "AI Assistant" },
  { to: "/reports", label: "Reports" },
  { to: "/evaluation", label: "Evaluation" },
  { to: "/profile", label: "Profile" },
];

const PAGE_TITLES = {
  "/": "Dashboard",
  "/datasets": "Dataset Management",
  "/profiling": "Dataset Profiling",
  "/quality": "Data Quality",
  "/models": "Machine Learning Model Arena",
  "/forecasting": "Time-Series Forecasting",
  "/assistant": "AI Analytics Assistant",
  "/reports": "Reports",
  "/evaluation": "Evaluation Dashboard",
  "/profile": "Account Settings",
};

export function AppLayout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const handleLogout = async () => {
    await logout();
    navigate("/login");
  };

  const title = PAGE_TITLES[location.pathname] || "DataPulse";

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="sidebar-header">
          <div className="sidebar-logo">
            Data<span>Pulse</span>
          </div>
          <button
            type="button"
            className="mobile-nav-toggle"
            aria-expanded={mobileMenuOpen}
            aria-controls="main-nav"
            onClick={() => setMobileMenuOpen((prev) => !prev)}
          >
            {mobileMenuOpen ? "Close" : "Menu"}
          </button>
        </div>
        <nav
          id="main-nav"
          className={`nav-links${mobileMenuOpen ? " open" : ""}`}
          aria-label="Main navigation"
        >
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === "/"}
              onClick={() => setMobileMenuOpen(false)}
              className={({ isActive }) =>
                `nav-link${isActive ? " active" : ""}`
              }
            >
              <span>{item.label}</span>
            </NavLink>
          ))}
        </nav>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <h1 className="topbar-title">{title}</h1>
          <div className="topbar-user">
            <span style={{ color: "var(--text-muted)" }}>{user?.full_name}</span>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={handleLogout}
            >
              Logout
            </button>
          </div>
        </header>

        <main className="page-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

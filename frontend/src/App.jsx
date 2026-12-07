import { Suspense, lazy } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider } from "./context/AuthContext";
import { ProtectedRoute } from "./components/layout/ProtectedRoute";
import { AppLayout } from "./components/layout/AppLayout";
import { ErrorBoundary } from "./components/common/ErrorBoundary";
import { LoadingSpinner } from "./components/common/Feedback";
import { LoginPage } from "./pages/LoginPage";
import { SignupPage } from "./pages/SignupPage";

const DashboardPage = lazy(() =>
  import("./pages/DashboardPage").then((m) => ({ default: m.DashboardPage }))
);
const DatasetsPage = lazy(() =>
  import("./pages/DatasetsPage").then((m) => ({ default: m.DatasetsPage }))
);
const ProfilingPage = lazy(() =>
  import("./pages/ProfilingPage").then((m) => ({ default: m.ProfilingPage }))
);
const DataQualityPage = lazy(() =>
  import("./pages/DataQualityPage").then((m) => ({ default: m.DataQualityPage }))
);
const ModelArenaPage = lazy(() =>
  import("./pages/ModelArenaPage").then((m) => ({ default: m.ModelArenaPage }))
);
const ForecastingPage = lazy(() =>
  import("./pages/ForecastingPage").then((m) => ({ default: m.ForecastingPage }))
);
const AnalyticsAssistantPage = lazy(() =>
  import("./pages/AnalyticsAssistantPage").then((m) => ({
    default: m.AnalyticsAssistantPage,
  }))
);
const ReportsPage = lazy(() =>
  import("./pages/ReportsPage").then((m) => ({ default: m.ReportsPage }))
);
const EvaluationPage = lazy(() =>
  import("./pages/EvaluationPage").then((m) => ({ default: m.EvaluationPage }))
);
const ProfilePage = lazy(() =>
  import("./pages/ProfilePage").then((m) => ({ default: m.ProfilePage }))
);

export function AppRoutes() {
  return (
    <Suspense
      fallback={
        <div style={{ padding: 40, display: "flex", justifyContent: "center" }}>
          <LoadingSpinner label="Loading module..." />
        </div>
      }
    >
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/signup" element={<SignupPage />} />

        <Route element={<ProtectedRoute />}>
          <Route element={<AppLayout />}>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/datasets" element={<DatasetsPage />} />
            <Route path="/profiling" element={<ProfilingPage />} />
            <Route path="/quality" element={<DataQualityPage />} />
            <Route path="/models" element={<ModelArenaPage />} />
            <Route path="/forecasting" element={<ForecastingPage />} />
            <Route path="/assistant" element={<AnalyticsAssistantPage />} />
            <Route path="/reports" element={<ReportsPage />} />
            <Route path="/evaluation" element={<EvaluationPage />} />
            <Route path="/profile" element={<ProfilePage />} />
          </Route>
        </Route>

        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  );
}

export default function App() {
  return (
    <ErrorBoundary>
      <BrowserRouter>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </BrowserRouter>
    </ErrorBoundary>
  );
}

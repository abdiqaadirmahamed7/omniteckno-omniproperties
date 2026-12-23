import { BrowserRouter, Routes, Route, Navigate, Outlet } from "react-router-dom";
import { lazy, Suspense } from "react";
import { AuthProvider } from "./context/AuthContext";
import { useAuth } from "./context/useAuth";
import ProtectedRoute from "./components/ProtectedRoute";
import { landingPath } from "./context/authRoles";
import DashboardLayout from "./layouts/DashboardLayout";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import ModulePage from "./pages/ModulePage";
import Properties from "./pages/Properties";
import Units from "./pages/Units";
import Listings from "./pages/Listings";
import Applications from "./pages/Applications";
import BrowseListings from "./pages/BrowseListings";
import Tenants from "./pages/Tenants";
import Leases from "./pages/Leases";
import Deposits from "./pages/Deposits";
import RentPayments from "./pages/RentPayments";
import InvoicesReceipts from "./pages/InvoicesReceipts";
import Maintenance from "./pages/Maintenance";
import AvailabilityCalendar from "./pages/AvailabilityCalendar";
import RenewalAlerts from "./pages/RenewalAlerts";
const OccupancyReports = lazy(() => import("./pages/OccupancyReports"));

const MANAGEMENT_ROLES = ["Owner", "Property Manager"];
const TENANT_OR_MANAGEMENT_ROLES = [...MANAGEMENT_ROLES, "Tenant"];
const modules = [["reports", "Reports"], ["settings", "Settings"]];

function WorkspaceRedirect() {
  const { user, isLoading } = useAuth();
  if (isLoading) return <div className="auth-loading" role="status">Restoring your secure session…</div>;
  return <Navigate to={user ? landingPath(user) : "/login"} replace />;
}

function Guarded({ roles, children }) {
  return <ProtectedRoute allowedRoles={roles}>{children}</ProtectedRoute>;
}

function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route element={<ProtectedRoute><DashboardLayout><Outlet /></DashboardLayout></ProtectedRoute>}>
            <Route path="/" element={<WorkspaceRedirect />} />
            <Route path="/dashboard" element={<Guarded roles={MANAGEMENT_ROLES}><Dashboard /></Guarded>} />
            <Route path="/properties" element={<Guarded roles={MANAGEMENT_ROLES}><Properties /></Guarded>} />
            <Route path="/units" element={<Guarded roles={MANAGEMENT_ROLES}><Units /></Guarded>} />
            <Route path="/availability" element={<Guarded roles={MANAGEMENT_ROLES}><AvailabilityCalendar /></Guarded>} />
            <Route path="/listings" element={<Guarded roles={MANAGEMENT_ROLES}><Listings /></Guarded>} />
            <Route path="/applications" element={<Guarded roles={TENANT_OR_MANAGEMENT_ROLES}><Applications /></Guarded>} />
            <Route path="/browse-listings" element={<Guarded roles={["Tenant"]}><BrowseListings /></Guarded>} />
            <Route path="/tenants" element={<Guarded roles={TENANT_OR_MANAGEMENT_ROLES}><Tenants /></Guarded>} />
            <Route path="/leases" element={<Guarded roles={TENANT_OR_MANAGEMENT_ROLES}><Leases /></Guarded>} />
            <Route path="/renewal-alerts" element={<Guarded roles={MANAGEMENT_ROLES}><RenewalAlerts /></Guarded>} />
            <Route path="/deposits" element={<Guarded roles={TENANT_OR_MANAGEMENT_ROLES}><Deposits /></Guarded>} />
            <Route path="/rent-payments" element={<Guarded roles={TENANT_OR_MANAGEMENT_ROLES}><RentPayments /></Guarded>} />
            <Route path="/invoices-receipts" element={<Guarded roles={TENANT_OR_MANAGEMENT_ROLES}><InvoicesReceipts /></Guarded>} />
            <Route path="/maintenance" element={<Guarded roles={TENANT_OR_MANAGEMENT_ROLES}><Maintenance /></Guarded>} />
            <Route path="/occupancy-reports" element={<Guarded roles={MANAGEMENT_ROLES}><Suspense fallback={<div className="occupancy-route-loading">Loading occupancy reports…</div>}><OccupancyReports /></Suspense></Guarded>} />
            {modules.map(([path, title]) => (
              <Route key={path} path={`/${path}`} element={<Guarded roles={MANAGEMENT_ROLES}><ModulePage title={title} /></Guarded>} />
            ))}
          </Route>
          <Route path="*" element={<WorkspaceRedirect />} />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  );
}

export default App;

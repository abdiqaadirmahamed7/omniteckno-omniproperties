import { useState } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { useAuth } from "../context/useAuth";
import omnitecknoLogo from "../assets/branding/omniteckno-logo.webp";

import {
  LayoutDashboard,
  Building2,
  DoorOpen,
  CalendarDays,
  List,
  Search,
  ClipboardList,
  Users,
  FileText,
  CalendarClock,
  Wallet,
  CreditCard,
  ReceiptText,
  Wrench,
  ChartNoAxesCombined,
  LogOut,
  Menu,
  X,
} from "lucide-react";

const menuItems = [
  { section: "Workspace", name: "Dashboard", path: "/dashboard", icon: LayoutDashboard, managementOnly: true },
  { section: "Portfolio", name: "Properties", path: "/properties", icon: Building2, managementOnly: true },
  { section: "Portfolio", name: "Units", path: "/units", icon: DoorOpen, managementOnly: true },
  { section: "Portfolio", name: "Availability Calendar", path: "/availability", icon: CalendarDays, managementOnly: true },
  { section: "Leasing", name: "Listings", path: "/listings", icon: List, managementOnly: true },
  { section: "Leasing", name: "Applications", path: "/applications", icon: ClipboardList, tenantVisible: true },
  { section: "Leasing", name: "Browse Listings", path: "/browse-listings", icon: Search, tenantVisible: true, tenantOnly: true },
  { section: "Leasing", name: "Tenants", path: "/tenants", icon: Users, tenantVisible: true },
  { section: "Leasing", name: "Leases", path: "/leases", icon: FileText, tenantVisible: true },
  { section: "Operations", name: "Lease Renewal Alerts", path: "/renewal-alerts", icon: CalendarClock, managementOnly: true },
  { section: "Finance", name: "Security Deposits", path: "/deposits", icon: Wallet, tenantVisible: true },
  { section: "Finance", name: "Rent & Payments", path: "/rent-payments", icon: CreditCard, tenantVisible: true },
  { section: "Finance", name: "Invoices & Receipts", path: "/invoices-receipts", icon: ReceiptText, tenantVisible: true },
  { section: "Operations", name: "Maintenance", path: "/maintenance", icon: Wrench, tenantVisible: true },
  { section: "Reports", name: "Occupancy Reports", path: "/occupancy-reports", icon: ChartNoAxesCombined, managementOnly: true },
];

function DashboardLayout({ children }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [sidebarOpen, setSidebarOpen] = useState(false);

  const handleLogout = async () => {
    try {
      await logout();
    } catch {
      // The provider clears local session state even if the server is unreachable.
    }
    navigate("/login", { replace: true });
  };

  const visibleMenuItems = menuItems.filter((item) => {
    if (user?.is_superuser || user?.roles?.includes("Owner") || user?.roles?.includes("Property Manager")) return !item.tenantOnly;
    return user?.roles?.includes("Tenant") && item.tenantVisible;
  });

  return (
    <div className="app-layout">
      {sidebarOpen && (
        <div
          className="sidebar-overlay"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      <aside className={`sidebar ${sidebarOpen ? "open" : ""}`}>
        <div className="sidebar-brand">
          <img className="sidebar-brand-logo" src={omnitecknoLogo} alt="OmniTeckno company logo" />
          <h2>OmniProperties</h2>
        </div>

        <nav className="sidebar-nav">
          {visibleMenuItems.map(({ section, name, path, icon: Icon }, index) => (
            <div className="nav-group" key={path}>
              {(index === 0 || visibleMenuItems[index - 1].section !== section) && <div className="nav-section-label">{section}</div>}
              <NavLink to={path} onClick={() => setSidebarOpen(false)} className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}>
                <Icon size={19} /><span>{name}</span>
              </NavLink>
            </div>
          ))}
        </nav>

        <div className="sidebar-footer">
          <button onClick={handleLogout}>
            <LogOut size={18} />
            Logout
          </button>
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <div className="topbar-left">
            <button
              className="menu-toggle"
              aria-label="Toggle navigation"
              aria-expanded={sidebarOpen}
              onClick={() => setSidebarOpen(!sidebarOpen)}
            >
              {sidebarOpen ? <X /> : <Menu />}
            </button>

            <span>Property Management System</span>
          </div>

          <div className="user-info">
            <div className="avatar">
              {user.username.charAt(0).toUpperCase()}
            </div>
            <div>
              <strong>{user.username}</strong>
              <small>
                {user.is_superuser
                  ? "Administrator"
                  : user.roles.join(", ") || "User"}
              </small>
            </div>
          </div>
        </header>

        <main className="main-content">{children}</main>
      </div>
    </div>
  );
}

export default DashboardLayout;

import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  Activity, AlertTriangle, Building2, CalendarClock, CheckCircle2, ChevronDown,
  CircleDollarSign, ClipboardList, CreditCard, DoorOpen, FileText, Home,
  Plus, RefreshCw, ShieldAlert, Users, Wallet, Wrench,
} from "lucide-react";
import api from "../api/client";
import { useAuth } from "../context/useAuth";
import "./Dashboard.css";

const COLORS = { occupied: "#3b82f6", available: "#22c55e", maintenance: "#f59e0b" };
const MANAGEMENT_ROLES = ["Owner", "Property Manager"];
const APP_STATUS_LABELS = {
  pending: "Pending",
  under_review: "Under Review",
  approved: "Approved",
  rejected: "Rejected",
};
const EVENT_TYPES = {
  application_submitted: { label: "Application submitted", module: "Applications", path: "/applications", icon: ClipboardList },
  lease_created: { label: "Lease created", module: "Leases", path: "/leases", icon: FileText },
  rent_payment_recorded: { label: "Rent payment recorded", module: "Rent & Payments", path: "/rent-payments", icon: CreditCard },
  deposit_transaction_recorded: { label: "Deposit transaction recorded", module: "Security Deposits", path: "/deposits", icon: Wallet },
  maintenance_request_created: { label: "Maintenance request created", module: "Maintenance", path: "/maintenance", icon: Wrench },
  maintenance_status_updated: { label: "Maintenance status updated", module: "Maintenance", path: "/maintenance", icon: Wrench },
};
const OCCUPANCY_METHODOLOGY_NOTE = "Current stored unit statuses drive the operational overview. Calculated availability is used to identify conflicts and status discrepancies.";

function money(value) {
  if (value === undefined || value === null || value === "") return "—";
  const amount = Number(value);
  return Number.isFinite(amount) ? amount.toLocaleString("en-US", { style: "currency", currency: "USD" }) : "—";
}

function number(value) {
  return Number(value || 0).toLocaleString();
}

function percent(value) {
  return value === null || value === undefined || value === "" || !Number.isFinite(Number(value))
    ? "N/A"
    : `${Number(value).toFixed(2)}%`;
}

function dateOnly(value) {
  if (!value) return "—";
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  const date = match ? new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3]))) : new Date(value);
  return Number.isNaN(date.getTime()) ? "—" : new Intl.DateTimeFormat(undefined, { dateStyle: "full", timeZone: "UTC" }).format(date);
}

function dateTime(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "—" : new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(date);
}

function getError(error) {
  if (error.response?.status === 401) return "Your session has expired. Please sign in again.";
  if (error.response?.status === 403) return "You do not have permission to view management dashboard statistics.";
  const data = error.response?.data;
  if (!data) return "Unable to connect to the server. Check your connection and try again.";
  if (typeof data === "string") return data;
  if (data.detail) return String(data.detail);
  return Object.entries(data).map(([key, value]) => `${key}: ${Array.isArray(value) ? value.join(", ") : String(value)}`).join(" · ");
}

async function fetchProperties(signal) {
  const rows = [];
  let page = 1;
  let next = true;
  while (next) {
    const response = await api.get("properties/", { params: { page, page_size: 100 }, signal });
    if (Array.isArray(response.data)) return response.data;
    rows.push(...(response.data.results || []));
    next = Boolean(response.data.next);
    page += 1;
  }
  return rows;
}

function OccupancyDonut({ portfolio }) {
  const total = Number(portfolio?.total_units || 0);
  const parts = [
    { key: "occupied", label: "Occupied", count: Number(portfolio?.occupied_units || 0) },
    { key: "available", label: "Available", count: Number(portfolio?.available_units || 0) },
    { key: "maintenance", label: "Maintenance", count: Number(portfolio?.maintenance_units || 0) },
  ];
  const circumference = 2 * Math.PI * 43;
  let offset = 0;
  return <div className="dash-occupancy-visual">
    {total === 0 ? <div className="dash-donut-empty"><Home size={27} /><span>No units in this portfolio</span></div> : <svg className="dash-donut" viewBox="0 0 120 120" role="img" aria-label={`Unit distribution: ${number(parts[0].count)} occupied, ${number(parts[1].count)} available and ${number(parts[2].count)} in maintenance`}>
      <circle cx="60" cy="60" r="43" fill="none" stroke="#e2e8f0" strokeWidth="18" />
      {parts.filter((part) => part.count > 0).map((part) => {
        const length = circumference * part.count / total;
        const node = <circle key={part.key} cx="60" cy="60" r="43" fill="none" stroke={COLORS[part.key]} strokeWidth="18" strokeDasharray={`${length} ${circumference - length}`} strokeDashoffset={-offset} transform="rotate(-90 60 60)" />;
        offset += length;
        return node;
      })}
      <text x="60" y="57" textAnchor="middle" className="dash-donut-value">{percent(portfolio?.occupancy_rate)}</text>
      <text x="60" y="72" textAnchor="middle" className="dash-donut-caption">occupied</text>
    </svg>}
    <div className="dash-occupancy-legend">
      {parts.map((part) => <div key={part.key}><span><i style={{ backgroundColor: COLORS[part.key] }} />{part.label}</span><strong>{number(part.count)}</strong></div>)}
    </div>
  </div>;
}

function OccupancyTrendMini({ buckets = [], loading }) {
  if (loading) return <div className="dash-trend-empty">Loading trend data…</div>;
  const points = buckets.filter((bucket) => bucket.occupancy_rate_excluding_maintenance !== null && bucket.occupancy_rate_excluding_maintenance !== undefined);
  if (!points.length) return <div className="dash-trend-empty">No occupancy trend data is available for this period.</div>;
  const width = 620;
  const height = 180;
  const left = 28;
  const right = width - 10;
  const top = 14;
  const bottom = height - 28;
  const x = (index) => left + (points.length === 1 ? 0 : (right - left) * index / (points.length - 1));
  const y = (value) => bottom - (Math.max(0, Math.min(100, Number(value))) / 100) * (bottom - top);
  const line = points.map((point, index) => `${x(index)},${y(point.occupancy_rate_excluding_maintenance)}`).join(" ");
  const area = `${left},${bottom} ${line} ${right},${bottom}`;
  const labelStep = Math.max(1, Math.ceil(points.length / 5));
  return <div className="dash-trend-chart-wrap"><svg className="dash-trend-chart" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Occupancy trend chart"><defs><linearGradient id="dashTrendFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#00AEEF" stopOpacity=".28" /><stop offset="1" stopColor="#00AEEF" stopOpacity=".03" /></linearGradient></defs>{[0, 50, 100].map((value) => <g key={value}><line x1={left} x2={right} y1={y(value)} y2={y(value)} className="dash-trend-grid" /><text x={left - 7} y={y(value) + 4} textAnchor="end" className="dash-trend-axis">{value}%</text></g>)}<polygon points={area} fill="url(#dashTrendFill)" /><polyline points={line} className="dash-trend-line" />{points.map((point, index) => <circle key={`${point.bucket}-${index}`} cx={x(index)} cy={y(point.occupancy_rate_excluding_maintenance)} r="3.5" className="dash-trend-point"><title>{point.bucket}: {Number(point.occupancy_rate_excluding_maintenance).toFixed(1)}%</title></circle>)}{points.map((point, index) => (index % labelStep === 0 || index === points.length - 1) && <text key={`label-${point.bucket}-${index}`} x={x(index)} y={bottom + 20} textAnchor="middle" className="dash-trend-axis">{point.bucket}</text>)}</svg></div>;
}

function LoadingDashboard() {
  return <div className="dashboard-loading" aria-label="Loading dashboard" aria-busy="true">
    <div className="dash-skeleton-heading" />
    <div className="dash-kpi-grid">{Array.from({ length: 8 }, (_, index) => <div className="dash-skeleton-card" key={index}><i /><b /><span /></div>)}</div>
    <div className="dash-skeleton-panels"><div /><div /></div>
  </div>;
}

function Dashboard() {
  const { user } = useAuth();
  const isManager = Boolean(user?.is_superuser || user?.roles?.some((role) => MANAGEMENT_ROLES.includes(role)));
  const [data, setData] = useState(null);
  const [properties, setProperties] = useState([]);
  const [property, setProperty] = useState("");
  const [loading, setLoading] = useState(isManager);
  const [error, setError] = useState("");
  const [propertyError, setPropertyError] = useState("");
  const [reload, setReload] = useState(0);
  const [lastUpdated, setLastUpdated] = useState(null);
  const [showAllActivity, setShowAllActivity] = useState(false);
  const [trendData, setTrendData] = useState(null);
  const [trendLoading, setTrendLoading] = useState(false);

  useEffect(() => {
    if (!isManager) return undefined;
    const controller = new AbortController();
    fetchProperties(controller.signal)
      .then((rows) => { if (!controller.signal.aborted) setProperties(rows); })
      .catch((requestError) => { if (!controller.signal.aborted) setPropertyError(getError(requestError)); });
    return () => controller.abort();
  }, [isManager]);

  useEffect(() => {
    if (!isManager) return undefined;
    const controller = new AbortController();
    async function loadDashboard() {
      setLoading(true);
      setError("");
      try {
        const response = await api.get("dashboard/", {
          params: property ? { property } : {},
          signal: controller.signal,
        });
        if (!controller.signal.aborted) {
          setData(response.data);
          setLastUpdated(new Date());
          setShowAllActivity(false);
        }
      } catch (requestError) {
        if (!controller.signal.aborted) {
          setData(null);
          setError(getError(requestError));
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    loadDashboard();
    return () => controller.abort();
  }, [isManager, property, reload]);

  useEffect(() => {
    if (!isManager) return undefined;
    const controller = new AbortController();
    setTrendLoading(true);
    api.get("occupancy-reports/trends/", { params: { granularity: "monthly", ...(property ? { property } : {}) }, signal: controller.signal })
      .then((response) => { if (!controller.signal.aborted) setTrendData(response.data); })
      .catch(() => { if (!controller.signal.aborted) setTrendData(null); })
      .finally(() => { if (!controller.signal.aborted) setTrendLoading(false); });
    return () => controller.abort();
  }, [isManager, property, reload]);

  const financialWarnings = useMemo(() => [...new Set(data?.rent?.reconciliation_warnings || [])], [data]);
  const dataQualityWarnings = useMemo(() => (data?.data_quality_warnings || []).filter((warning) => warning !== OCCUPANCY_METHODOLOGY_NOTE), [data]);
  const activity = data?.recent_activity || [];
  const visibleActivity = showAllActivity ? activity : activity.slice(0, 5);

  if (!isManager) {
    const tenantActions = [
      { title: "My Leases", description: "Review your lease details and dates.", path: "/leases", icon: FileText },
      { title: "Rent & Payments", description: "View your rent schedules and payment history.", path: "/rent-payments", icon: CreditCard },
      { title: "Security Deposits", description: "Review your deposit account and transactions.", path: "/deposits", icon: Wallet },
      { title: "Maintenance", description: "View or submit requests for your active lease.", path: "/maintenance", icon: Wrench },
      { title: "Invoices & Receipts", description: "Access your authorized billing documents.", path: "/invoices-receipts", icon: CircleDollarSign },
    ];
    return <div className="dashboard-page">
      <header className="dashboard-welcome">
        <div><span className="dashboard-eyebrow">OmniProperties</span><h1>Welcome, {user?.username || "Tenant"}</h1><p>Use your account to review lease, payment, deposit and maintenance information.</p></div>
      </header>
      <section className="dash-tenant-grid" aria-label="Your available modules">
        {tenantActions.map(({ title, description, path, icon: Icon }) => <Link to={path} className="dash-tenant-card" key={path}><span className="dash-icon"><Icon size={20} /></span><span><strong>{title}</strong><small>{description}</small></span><ChevronDown className="dash-tenant-arrow" size={17} /></Link>)}
      </section>
    </div>;
  }

  const portfolio = data?.portfolio;
  const leasing = data?.leasing;
  const applications = data?.applications;
  const rent = data?.rent;
  const deposits = data?.deposits;
  const maintenance = data?.maintenance;
  const renewal = data?.renewal_alerts;
  const unresolvedMaintenance = Number(maintenance?.by_status?.open || 0) + Number(maintenance?.by_status?.assigned || 0) + Number(maintenance?.by_status?.in_progress || 0);
  const futureOutstanding = Math.max(0, Number(rent?.outstanding_rent || 0) - Number(rent?.overdue_outstanding_rent || 0));
  const kpis = [
    { title: "Total properties", value: number(portfolio?.total_properties), icon: Building2, path: "/properties", tone: "navy" },
    { title: "Total units", value: number(portfolio?.total_units), icon: DoorOpen, path: "/units", tone: "blue" },
    { title: "Occupancy rate", value: percent(portfolio?.occupancy_rate), icon: Home, path: "/occupancy-reports", tone: "green" },
    { title: "Effective leases", value: number(leasing?.effective_active_lease_count), icon: FileText, path: "/leases", tone: "purple" },
    { title: "Rent collected", value: money(rent?.total_rent_payments), icon: CreditCard, path: "/rent-payments", tone: "green" },
    { title: "Outstanding rent", value: money(rent?.outstanding_rent), icon: CircleDollarSign, path: "/rent-payments", tone: "amber" },
    { title: "Unresolved maintenance", value: number(unresolvedMaintenance), icon: Wrench, path: "/maintenance", tone: "orange" },
    { title: "Expiring within 90 days", value: number(renewal?.summary?.expiring_within_90_days), icon: CalendarClock, path: "/renewal-alerts", tone: "red" },
  ];
  const attention = [
    { title: "Overdue rent", value: money(rent?.overdue_outstanding_rent), count: Number(rent?.overdue_schedule_count || 0), description: "Schedules past due with an unpaid balance.", path: "/rent-payments", icon: CircleDollarSign, active: Number(rent?.overdue_schedule_count || 0) > 0 },
    { title: "Urgent maintenance", value: number(maintenance?.urgent_unresolved_count), count: Number(maintenance?.urgent_unresolved_count || 0), description: "Urgent requests that remain unresolved.", path: "/maintenance", icon: ShieldAlert, active: Number(maintenance?.urgent_unresolved_count || 0) > 0 },
    { title: "Leases expiring within 30 days", value: number(renewal?.summary?.expiring_within_30_days), count: Number(renewal?.summary?.expiring_within_30_days || 0), description: "Active leases ending within the next 30 days.", path: "/renewal-alerts", icon: CalendarClock, active: Number(renewal?.summary?.expiring_within_30_days || 0) > 0 },
    { title: "Overdue lease processing", value: number(renewal?.summary?.overdue_processing), count: Number(renewal?.summary?.overdue_processing || 0), description: "Active leases past their end date.", path: "/renewal-alerts", icon: AlertTriangle, active: Number(renewal?.summary?.overdue_processing || 0) > 0 },
    { title: "Actionable applications", value: number(applications?.actionable_count), count: Number(applications?.actionable_count || 0), description: "Pending or under-review applications.", path: "/applications", icon: ClipboardList, active: Number(applications?.actionable_count || 0) > 0 },
    { title: "Availability conflicts", value: number(portfolio?.units_with_availability_conflicts), count: Number(portfolio?.units_with_availability_conflicts || 0), description: "Units with a stored-status and lease/maintenance conflict.", path: "/occupancy-reports", icon: AlertTriangle, active: Number(portfolio?.units_with_availability_conflicts || 0) > 0 },
  ];
  const hasAttention = attention.some((item) => item.active) || financialWarnings.length > 0;
  const quickLinks = [
    ["Properties", "/properties", Building2], ["Units", "/units", DoorOpen],
    ["Applications", "/applications", ClipboardList], ["Leases", "/leases", FileText],
    ["Rent & Payments", "/rent-payments", CreditCard], ["Maintenance", "/maintenance", Wrench],
    ["Occupancy Reports", "/occupancy-reports", Activity],
  ];

  return <div className="dashboard-page">
    <header className="dashboard-welcome">
      <div className="dashboard-welcome-copy"><span className="dashboard-eyebrow">Management / Portfolio</span><h1>Portfolio overview</h1><p>Welcome back, {user?.username || "User"}. Here’s your property portfolio at a glance.</p></div>
      <div className="dashboard-controls">
        <label className="dashboard-property-select"><span>Property scope</span><select aria-label="Select dashboard property" value={property} onChange={(event) => setProperty(event.target.value)}><option value="">All authorized properties</option>{properties.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}</select></label>
        <Link className="dash-create-button" to="/leases"><Plus size={16} /> Create lease</Link>
        <button className="dash-refresh-button" type="button" onClick={() => setReload((current) => current + 1)} disabled={loading}><RefreshCw size={16} className={loading ? "dash-spin" : ""} />{loading ? "Refreshing" : "Refresh"}</button>
      </div>
      <div className="dashboard-date-row"><span>{property ? `Showing ${properties.find((item) => String(item.id) === property)?.name || "selected property"}` : "Showing all properties in your authorized scope"}</span><span>Server date: <strong>{data ? dateOnly(data.server_date) : "—"}</strong></span>{lastUpdated && <span className="dashboard-updated">Updated {dateTime(lastUpdated)}</span>}</div>
    </header>

    {propertyError && <div className="dash-inline-warning"><AlertTriangle size={17} /><span>Property options could not be loaded. Showing the all-authorized scope. {propertyError}</span></div>}
    {error && <div className="dash-error" role="alert"><AlertTriangle size={19} /><div><strong>Dashboard could not be loaded</strong><p>{error}</p><button type="button" onClick={() => setReload((current) => current + 1)}><RefreshCw size={15} /> Retry</button></div></div>}
    {loading && <LoadingDashboard />}

    {!loading && data && <>
      <section className="dash-kpi-grid" aria-label="Portfolio key metrics">
        {kpis.map(({ title, value, icon: Icon, path, tone }) => <Link className="dash-kpi-card" to={path} key={title}><span className={`dash-kpi-icon ${tone}`}><Icon size={20} /></span><span className="dash-kpi-label">{title}</span><strong className="dash-kpi-value">{value}</strong><span className="dash-kpi-link">View details</span></Link>)}
      </section>

      {Number(portfolio?.total_properties || 0) === 0 && <div className="dash-empty-portfolio"><Building2 size={25} /><div><strong>No properties in this scope</strong><p>There are no authorized properties matching the current selection.</p></div></div>}

      <div className="dash-content-grid">
        <section className="content-card dash-panel dash-trend-panel"><div className="dash-panel-heading"><div><h2>Occupancy trend</h2><p>Maintenance-adjusted occupancy across the selected portfolio</p></div><Link to="/occupancy-reports">View reports</Link></div><OccupancyTrendMini buckets={trendData?.buckets} loading={trendLoading} /></section>
        <section className="content-card dash-panel dash-occupancy-panel"><div className="dash-panel-heading"><div><h2>Occupancy overview</h2><p>Current stored unit status across the selected portfolio</p></div><Link to="/occupancy-reports">Occupancy reports</Link></div>
          <OccupancyDonut portfolio={portfolio} />
          <div className="dash-occupancy-extra"><div><span>Maintenance-adjusted occupancy</span><strong>{percent(portfolio?.occupancy_rate_excluding_maintenance)}</strong></div><div><span>Availability conflicts</span><strong className={Number(portfolio?.units_with_availability_conflicts) ? "dash-warn-text" : ""}>{number(portfolio?.units_with_availability_conflicts)}</strong></div><div><span>Unit status discrepancies</span><strong>{number(portfolio?.unit_status_discrepancies)}</strong></div></div>
        </section>

        <section className="content-card dash-panel"><div className="dash-panel-heading"><div><h2>Financial overview</h2><p>Collectible scheduled rent and recorded payment activity</p></div><Link to="/rent-payments">Rent &amp; Payments</Link></div>
          <div className="dash-financial-total"><span>Total collectible scheduled rent</span><strong>{money(rent?.total_scheduled_rent)}</strong></div>
          <div className="dash-financial-grid"><div><span>Recorded rent payments</span><strong>{money(rent?.total_rent_payments)}</strong><small>Includes history on cancelled schedules</small></div><div><span>Applied to collectible schedules</span><strong>{money(rent?.payments_on_collectible_schedules)}</strong></div><div><span>Outstanding scheduled rent</span><strong>{money(rent?.outstanding_rent)}</strong><small>{money(futureOutstanding)} future · {money(rent?.overdue_outstanding_rent)} overdue</small></div><div><span>Overdue schedules</span><strong>{number(rent?.overdue_schedule_count)}</strong></div></div>
          <div className="dash-collection"><div><span>Collection rate</span><strong>{percent(rent?.collection_rate)}</strong></div><div className="dash-progress" role="progressbar" aria-label="Rent collection rate" aria-valuemin="0" aria-valuemax="100" aria-valuenow={rent?.collection_rate === null ? undefined : Math.max(0, Math.min(100, Number(rent?.collection_rate || 0)))}><i style={{ width: `${Math.max(0, Math.min(100, Number(rent?.collection_rate || 0)))}%` }} /></div></div>
          {Number(rent?.payments_on_cancelled_schedules || 0) > 0 && <div className="dash-inline-warning"><AlertTriangle size={16} /><span>{money(rent.payments_on_cancelled_schedules)} of historical payments are attached to cancelled schedules and excluded from collectible payment rate.</span></div>}
        </section>

        <section className="content-card dash-panel"><div className="dash-panel-heading"><div><h2>Security deposits</h2><p>Deposit balances are separate from rent payments</p></div><Link to="/deposits">Security Deposits</Link></div>
          <div className="dash-deposit-grid">{[["Required", deposits?.required_amount], ["Received", deposits?.total_received], ["Outstanding", deposits?.outstanding_amount], ["Currently held", deposits?.balance_held], ["Refunded", deposits?.total_refunded], ["Deducted", deposits?.total_deducted]].map(([label, value]) => <div key={label}><span>{label}</span><strong>{money(value)}</strong></div>)}</div>
          {(data.data_quality_warnings || []).filter((warning) => /deposit account/i.test(warning)).map((warning) => <div className="dash-inline-warning" key={warning}><AlertTriangle size={16} /><span>{warning}</span></div>)}
        </section>

        <section className="content-card dash-panel"><div className="dash-panel-heading"><div><h2>Leasing &amp; applications</h2><p>Tenant and application workflow</p></div><Link to="/tenants">Tenants</Link></div>
          <div className="dash-leasing-numbers"><Link to="/tenants"><Users size={17} /><span>Active tenants</span><strong>{number(leasing?.active_tenant_count)}</strong></Link><Link to="/leases"><FileText size={17} /><span>Effective leases</span><strong>{number(leasing?.effective_active_lease_count)}</strong></Link><Link to="/leases"><CalendarClock size={17} /><span>Scheduled leases</span><strong>{number(leasing?.scheduled_lease_count)}</strong></Link><Link to="/leases"><FileText size={17} /><span>Draft leases</span><strong>{number(leasing?.draft_lease_count)}</strong></Link></div>
          <div className="dash-application-status"><div className="dash-subheading"><h3>Applications</h3><Link to="/applications">View applications</Link></div><div className="dash-status-list">{Object.entries(APP_STATUS_LABELS).map(([key, label]) => <div key={key}><span>{label}</span><strong>{number(applications?.by_status?.[key])}</strong></div>)}</div><p className="dash-actionable-copy">{number(applications?.actionable_count)} pending or under-review applications need workflow attention.</p></div>
        </section>

        <section className="content-card dash-panel"><div className="dash-panel-heading"><div><h2>Maintenance</h2><p>Request status across the authorized portfolio</p></div><Link to="/maintenance">Maintenance</Link></div>
          <div className="dash-maintenance-grid">{[["Open", "open"], ["Assigned", "assigned"], ["In progress", "in_progress"], ["Completed", "completed"], ["Cancelled", "cancelled"]].map(([label, key]) => <div key={key}><span>{label}</span><strong>{number(maintenance?.by_status?.[key])}</strong></div>)}</div>
          <div className={`dash-urgent-row ${Number(maintenance?.urgent_unresolved_count) ? "is-urgent" : ""}`}><ShieldAlert size={17} /><span>Urgent unresolved requests</span><strong>{number(maintenance?.urgent_unresolved_count)}</strong></div>
        </section>

        <section className="content-card dash-panel dash-renewal-summary"><div className="dash-panel-heading"><div><h2>Lease renewal summary</h2><p>Cumulative active-lease expiration windows</p></div><Link to="/renewal-alerts">Renewal alerts</Link></div>
          <div className="dash-renewal-grid">{[7, 30, 60, 90].map((days) => <Link to="/renewal-alerts" key={days}><span>Within {days} days</span><strong>{number(renewal?.summary?.[`expiring_within_${days}_days`])}</strong></Link>)}</div>
          <div className={`dash-renewal-overdue ${Number(renewal?.summary?.overdue_processing) > 0 ? "is-warning" : "is-clear"}`}>
            {Number(renewal?.summary?.overdue_processing) > 0 ? <AlertTriangle size={16} /> : <CheckCircle2 size={16} />}
            <span>Overdue for expiration processing</span><strong>{number(renewal?.summary?.overdue_processing)}</strong>
          </div>
        </section>

        <section className="content-card dash-panel dash-attention-panel"><div className="dash-panel-heading"><div><h2>Requires attention</h2><p>Items from current rent, maintenance, leasing and application data</p></div></div>
          {!hasAttention ? <div className="dash-all-clear"><CheckCircle2 size={24} /><div><strong>All clear</strong><p>No overdue rent, urgent unresolved maintenance, near-term lease alerts, actionable applications or reported occupancy conflicts.</p></div></div> : <div className="dash-attention-list">
            {attention.filter((item) => item.active).map(({ title, value, description, path, icon: Icon }) => <Link to={path} key={title}><span className="dash-attention-icon"><Icon size={18} /></span><span><strong>{title}</strong><small>{description}</small></span><b>{value}</b></Link>)}
            {financialWarnings.map((warning) => <div className="dash-attention-warning" key={warning}><AlertTriangle size={18} /><span><strong>Financial or data reconciliation</strong><small>{warning}</small></span></div>)}
          </div>}
          <div className="dash-quick-actions"><span className="dashboard-eyebrow">Quick actions</span><div>{quickLinks.map(([label, path, Icon]) => <Link to={path} key={path}><Icon size={15} />{label}</Link>)}</div></div>
        </section>

        <section className="content-card dash-panel dash-activity-panel"><div className="dash-panel-heading"><div><h2>Recent activity</h2><p>Latest recorded events for authorized properties</p></div></div>
          {!activity.length ? <div className="dash-activity-empty"><Activity size={23} /><span>No recent activity is available.</span></div> : <><ol className="dash-activity-list">{visibleActivity.map((event, index) => {
            const details = EVENT_TYPES[event.type] || { label: "Activity recorded", module: "Dashboard", path: null, icon: Activity };
            const Icon = details.icon;
            return <li key={`${event.type}-${event.record_id}-${index}`}><span className="dash-activity-icon"><Icon size={16} /></span><div className="dash-activity-copy"><strong>{details.label}</strong><span>{event.property_name || "Property unavailable"} · {details.module}</span></div><time dateTime={event.timestamp}>{dateTime(event.timestamp)}</time>{details.path && <Link to={details.path} aria-label={`Open ${details.module}`}>Open</Link>}</li>;
          })}</ol>{activity.length > 5 && <button type="button" className="dash-show-more" onClick={() => setShowAllActivity((value) => !value)}>{showAllActivity ? "Show less" : `Show ${activity.length - 5} more`}</button>}</>}
        </section>
      </div>

      {dataQualityWarnings.length > 0 && <section className="dash-warnings-section"><h2><AlertTriangle size={18} /> Data quality notes</h2><ul>{[...new Set(dataQualityWarnings)].map((warning) => <li key={warning}>{warning}</li>)}</ul></section>}

      <section className="content-card dash-methodology"><details><summary>How this dashboard is calculated</summary><div className="dash-methodology-grid">
        <article><strong>Operational occupancy</strong><p>{data.methodology?.portfolio || "Occupancy uses current stored unit statuses. Calculated availability conflicts are reported separately."}</p><p>Maintenance-adjusted occupancy: occupied units divided by total units excluding maintenance units. A zero denominator is shown as N/A.</p></article>
        <article><strong>Rent collection</strong><p>{data.methodology?.rent || "Cancelled schedules are excluded from collectible rent calculations."}</p><p>Future outstanding rent is the outstanding balance less overdue rent. Recorded payments on cancelled schedules are listed separately.</p></article>
        <article><strong>Security deposits</strong><p>{data.methodology?.deposits || "Deposit amounts are reported separately from rent."}</p></article>
        <article><strong>Renewal windows</strong><p>Expiring-within-7, 30, 60 and 90-day counts are cumulative windows over active leases. Leases already past their end date are counted separately as overdue processing.</p></article>
        <article><strong>Date and currency</strong><p>{data.methodology?.date || "Date-sensitive figures use the server date."} {data.methodology?.currency || "Amounts are displayed in USD."}</p></article>
      </div></details></section>

    </>}
  </div>;
}

export default Dashboard;

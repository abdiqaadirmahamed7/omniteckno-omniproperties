import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  AlertTriangle, CalendarClock, CalendarDays, ChevronLeft, ChevronRight,
  Clock3, Eye, FileText, Search, X,
} from "lucide-react";
import api from "../api/client";
import { useAuth } from "../context/useAuth";
import "./RenewalAlerts.css";

const PAGE_SIZE = 10;
const ALERT_WINDOWS = [7, 30, 60, 90, 180, 365];
const PRIORITIES = ["overdue", "urgent", "high", "medium", "low", "unprioritized"];

function formatMoney(value) {
  if (value === undefined || value === null || value === "") return "—";
  return Number(value).toLocaleString("en-US", { style: "currency", currency: "USD" });
}

function formatDate(value) {
  if (!value) return "—";
  const [year, month, day] = value.split("-").map(Number);
  return new Intl.DateTimeFormat(undefined, {
    year: "numeric", month: "short", day: "numeric", timeZone: "UTC",
  }).format(new Date(Date.UTC(year, month - 1, day)));
}

function priorityLabel(priority) {
  if (!priority) return "Unprioritized";
  if (priority === "overdue") return "Overdue processing";
  return priority.charAt(0).toUpperCase() + priority.slice(1);
}

function priorityClass(priority) {
  return priority ? `renewal-priority-${priority}` : "renewal-priority-unprioritized";
}

function remainingLabel(days) {
  if (days < 0) return `Overdue by ${Math.abs(days)} ${Math.abs(days) === 1 ? "day" : "days"}`;
  if (days === 0) return "Ends today";
  return `${days} ${days === 1 ? "day" : "days"} remaining`;
}

function getErrorMessage(error) {
  if (error.response?.status === 401) return "Your session has expired. Please sign in again.";
  if (error.response?.status === 403) return "You do not have permission to view lease renewal alerts.";
  const data = error.response?.data;
  if (!data) return "Unable to connect to the server. Please try again.";
  if (typeof data === "string") return data;
  if (Array.isArray(data)) return data.map(String).join(" | ");
  return Object.entries(data).map(([key, value]) => {
    const message = Array.isArray(value) ? value.join(", ") : String(value);
    return key === "detail" ? message : `${key}: ${message}`;
  }).join(" | ");
}

async function fetchAllPages(resource, signal) {
  const items = [];
  let page = 1;
  let hasNext = true;
  while (hasNext) {
    const response = await api.get(resource, {
      params: { page, page_size: 100 },
      signal,
    });
    if (Array.isArray(response.data)) return response.data;
    items.push(...(response.data.results || []));
    hasNext = Boolean(response.data.next);
    page += 1;
  }
  return items;
}

function RenewalAlerts() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const canManage = Boolean(user?.is_superuser
    || user?.roles?.includes("Owner")
    || user?.roles?.includes("Property Manager"));

  const [alerts, setAlerts] = useState([]);
  const [summary, setSummary] = useState({
    expiring_within_90_days: 0,
    expiring_within_60_days: 0,
    expiring_within_30_days: 0,
    expiring_within_7_days: 0,
    overdue_processing: 0,
  });
  const [summaryScope, setSummaryScope] = useState("");
  const [serverDate, setServerDate] = useState("");
  const [alertWindow, setAlertWindow] = useState("90");
  const [propertyFilter, setPropertyFilter] = useState("");
  const [unitFilter, setUnitFilter] = useState("");
  const [tenantFilter, setTenantFilter] = useState("");
  const [priorityFilter, setPriorityFilter] = useState("");
  const [search, setSearch] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [properties, setProperties] = useState([]);
  const [units, setUnits] = useState([]);
  const [tenants, setTenants] = useState([]);
  const [optionsError, setOptionsError] = useState("");
  const [page, setPage] = useState(1);
  const [count, setCount] = useState(0);
  const [hasNext, setHasNext] = useState(false);
  const [hasPrevious, setHasPrevious] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const [selected, setSelected] = useState(null);

  const totalPages = Math.max(1, Math.ceil(count / PAGE_SIZE));
  const visibleUnits = useMemo(() => units.filter((item) =>
    !propertyFilter || String(item.property) === propertyFilter), [units, propertyFilter]);

  useEffect(() => {
    const timer = setTimeout(() => {
      setSearchQuery(search.trim());
      setPage(1);
    }, 300);
    return () => clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    if (!canManage) return undefined;
    const controller = new AbortController();
    async function loadOptions() {
      try {
        const [propertyRows, unitRows, tenantRows] = await Promise.all([
          fetchAllPages("properties/", controller.signal),
          fetchAllPages("units/", controller.signal),
          fetchAllPages("tenants/", controller.signal),
        ]);
        if (!controller.signal.aborted) {
          setProperties(propertyRows);
          setUnits(unitRows);
          setTenants(tenantRows);
        }
      } catch (requestError) {
        if (!controller.signal.aborted) setOptionsError(getErrorMessage(requestError));
      }
    }
    loadOptions();
    return () => controller.abort();
  }, [canManage]);

  useEffect(() => {
    if (!canManage) return undefined;
    const controller = new AbortController();
    async function loadAlerts() {
      setLoading(true);
      setError("");
      const params = {
        days: alertWindow,
        property: propertyFilter,
        unit: unitFilter,
        tenant: tenantFilter,
        priority: priorityFilter,
        search: searchQuery,
        page,
        page_size: PAGE_SIZE,
      };
      Object.keys(params).forEach((key) => {
        if (params[key] === "") delete params[key];
      });
      try {
        const response = await api.get("renewal-alerts/", { params, signal: controller.signal });
        if (!controller.signal.aborted) {
          const data = response.data;
          setAlerts(data.results || []);
          setCount(data.count || 0);
          setHasNext(Boolean(data.next));
          setHasPrevious(Boolean(data.previous));
          setSummary(data.summary || {});
          setSummaryScope(data.summary_scope || "");
          setServerDate(data.current_date || "");
        }
      } catch (requestError) {
        if (!controller.signal.aborted) setError(getErrorMessage(requestError));
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    loadAlerts();
    return () => controller.abort();
  }, [canManage, alertWindow, propertyFilter, unitFilter, tenantFilter, priorityFilter, searchQuery, page, reload]);

  useEffect(() => {
    if (!selected) return undefined;
    const closeOnEscape = (event) => {
      if (event.key === "Escape") setSelected(null);
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [selected]);

  const changeFilter = (setter, value, clearUnit = false) => {
    setter(value);
    if (clearUnit) setUnitFilter("");
    setPage(1);
  };

  const clearFilters = () => {
    setAlertWindow("90");
    setPropertyFilter("");
    setUnitFilter("");
    setTenantFilter("");
    setPriorityFilter("");
    setSearch("");
    setSearchQuery("");
    setPage(1);
  };

  if (!canManage) {
    return <div className="renewal-page"><div className="error" role="alert">You do not have permission to view lease renewal alerts.</div></div>;
  }

  return (
    <div className="renewal-page">
      <div className="page-header renewal-header">
        <div className="page-heading">
          <h1>Lease Renewal Alerts</h1>
          <p>Review active leases approaching their end date or awaiting scheduled lease processing.</p>
        </div>
        <div className="renewal-server-date"><CalendarDays size={17} /> Server date <strong>{formatDate(serverDate)}</strong></div>
      </div>

      <div className="renewal-stats stats-grid" aria-label="Filtered lease renewal summary">
        {[
          ["Expiring within 90 days", "expiring_within_90_days", CalendarClock, "neutral"],
          ["Expiring within 60 days", "expiring_within_60_days", CalendarDays, "blue"],
          ["Expiring within 30 days", "expiring_within_30_days", Clock3, "amber"],
          ["Expiring within 7 days", "expiring_within_7_days", AlertTriangle, "red"],
          ["Overdue processing", "overdue_processing", AlertTriangle, "red"],
        ].map(([title, key, Icon, tone]) => (
          <article className="stat-card renewal-stat-card" key={key}>
            <div className={`stat-icon renewal-stat-icon renewal-tone-${tone}`}><Icon size={21} /></div>
            <p>{title}</p>
            <h2 aria-live="polite">{loading ? "…" : Number(summary[key] || 0).toLocaleString()}</h2>
          </article>
        ))}
      </div>
      <p className="renewal-summary-note">Expiration windows are cumulative. Counts reflect the current filters and alert window, so they are not unrestricted portfolio totals.</p>
      {summaryScope && <p className="renewal-summary-scope">{summaryScope}</p>}

      <section className="content-card renewal-filters-card">
        <div className="renewal-filters">
          <label className="renewal-filter-field renewal-search-field"><span>Search</span><div className="search-box"><Search size={17} /><input aria-label="Search tenant, lease, property or unit" placeholder="Tenant, lease, property or unit" value={search} onChange={(event) => { setSearch(event.target.value); setPage(1); }} /></div></label>
          <label className="renewal-filter-field"><span>Alert window</span><select aria-label="Alert window" value={alertWindow} onChange={(event) => changeFilter(setAlertWindow, event.target.value)}>{ALERT_WINDOWS.map((days) => <option value={days} key={days}>{days} days</option>)}</select></label>
          <label className="renewal-filter-field"><span>Property</span><select aria-label="Filter by property" value={propertyFilter} onChange={(event) => changeFilter(setPropertyFilter, event.target.value, true)}><option value="">All properties</option>{properties.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}</select></label>
          <label className="renewal-filter-field"><span>Unit</span><select aria-label="Filter by unit" value={unitFilter} onChange={(event) => changeFilter(setUnitFilter, event.target.value)}><option value="">All units</option>{visibleUnits.map((item) => <option value={item.id} key={item.id}>{item.unit_number} · {item.property_name}</option>)}</select></label>
          <label className="renewal-filter-field"><span>Tenant</span><select aria-label="Filter by tenant" value={tenantFilter} onChange={(event) => changeFilter(setTenantFilter, event.target.value)}><option value="">All tenants</option>{tenants.map((item) => <option value={item.id} key={item.id}>{item.full_name}</option>)}</select></label>
          <label className="renewal-filter-field"><span>Priority</span><select aria-label="Filter by priority" value={priorityFilter} onChange={(event) => changeFilter(setPriorityFilter, event.target.value)}><option value="">All priorities</option>{PRIORITIES.map((priority) => <option value={priority} key={priority}>{priorityLabel(priority)}</option>)}</select></label>
          <button type="button" className="secondary-button renewal-clear-button" onClick={clearFilters}>Clear filters</button>
        </div>
        {optionsError && <div className="renewal-options-error" role="alert">Unable to load all filter options. {optionsError}</div>}
      </section>

      <section className="content-card renewal-table-card">
        <div className="renewal-table-heading"><div><h2>Renewal alerts</h2><p>{count.toLocaleString()} matching {count === 1 ? "lease" : "leases"}</p></div></div>
        {error ? <div className="renewal-state renewal-error-state" role="alert"><AlertTriangle size={23} /><p>{error}</p><button type="button" className="secondary-button" onClick={() => setReload((value) => value + 1)}>Retry</button></div>
          : loading ? <div className="renewal-state" role="status">Loading renewal alerts…</div>
              : alerts.length === 0 ? <div className="empty-state renewal-empty"><CalendarClock size={42} /><h3>No matching leases</h3><p>No active leases match the selected expiration window and filters. Choose a wider alert window or clear filters to see more leases.</p>{ALERT_WINDOWS.some((days) => days > Number(alertWindow)) ? <label><span>Widen alert window</span><select aria-label="Choose a wider alert window" value="" onChange={(event) => changeFilter(setAlertWindow, event.target.value)}><option value="" disabled>Select a window</option>{ALERT_WINDOWS.filter((days) => days > Number(alertWindow)).map((days) => <option key={days} value={days}>{days} days</option>)}</select></label> : <p className="renewal-max-window-note">The maximum 365 day alert window is selected. Clear filters to broaden the results.</p>}</div>
              : <div className="renewal-table-scroll" role="region" aria-label="Scrollable lease renewal alerts" tabIndex="0"><table className="renewal-table"><thead><tr><th>Lease</th><th>Tenant</th><th>Property / Unit</th><th>Contract dates</th><th>Monthly rent</th><th>Time remaining</th><th>Priority</th><th>Lease stage</th><th>Successor</th><th>Actions</th></tr></thead><tbody>
                {alerts.map((alert) => <tr key={alert.lease_id}>
                  <td><strong className="renewal-lease-number" title={alert.lease_number}>{alert.lease_number}</strong></td>
                  <td><span className="renewal-cell-truncate" title={alert.tenant_name}>{alert.tenant_name}</span></td>
                  <td><span className="renewal-cell-truncate" title={alert.property_name}>{alert.property_name}</span><small>Unit {alert.unit_number}</small></td>
                  <td>{formatDate(alert.start_date)}<small>to {formatDate(alert.end_date)}</small></td>
                  <td>{formatMoney(alert.monthly_rent)}</td>
                  <td><strong className={alert.days_remaining < 0 ? "renewal-overdue-text" : ""}>{remainingLabel(alert.days_remaining)}</strong></td>
                  <td><span className={`renewal-priority ${priorityClass(alert.priority)}`}>{priorityLabel(alert.priority)}</span></td>
                  <td><span className={`renewal-stage ${alert.is_effective ? "renewal-stage-effective" : "renewal-stage-scheduled"}`}>{alert.is_effective ? "Effective" : "Scheduled"}</span></td>
                  <td>{alert.successor ? <span className="renewal-successor-summary"><strong>{alert.successor.lease_number}</strong><small>{alert.successor.relationship === "same_tenant" ? "Same tenant" : "Replacement tenant"}</small></span> : <span className="renewal-no-successor">None confirmed</span>}</td>
                  <td><button type="button" className="renewal-details-button" onClick={() => setSelected(alert)}><Eye size={15} /> Details</button></td>
                </tr>)}
              </tbody></table></div>}
        {!error && <div className="pagination renewal-pagination"><button type="button" className="secondary-button" disabled={!hasPrevious || loading} onClick={() => setPage((value) => Math.max(1, value - 1))}><ChevronLeft size={16} /> Previous</button><span>Page {page} of {totalPages}</span><button type="button" className="secondary-button" disabled={!hasNext || loading} onClick={() => setPage((value) => value + 1)}>Next <ChevronRight size={16} /></button></div>}
      </section>

      {selected && <div className="modal-overlay renewal-modal-overlay" onClick={() => setSelected(null)}><section className="modal-card renewal-details-modal" role="dialog" aria-modal="true" aria-labelledby="renewal-detail-title" onClick={(event) => event.stopPropagation()}>
        <div className="modal-header"><div><h2 id="renewal-detail-title">Lease renewal details</h2><p>{selected.lease_number}</p></div><button type="button" className="icon-button" aria-label="Close lease details" onClick={() => setSelected(null)}><X size={19} /></button></div>
        <div className="renewal-detail-grid">
          {[
            ["Tenant", selected.tenant_name], ["Property", selected.property_name], ["Unit", selected.unit_number],
            ["Contract start", formatDate(selected.start_date)], ["Contract end", formatDate(selected.end_date)],
            ["Monthly rent", formatMoney(selected.monthly_rent)], ["Time remaining", remainingLabel(selected.days_remaining)],
            ["Priority", priorityLabel(selected.priority)], ["Lease stage", selected.is_effective ? "Currently effective" : "Scheduled to begin"],
          ].map(([label, value]) => <div className="renewal-detail-item" key={label}><span>{label}</span><strong>{value}</strong></div>)}
        </div>
        {selected.successor && <div className="renewal-successor-detail"><h3>Confirmed successor lease</h3><dl><dt>Lease</dt><dd>{selected.successor.lease_number}</dd><dt>Tenant</dt><dd>{selected.successor.tenant_name}</dd><dt>Relationship</dt><dd>{selected.successor.relationship === "same_tenant" ? "Same tenant renewal" : "Replacement tenant"}</dd><dt>Contract dates</dt><dd>{formatDate(selected.successor.start_date)} – {formatDate(selected.successor.end_date)}</dd></dl></div>}
        {!selected.successor && <p className="renewal-no-successor-detail">No confirmed successor lease is recorded.</p>}
        <div className="renewal-modal-actions"><button type="button" className="secondary-button" onClick={() => { setSelected(null); navigate("/leases"); }}><FileText size={16} /> View Lease</button></div>
      </section></div>}
    </div>
  );
}

export default RenewalAlerts;

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertCircle, ClipboardList, Clock3, Eye, History, Plus, Search,
  UserCheck, Wrench, X,
} from "lucide-react";
import api from "../api/client";
import { useAuth } from "../context/useAuth";
import "./Maintenance.css";

const PAGE_SIZE = 10;
const CATEGORIES = ["plumbing", "electrical", "hvac", "structural", "appliances", "cleaning", "other"];
const PRIORITIES = ["low", "medium", "high", "urgent"];
const STATUSES = ["open", "assigned", "in_progress", "completed", "cancelled"];

function formatMoney(value) {
  if (value === null || value === undefined || value === "") return "—";
  return Number(value).toLocaleString("en-US", { style: "currency", currency: "USD" });
}

function cents(value) {
  return Math.round(Number(value || 0) * 100);
}

function formatDate(value) {
  if (!value) return "—";
  const parsed = new Date(`${value}T00:00:00Z`);
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleDateString(undefined, {
    timeZone: "UTC", year: "numeric", month: "short", day: "numeric",
  });
}

function formatDateTime(value) {
  if (!value) return "—";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString();
}

function label(value) {
  return (value || "—").split("_").map((word) => word.charAt(0).toUpperCase() + word.slice(1)).join(" ");
}

function localDateString() {
  const today = new Date();
  return `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
}

function getErrorMessage(error) {
  const status = error.response?.status;
  if (status === 401) return "Your session has expired. Sign in again to continue.";
  if (status === 403) return "You do not have permission to perform that maintenance action.";
  const data = error.response?.data;
  if (!data) return "Unable to connect to the server. Please try again.";
  if (typeof data === "string") return data;
  if (Array.isArray(data)) return data.map(String).join(" | ");
  return Object.entries(data).map(([key, value]) => {
    const message = Array.isArray(value) ? value.join(", ") : String(value);
    return key === "detail" || key === "non_field_errors" ? message : `${key}: ${message}`;
  }).join(" | ");
}

async function fetchAllPages(resource, params = {}, signal) {
  const records = [];
  let page = 1;
  let hasNext = true;
  while (hasNext) {
    const response = await api.get(resource, { params: { ...params, page, page_size: 100 }, signal });
    const data = response.data;
    if (Array.isArray(data)) {
      records.push(...data);
      break;
    }
    records.push(...(data.results || []));
    hasNext = Boolean(data.next);
    page += 1;
  }
  return records;
}

function makeEmptyForm() {
  return {
    property: "", unit: "", lease: "", title: "", description: "",
    category: "other", priority: "medium", estimated_cost: "",
    actual_cost: "", resolution_notes: "", assigned_to: "", comment: "", reason: "",
  };
}

function Maintenance() {
  const { user } = useAuth();
  const canManage = Boolean(user?.is_superuser || user?.roles?.includes("Owner") || user?.roles?.includes("Property Manager"));
  const isTenant = Boolean(!canManage && user?.roles?.includes("Tenant"));

  const [requests, setRequests] = useState([]);
  const [allRequests, setAllRequests] = useState([]);
  const [properties, setProperties] = useState([]);
  const [units, setUnits] = useState([]);
  const [activeLeases, setActiveLeases] = useState([]);
  const [count, setCount] = useState(0);
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [hasPrevious, setHasPrevious] = useState(false);
  const [search, setSearch] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [propertyFilter, setPropertyFilter] = useState("");
  const [unitFilter, setUnitFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [priorityFilter, setPriorityFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [assigneeFilter, setAssigneeFilter] = useState("");
  const [createdAfter, setCreatedAfter] = useState("");
  const [createdBefore, setCreatedBefore] = useState("");

  const [loading, setLoading] = useState(true);
  const [summaryLoading, setSummaryLoading] = useState(true);
  const [error, setError] = useState("");
  const [summaryError, setSummaryError] = useState("");
  const [success, setSuccess] = useState("");
  const [reload, setReload] = useState(0);

  const [selected, setSelected] = useState(null);
  const [history, setHistory] = useState([]);
  const [detailsLoading, setDetailsLoading] = useState(false);
  const [detailsError, setDetailsError] = useState("");
  const [modal, setModal] = useState("");
  const [form, setForm] = useState(makeEmptyForm);
  const [formError, setFormError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [eligibleAssignees, setEligibleAssignees] = useState([]);
  const [assigneeLoading, setAssigneeLoading] = useState(false);

  const totalPages = Math.max(1, Math.ceil(count / PAGE_SIZE));
  const summary = useMemo(() => allRequests.reduce((totals, item) => {
    totals.total += 1;
    if (Object.hasOwn(totals, item.status)) totals[item.status] += 1;
    totals.actualCost += cents(item.actual_cost);
    return totals;
  }, {
    total: 0, open: 0, assigned: 0, in_progress: 0, completed: 0, cancelled: 0, actualCost: 0,
  }), [allRequests]);

  const propertyOptions = useMemo(() => {
    if (canManage) return properties.map((item) => ({ id: item.id, name: item.name }));
    const options = new Map();
    allRequests.forEach((item) => {
      if (item.property !== null && item.property !== undefined) options.set(String(item.property), item.property_name);
    });
    return [...options].map(([id, name]) => ({ id, name }));
  }, [allRequests, canManage, properties]);

  const unitOptions = useMemo(() => {
    if (canManage) return units;
    const options = new Map();
    allRequests.forEach((item) => options.set(String(item.unit), {
      id: item.unit, unit_number: item.unit_number, property: item.property, property_name: item.property_name,
    }));
    activeLeases.forEach((lease) => options.set(String(lease.unit), {
      id: lease.unit, unit_number: lease.unit_number, property_name: lease.property_name,
    }));
    return [...options.values()];
  }, [activeLeases, allRequests, canManage, units]);

  const assigneeOptions = useMemo(() => {
    const options = new Map();
    allRequests.forEach((item) => {
      if (item.assigned_to !== null && item.assigned_to !== undefined) {
        options.set(String(item.assigned_to), { id: item.assigned_to, name: item.assigned_to_name || `User ${item.assigned_to}` });
      }
    });
    return [...options.values()].sort((a, b) => a.name.localeCompare(b.name));
  }, [allRequests]);

  useEffect(() => {
    const timer = setTimeout(() => {
      setSearchQuery(search.trim());
      setPage(1);
    }, 300);
    return () => clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    const controller = new AbortController();
    async function loadRows() {
      setLoading(true);
      setError("");
      const params = {
        search: searchQuery, property: propertyFilter, unit: unitFilter,
        category: categoryFilter, priority: priorityFilter, status: statusFilter,
        assigned_to: assigneeFilter, created_after: createdAfter,
        created_before: createdBefore, page, page_size: PAGE_SIZE,
      };
      Object.keys(params).forEach((key) => {
        if (params[key] === "") delete params[key];
      });
      try {
        const response = await api.get("maintenance-requests/", { params, signal: controller.signal });
        if (!controller.signal.aborted) {
          setRequests(response.data.results || []);
          setCount(response.data.count || 0);
          setHasNext(Boolean(response.data.next));
          setHasPrevious(Boolean(response.data.previous));
        }
      } catch (requestError) {
        if (!controller.signal.aborted) setError(getErrorMessage(requestError));
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    loadRows();
    return () => controller.abort();
  }, [assigneeFilter, categoryFilter, createdAfter, createdBefore, page, priorityFilter, propertyFilter, reload, searchQuery, statusFilter, unitFilter]);

  useEffect(() => {
    const controller = new AbortController();
    async function loadDashboardData() {
      setSummaryLoading(true);
      setSummaryError("");
      try {
        const [records, propertyRows, unitRows, leaseRows] = await Promise.all([
          fetchAllPages("maintenance-requests/", {}, controller.signal),
          canManage ? fetchAllPages("properties/", {}, controller.signal) : Promise.resolve([]),
          canManage ? fetchAllPages("units/", {}, controller.signal) : Promise.resolve([]),
          fetchAllPages("leases/", { status: "active" }, controller.signal),
        ]);
        if (controller.signal.aborted) return;
        setAllRequests(records);
        setProperties(propertyRows);
        setUnits(unitRows);
        const today = localDateString();
        setActiveLeases(leaseRows.filter((item) => item.status === "active"
          && item.start_date <= today && item.end_date >= today));
      } catch (requestError) {
        if (!controller.signal.aborted) setSummaryError(getErrorMessage(requestError));
      } finally {
        if (!controller.signal.aborted) setSummaryLoading(false);
      }
    }
    loadDashboardData();
    return () => controller.abort();
  }, [canManage, reload]);

  const loadDetails = useCallback(async (requestId) => {
    setDetailsLoading(true);
    setDetailsError("");
    try {
      const [detailResponse, historyRows] = await Promise.all([
        api.get(`maintenance-requests/${requestId}/`),
        fetchAllPages(`maintenance-requests/${requestId}/history/`),
      ]);
      setSelected(detailResponse.data);
      setHistory(historyRows);
    } catch (requestError) {
      setDetailsError(getErrorMessage(requestError));
    } finally {
      setDetailsLoading(false);
    }
  }, []);

  const openDetails = async (item) => {
    setSelected(item);
    setHistory([]);
    setDetailsError("");
    setModal("details");
    await loadDetails(item.id);
  };

  const openCreate = () => {
    setForm(makeEmptyForm());
    setFormError("");
    setModal("create");
  };

  const openEdit = (item) => {
    setForm({
      ...makeEmptyForm(), title: item.title || "", description: item.description || "",
      category: item.category || "other", priority: item.priority || "medium",
      estimated_cost: item.estimated_cost ?? "", actual_cost: item.actual_cost ?? "",
      resolution_notes: item.resolution_notes || "",
    });
    setFormError("");
    setModal("edit");
  };

  const openAssign = async () => {
    setForm({ ...makeEmptyForm(), assigned_to: "", comment: "" });
    setFormError("");
    setEligibleAssignees([]);
    setAssigneeLoading(true);
    setModal("assign");
    try {
      const response = await api.get("maintenance-requests/eligible-assignees/", {
        params: { unit: selected.unit },
      });
      setEligibleAssignees(Array.isArray(response.data) ? response.data : response.data.results || []);
    } catch (requestError) {
      setFormError(getErrorMessage(requestError));
    } finally {
      setAssigneeLoading(false);
    }
  };

  const refreshAfterAction = async (requestId) => {
    setReload((value) => value + 1);
    await loadDetails(requestId);
  };

  const submitForm = async (event) => {
    event.preventDefault();
    if (submitting) return;
    setFormError("");
    setSubmitting(true);
    try {
      if (modal === "create") {
        const payload = {
          unit: isTenant ? Number(form.unit) : Number(form.unit),
          title: form.title.trim(), description: form.description.trim(), category: form.category,
        };
        if (isTenant) payload.lease = Number(form.lease);
        else {
          payload.lease = form.lease ? Number(form.lease) : null;
          payload.priority = form.priority;
          if (form.estimated_cost !== "") payload.estimated_cost = form.estimated_cost;
        }
        const response = await api.post("maintenance-requests/", payload);
        setSuccess(`Maintenance request ${response.data.request_number} created.`);
        setModal("");
        setPage(1);
        setReload((value) => value + 1);
      } else if (modal === "edit") {
        const payload = {
          title: form.title.trim(), description: form.description.trim(), category: form.category,
          priority: form.priority, estimated_cost: form.estimated_cost === "" ? null : form.estimated_cost,
          actual_cost: form.actual_cost === "" ? null : form.actual_cost,
          resolution_notes: form.resolution_notes,
        };
        await api.patch(`maintenance-requests/${selected.id}/`, payload);
        setSuccess(`Request ${selected.request_number} updated.`);
        await refreshAfterAction(selected.id);
        setModal("details");
      } else if (modal === "assign") {
        await api.post(`maintenance-requests/${selected.id}/assign/`, {
          assigned_to: Number(form.assigned_to), comment: form.comment.trim(),
        });
        setSuccess(`Request ${selected.request_number} assigned.`);
        await refreshAfterAction(selected.id);
        setModal("details");
      } else if (modal === "complete") {
        const payload = { resolution_notes: form.resolution_notes.trim() };
        if (form.actual_cost !== "") payload.actual_cost = form.actual_cost;
        await api.post(`maintenance-requests/${selected.id}/complete/`, payload);
        setSuccess(`Request ${selected.request_number} completed.`);
        await refreshAfterAction(selected.id);
        setModal("details");
      } else if (modal === "cancel") {
        await api.post(`maintenance-requests/${selected.id}/cancel/`, { reason: form.reason.trim() });
        setSuccess(`Request ${selected.request_number} cancelled.`);
        await refreshAfterAction(selected.id);
        setModal("details");
      }
    } catch (requestError) {
      setFormError(getErrorMessage(requestError));
    } finally {
      setSubmitting(false);
    }
  };

  const startWork = async () => {
    if (submitting || !selected) return;
    setSubmitting(true);
    setDetailsError("");
    try {
      await api.post(`maintenance-requests/${selected.id}/start/`, {});
      setSuccess(`Work started for ${selected.request_number}.`);
      await refreshAfterAction(selected.id);
    } catch (requestError) {
      setDetailsError(getErrorMessage(requestError));
    } finally {
      setSubmitting(false);
    }
  };

  const askCancel = () => {
    if (window.confirm(`Cancel maintenance request ${selected.request_number}? You will be asked to provide a reason.`)) {
      setForm({ ...makeEmptyForm(), reason: "" });
      setFormError("");
      setModal("cancel");
    }
  };

  const clearFilters = () => {
    setSearch(""); setSearchQuery(""); setPropertyFilter(""); setUnitFilter("");
    setCategoryFilter(""); setPriorityFilter(""); setStatusFilter("");
    setAssigneeFilter(""); setCreatedAfter(""); setCreatedBefore(""); setPage(1);
  };

  const changeForm = (key, value) => setForm((current) => ({ ...current, [key]: value }));
  const availableUnits = canManage ? units.filter((unit) => !form.property || String(unit.property) === String(form.property)) : unitOptions;
  const availableLeases = activeLeases.filter((lease) => !form.unit || String(lease.unit) === String(form.unit));
  const selectedTenantLease = activeLeases.find((lease) => String(lease.id) === String(form.lease));
  const detailFields = selected ? [
    ["Request number", selected.request_number], ["Title", selected.title],
    ["Property", selected.property_name], ["Property record", selected.property],
    ["Unit", `${selected.unit_number || ""} (${selected.unit})`],
    ["Tenant", selected.tenant_name || "Not linked to a lease"],
    ["Tenant record", selected.tenant ?? "—"], ["Category", label(selected.category)],
    ["Priority", label(selected.priority)], ["Status", label(selected.status)],
    ["Assigned to", selected.assigned_to_name || "Unassigned"],
    ["Estimated cost", formatMoney(selected.estimated_cost)], ["Actual cost", formatMoney(selected.actual_cost)],
    ["Created by", selected.created_by_name], ["Created", formatDateTime(selected.created_at)],
    ["Last updated", formatDateTime(selected.updated_at)], ["Assigned at", formatDateTime(selected.assigned_at)],
    ["Started at", formatDateTime(selected.started_at)], ["Completed at", formatDateTime(selected.completed_at)],
    ["Resolution notes", selected.resolution_notes || "—"],
  ] : [];

  return (
    <div className="maintenance-page">
      <div className="page-header">
        <div className="page-heading">
          <h1>Maintenance</h1>
          <p>Track maintenance requests, assignments and resolutions.</p>
        </div>
        <div className="maintenance-header-actions">
          {isTenant && <span className="maintenance-readonly-note">You can submit and view your maintenance requests.</span>}
          {(canManage || isTenant) && <button type="button" className="primary-button" onClick={openCreate}><Plus size={17} /> New Request</button>}
        </div>
      </div>

      {error && <div className="listing-error" role="alert">{error}</div>}
      {success && <div className="listing-success" role="status" aria-live="polite">{success}</div>}
      {summaryError && <div className="listing-error" role="alert">Dashboard summary unavailable: {summaryError}</div>}

      <section className="maintenance-stats" aria-label="Maintenance summary">
        {[
          ["Total Requests", summary.total, ClipboardList], ["Open", summary.open, AlertCircle],
          ["Assigned", summary.assigned, UserCheck], ["In Progress", summary.in_progress, Wrench],
          ["Completed", summary.completed, Clock3], ["Cancelled", summary.cancelled, X],
          ["Actual Maintenance Costs", summary.actualCost, null],
        ].map(([title, value, Icon]) => (
          <article className="stat-card maintenance-stat" key={title}>
            {Icon && <div className="stat-icon"><Icon size={21} /></div>}
            {!Icon && <div className="stat-icon maintenance-dollar-icon" aria-hidden="true">$</div>}
            <p>{title}</p>
            <h2 aria-live="polite">{summaryLoading ? "—" : title === "Actual Maintenance Costs" ? formatMoney(value / 100) : Number(value).toLocaleString()}</h2>
            {title === "Actual Maintenance Costs" && !summaryLoading && <small>Actual costs recorded; estimates are shown separately.</small>}
          </article>
        ))}
      </section>

      <section className="content-card maintenance-content">
        <div className="maintenance-filters">
          <label className="search-box maintenance-search">
            <Search size={18} aria-hidden="true" />
            <input aria-label="Search maintenance requests" placeholder="Search request, title, tenant, property, unit..." value={search} onChange={(event) => setSearch(event.target.value)} />
          </label>
          {canManage && <label className="maintenance-filter-field"><span>Property</span><select aria-label="Filter by property" value={propertyFilter} onChange={(event) => { setPropertyFilter(event.target.value); setUnitFilter(""); setPage(1); }}><option value="">All properties</option>{propertyOptions.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}</select></label>}
          <label className="maintenance-filter-field"><span>Unit</span><select aria-label="Filter by unit" value={unitFilter} onChange={(event) => { setUnitFilter(event.target.value); setPage(1); }}><option value="">All units</option>{unitOptions.filter((item) => !propertyFilter || String(item.property) === String(propertyFilter)).map((item) => <option value={item.id} key={item.id}>{item.unit_number}{item.property_name ? ` · ${item.property_name}` : ""}</option>)}</select></label>
          <label className="maintenance-filter-field"><span>Category</span><select value={categoryFilter} onChange={(event) => { setCategoryFilter(event.target.value); setPage(1); }}><option value="">All categories</option>{CATEGORIES.map((item) => <option value={item} key={item}>{label(item)}</option>)}</select></label>
          <label className="maintenance-filter-field"><span>Priority</span><select value={priorityFilter} onChange={(event) => { setPriorityFilter(event.target.value); setPage(1); }}><option value="">All priorities</option>{PRIORITIES.map((item) => <option value={item} key={item}>{label(item)}</option>)}</select></label>
          <label className="maintenance-filter-field"><span>Status</span><select value={statusFilter} onChange={(event) => { setStatusFilter(event.target.value); setPage(1); }}><option value="">All statuses</option>{STATUSES.map((item) => <option value={item} key={item}>{label(item)}</option>)}</select></label>
          <label className="maintenance-filter-field"><span>Assignee</span><select value={assigneeFilter} onChange={(event) => { setAssigneeFilter(event.target.value); setPage(1); }}><option value="">All assignees</option>{assigneeOptions.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}</select></label>
          <label className="maintenance-filter-field"><span>Created from</span><input type="date" value={createdAfter} onChange={(event) => { setCreatedAfter(event.target.value); setPage(1); }} /></label>
          <label className="maintenance-filter-field"><span>Created to</span><input type="date" value={createdBefore} onChange={(event) => { setCreatedBefore(event.target.value); setPage(1); }} /></label>
          <button type="button" className="secondary-button maintenance-clear" onClick={clearFilters}>Clear Filters</button>
        </div>
        <div className="maintenance-result-count">{loading ? "Loading requests..." : `${count.toLocaleString()} maintenance requests`}</div>
        <div className="table-responsive maintenance-table-wrap">
          <table className="data-table maintenance-table">
            <thead><tr><th>Request</th><th>Title</th><th>Property / Unit</th><th>Tenant</th><th>Category</th><th>Priority</th><th>Status</th><th>Assigned to</th><th>Estimated</th><th>Actual</th><th>Created</th><th>Actions</th></tr></thead>
            <tbody>
              {loading ? <tr><td colSpan={12} className="maintenance-message">Loading maintenance requests...</td></tr>
                : error ? <tr><td colSpan={12} className="maintenance-message">Requests could not be loaded.</td></tr>
                  : requests.length === 0 ? <tr><td colSpan={12} className="maintenance-message">No maintenance requests match these filters.</td></tr>
                    : requests.map((item) => (
                      <tr key={item.id}>
                        <td><strong className="maintenance-number" title={item.request_number}>{item.request_number}</strong></td>
                        <td title={item.title}>{item.title}</td>
                        <td title={`${item.property_name} · ${item.unit_number}`}>{item.property_name}<small>Unit {item.unit_number}</small></td>
                        <td title={item.tenant_name || "Not linked"}>{item.tenant_name || "—"}</td>
                        <td>{label(item.category)}</td>
                        <td><span className={`maintenance-priority maintenance-priority-${item.priority}`}>{label(item.priority)}</span></td>
                        <td><span className={`maintenance-status maintenance-status-${item.status}`}>{label(item.status)}</span></td>
                        <td title={item.assigned_to_name || "Unassigned"}>{item.assigned_to_name || "Unassigned"}</td>
                        <td>{formatMoney(item.estimated_cost)}</td><td>{formatMoney(item.actual_cost)}</td>
                        <td>{formatDate(item.created_at?.slice(0, 10))}</td>
                        <td><div className="maintenance-row-actions"><button type="button" className="listing-action-button" onClick={() => openDetails(item)}><Eye size={14} /> Details</button></div></td>
                      </tr>
                    ))}
            </tbody>
          </table>
        </div>
        <div className="pagination" aria-label="Maintenance request pages">
          <button type="button" disabled={!hasPrevious || loading} onClick={() => setPage((value) => Math.max(1, value - 1))}>Previous</button>
          <span>Page {page} of {totalPages}</span>
          <button type="button" disabled={!hasNext || loading} onClick={() => setPage((value) => value + 1)}>Next</button>
        </div>
      </section>

      {modal && modal !== "details" && <div className="modal-overlay maintenance-modal-overlay" role="presentation" onMouseDown={(event) => { if (!submitting && event.target === event.currentTarget) setModal(""); }}>
        <section className="modal-card maintenance-modal" role="dialog" aria-modal="true" aria-labelledby="maintenance-form-title">
          <div className="modal-header"><div><h2 id="maintenance-form-title">{{ create: "New Maintenance Request", edit: "Edit Request", assign: "Assign Request", complete: "Complete Request", cancel: "Cancel Request" }[modal]}</h2>{selected && <p>{selected.request_number} · {selected.title}</p>}</div><button type="button" className="icon-button" aria-label="Close form" disabled={submitting} onClick={() => setModal("")}><X /></button></div>
          {formError && <div className="listing-error" role="alert">{formError}</div>}
          <form onSubmit={submitForm} noValidate>
            {modal === "create" && <>
              {canManage ? <>
                <label className="maintenance-form-field"><span>Property</span><select required value={form.property} onChange={(event) => changeForm("property", event.target.value)} disabled={submitting}><option value="">Choose a property</option>{properties.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}</select>{properties.length === 0 && <small>No properties are available in your account scope.</small>}</label>
                <label className="maintenance-form-field"><span>Unit</span><select required value={form.unit} onChange={(event) => { changeForm("unit", event.target.value); changeForm("lease", ""); }} disabled={!form.property || submitting}><option value="">Choose a unit</option>{availableUnits.map((item) => <option value={item.id} key={item.id}>Unit {item.unit_number}</option>)}</select></label>
                <label className="maintenance-form-field"><span>Lease (optional)</span><select value={form.lease} onChange={(event) => changeForm("lease", event.target.value)} disabled={!form.unit || submitting}><option value="">No lease attached</option>{availableLeases.map((item) => <option value={item.id} key={item.id}>{item.lease_number} · {item.tenant_name}</option>)}</select><small>Attach an active lease when this request relates to a tenant.</small></label>
              </> : <>
                <label className="maintenance-form-field"><span>Active lease</span><select required value={form.lease} onChange={(event) => { const value = event.target.value; changeForm("lease", value); const lease = activeLeases.find((item) => String(item.id) === value); changeForm("unit", lease ? String(lease.unit) : ""); }} disabled={submitting}><option value="">Choose your active lease</option>{activeLeases.map((item) => <option value={item.id} key={item.id}>{item.lease_number} · Unit {item.unit_number} · {item.property_name}</option>)}</select></label>
                {activeLeases.length === 0 && <p className="maintenance-form-note">There are no active leases covering today that can be used for a maintenance request.</p>}
                {selectedTenantLease && <p className="maintenance-form-note">Request for Unit {selectedTenantLease.unit_number} at {selectedTenantLease.property_name}</p>}
              </>}
              <label className="maintenance-form-field"><span>Title</span><input required maxLength={200} value={form.title} onChange={(event) => changeForm("title", event.target.value)} disabled={submitting} /></label>
              <label className="maintenance-form-field"><span>Description</span><textarea required rows={4} value={form.description} onChange={(event) => changeForm("description", event.target.value)} disabled={submitting} /></label>
              <div className="maintenance-form-grid">
                <label className="maintenance-form-field"><span>Category</span><select value={form.category} onChange={(event) => changeForm("category", event.target.value)} disabled={submitting}>{CATEGORIES.map((item) => <option value={item} key={item}>{label(item)}</option>)}</select></label>
                {canManage && <label className="maintenance-form-field"><span>Priority</span><select value={form.priority} onChange={(event) => changeForm("priority", event.target.value)} disabled={submitting}>{PRIORITIES.map((item) => <option value={item} key={item}>{label(item)}</option>)}</select></label>}
                {canManage && <label className="maintenance-form-field"><span>Estimated cost (optional)</span><input type="number" min="0" step="0.01" value={form.estimated_cost} onChange={(event) => changeForm("estimated_cost", event.target.value)} disabled={submitting} /></label>}
              </div>
            </>}
            {modal === "edit" && <>
              <label className="maintenance-form-field"><span>Title</span><input required maxLength={200} value={form.title} onChange={(event) => changeForm("title", event.target.value)} disabled={submitting} /></label>
              <label className="maintenance-form-field"><span>Description</span><textarea required rows={4} value={form.description} onChange={(event) => changeForm("description", event.target.value)} disabled={submitting} /></label>
              <div className="maintenance-form-grid">
                <label className="maintenance-form-field"><span>Category</span><select value={form.category} onChange={(event) => changeForm("category", event.target.value)} disabled={submitting}>{CATEGORIES.map((item) => <option value={item} key={item}>{label(item)}</option>)}</select></label>
                <label className="maintenance-form-field"><span>Priority</span><select value={form.priority} onChange={(event) => changeForm("priority", event.target.value)} disabled={submitting}>{PRIORITIES.map((item) => <option value={item} key={item}>{label(item)}</option>)}</select></label>
                <label className="maintenance-form-field"><span>Estimated cost</span><input type="number" min="0" step="0.01" value={form.estimated_cost} onChange={(event) => changeForm("estimated_cost", event.target.value)} disabled={submitting} /></label>
                <label className="maintenance-form-field"><span>Actual cost</span><input type="number" min="0" step="0.01" value={form.actual_cost} onChange={(event) => changeForm("actual_cost", event.target.value)} disabled={submitting} /></label>
                <label className="maintenance-form-field maintenance-form-full"><span>Resolution notes</span><textarea rows={3} value={form.resolution_notes} onChange={(event) => changeForm("resolution_notes", event.target.value)} disabled={submitting} /></label>
              </div>
            </>}
            {modal === "assign" && <>
              {assigneeLoading ? <p className="maintenance-loading">Loading eligible staff...</p> : <label className="maintenance-form-field"><span>Eligible assignee</span><select required value={form.assigned_to} onChange={(event) => changeForm("assigned_to", event.target.value)} disabled={submitting}><option value="">Choose an assignee</option>{eligibleAssignees.map((item) => <option value={item.id} key={item.id}>{item.username}</option>)}</select>{eligibleAssignees.length === 0 && <small>No eligible staff were returned for this unit.</small>}</label>}
              <label className="maintenance-form-field"><span>Comment (optional)</span><textarea rows={3} value={form.comment} onChange={(event) => changeForm("comment", event.target.value)} disabled={submitting} /></label>
            </>}
            {modal === "complete" && <>
              <label className="maintenance-form-field"><span>Resolution notes</span><textarea required rows={4} value={form.resolution_notes} onChange={(event) => changeForm("resolution_notes", event.target.value)} disabled={submitting} /></label>
              <label className="maintenance-form-field"><span>Actual cost (optional)</span><input type="number" min="0" step="0.01" value={form.actual_cost} onChange={(event) => changeForm("actual_cost", event.target.value)} disabled={submitting} /></label>
            </>}
            {modal === "cancel" && <label className="maintenance-form-field"><span>Cancellation reason</span><textarea required rows={4} value={form.reason} onChange={(event) => changeForm("reason", event.target.value)} disabled={submitting} /></label>}
            <div className="maintenance-modal-actions"><button type="button" className="secondary-button" disabled={submitting} onClick={() => setModal("")}>Close</button><button type="submit" className="primary-button" disabled={submitting || assigneeLoading}>{submitting ? "Saving..." : modal === "create" ? "Create Request" : modal === "edit" ? "Save Changes" : modal === "assign" ? "Assign Request" : modal === "complete" ? "Complete Request" : "Cancel Request"}</button></div>
          </form>
        </section>
      </div>}

      {modal === "details" && selected && <div className="modal-overlay maintenance-modal-overlay" role="presentation" onMouseDown={(event) => { if (!submitting && event.target === event.currentTarget) setModal(""); }}>
        <section className="modal-card maintenance-detail-modal" role="dialog" aria-modal="true" aria-labelledby="maintenance-detail-title">
          <div className="modal-header"><div><h2 id="maintenance-detail-title">Maintenance Request</h2><p>{selected.request_number} · {selected.title}</p></div><button type="button" className="icon-button" aria-label="Close maintenance details" onClick={() => setModal("")} disabled={submitting}><X /></button></div>
          {detailsLoading && <p className="maintenance-loading">Loading request details and activity...</p>}
          {detailsError && <div className="listing-error" role="alert">{detailsError}</div>}
          {!detailsLoading && !detailsError && <>
            <div className="maintenance-description"><strong>Description</strong><p>{selected.description}</p></div>
            <div className="maintenance-detail-grid">{detailFields.map(([name, value]) => <div className="maintenance-detail-item" key={name}><span>{name}</span><strong>{value || "—"}</strong></div>)}</div>
            <section className="maintenance-history" aria-labelledby="maintenance-history-title"><h3 id="maintenance-history-title"><History size={17} /> Activity History</h3>
              {history.length === 0 ? <p className="maintenance-empty-history">No activity history is available.</p> : <div className="maintenance-history-list">{history.map((entry) => <article className="maintenance-history-item" key={entry.id}><div className="maintenance-history-heading"><strong>{entry.updated_by_name || `User ${entry.updated_by}`}</strong><time>{formatDateTime(entry.created_at)}</time></div><p>{entry.comment}</p><small>{entry.previous_status ? label(entry.previous_status) : "Created"} → {label(entry.new_status)}</small></article>)}</div>}
            </section>
          </>}
          {canManage && selected && !["completed", "cancelled"].includes(selected.status) && <div className="maintenance-detail-actions">
            {selected.status === "open" && <button type="button" className="maintenance-action-button" disabled={submitting} onClick={openAssign}>Assign</button>}
            {selected.status === "assigned" && <><button type="button" className="maintenance-action-button" disabled={submitting} onClick={openAssign}>Reassign</button><button type="button" className="primary-button" disabled={submitting} onClick={startWork}>Start Work</button></>}
            {selected.status === "in_progress" && <button type="button" className="primary-button" disabled={submitting} onClick={() => { setForm({ ...makeEmptyForm(), resolution_notes: selected.resolution_notes || "" }); setFormError(""); setModal("complete"); }}>Complete</button>}
            {["open", "assigned", "in_progress"].includes(selected.status) && <button type="button" className="maintenance-cancel-action" disabled={submitting} onClick={askCancel}>Cancel Request</button>}
            {["open", "assigned", "in_progress"].includes(selected.status) && <button type="button" className="secondary-button" disabled={submitting} onClick={() => openEdit(selected)}>Edit</button>}
          </div>}
          {(!canManage || ["completed", "cancelled"].includes(selected.status)) && <div className="maintenance-detail-actions"><button type="button" className="secondary-button" onClick={() => setModal("")}>Close</button></div>}
        </section>
      </div>}
    </div>
  );
}

export default Maintenance;

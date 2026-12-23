import { useEffect, useState } from "react";
import {
  Ban,
  CalendarDays,
  CheckCircle2,
  Eye,
  FileText,
  Pencil,
  Plus,
  Search,
  X,
} from "lucide-react";
import api from "../api/client";
import { useAuth } from "../context/useAuth";
import "./Leases.css";

const PAGE_SIZE = 10;
const STATUSES = ["draft", "active", "expired", "terminated"];

function utcDateString(date = new Date()) {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "UTC",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(date);
  const values = Object.fromEntries(parts.map(({ type, value }) => [type, value]));
  return `${values.year}-${values.month}-${values.day}`;
}

function isScheduled(lease, today = utcDateString()) {
  return lease.status === "active" && lease.start_date > today;
}

function statusLabel(lease, today) {
  if (isScheduled(lease, today)) return "Scheduled";
  return lease.status.charAt(0).toUpperCase() + lease.status.slice(1);
}

function formatDate(value) {
  if (!value) return "—";
  return new Date(`${value}T00:00:00Z`).toLocaleDateString(undefined, {
    timeZone: "UTC",
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

function formatDateTime(value) {
  if (!value) return "—";
  return new Date(value).toLocaleString();
}

function formatMoney(value) {
  if (value === undefined || value === null || value === "") return "—";
  return Number(value).toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
  });
}

function getErrorMessage(error) {
  const data = error.response?.data;
  if (!data) return "Unable to connect to the server. Please try again.";
  if (typeof data === "string") return data;
  if (Array.isArray(data)) return data.map(String).join(" | ");
  return Object.entries(data)
    .map(([key, value]) => {
      const message = Array.isArray(value) ? value.join(", ") : String(value);
      return key === "detail" || key === "non_field_errors"
        ? message
        : `${key}: ${message}`;
    })
    .join(" | ");
}

async function fetchAllPages(resource, params = {}, signal) {
  let response = await api.get(resource, {
    params: { ...params, page: 1, page_size: 100 },
    signal,
  });
  const records = [...(response.data.results || [])];
  let next = response.data.next;
  const visited = new Set();

  while (next && !visited.has(next)) {
    visited.add(next);
    response = await api.get(next, { signal });
    records.push(...(response.data.results || []));
    next = response.data.next;
  }
  return records;
}

const emptyForm = {
  tenant: "",
  unit: "",
  unit_number: "",
  property_name: "",
  base_rent: "",
  start_date: utcDateString(),
  end_date: "",
  monthly_rent: "",
  security_deposit: "0.00",
  payment_due_day: "1",
  contract_terms: "",
};

function Leases() {
  const { user } = useAuth();
  const canManage = Boolean(
    user?.is_superuser
      || user?.roles?.includes("Owner")
      || user?.roles?.includes("Property Manager"),
  );

  const [leases, setLeases] = useState([]);
  const [listCount, setListCount] = useState(0);
  const [page, setPage] = useState(1);
  const [next, setNext] = useState(null);
  const [previous, setPrevious] = useState(null);
  const [search, setSearch] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [propertyFilter, setPropertyFilter] = useState("");
  const [tenantFilter, setTenantFilter] = useState("");
  const [unitFilter, setUnitFilter] = useState("");

  const [stats, setStats] = useState({
    total: 0,
    draft: 0,
    active: 0,
    scheduled: 0,
    expired: 0,
    terminated: 0,
  });
  const [statsLoading, setStatsLoading] = useState(true);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [savingLeaseId, setSavingLeaseId] = useState(null);
  const [reload, setReload] = useState(0);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const [properties, setProperties] = useState([]);
  const [tenants, setTenants] = useState([]);
  const [units, setUnits] = useState([]);
  const [filterOptionsError, setFilterOptionsError] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [editingLease, setEditingLease] = useState(null);
  const [form, setForm] = useState(emptyForm);
  const [activeTenants, setActiveTenants] = useState([]);
  const [activeTenantsLoading, setActiveTenantsLoading] = useState(false);
  const [partyLoading, setPartyLoading] = useState(false);
  const [formError, setFormError] = useState("");
  const [selectedLease, setSelectedLease] = useState(null);
  const [detailsLoading, setDetailsLoading] = useState(false);
  const [todayUtc, setTodayUtc] = useState(utcDateString());

  const totalPages = Math.max(1, Math.ceil(listCount / PAGE_SIZE));
  useEffect(() => {
    const timer = setTimeout(() => {
      setSearchQuery(search.trim());
      setPage(1);
    }, 300);
    return () => clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    const timer = setInterval(() => setTodayUtc(utcDateString()), 30_000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    async function loadLeases() {
      setLoading(true);
      setError("");
      try {
        const response = await api.get("leases/", {
          params: {
            search: searchQuery,
            status: statusFilter,
            property: propertyFilter,
            tenant: tenantFilter,
            unit: unitFilter,
            page,
            page_size: PAGE_SIZE,
          },
          signal: controller.signal,
        });
        if (!controller.signal.aborted) {
          setLeases(response.data.results || []);
          setListCount(response.data.count || 0);
          setNext(response.data.next);
          setPrevious(response.data.previous);
        }
      } catch (requestError) {
        if (!controller.signal.aborted) setError(getErrorMessage(requestError));
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    const timer = setTimeout(loadLeases, 120);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [searchQuery, statusFilter, propertyFilter, tenantFilter, unitFilter, page, reload]);

  useEffect(() => {
    const controller = new AbortController();
    async function loadStats() {
      setStatsLoading(true);
      try {
        const [total, ...statusResponses] = await Promise.all([
          api.get("leases/", { params: { page: 1, page_size: 1 }, signal: controller.signal }),
          ...STATUSES.map((status) => api.get("leases/", {
            params: { status, page: 1, page_size: 1 },
            signal: controller.signal,
          })),
        ]);
        const counts = Object.fromEntries(
          STATUSES.map((status, index) => [status, statusResponses[index].data.count || 0]),
        );
        const activeLeases = await fetchAllPages(
          "leases/", { status: "active" }, controller.signal,
        );
        if (!controller.signal.aborted) {
          setStats({
            total: total.data.count || 0,
            ...counts,
            scheduled: activeLeases.filter((lease) => isScheduled(lease, todayUtc)).length,
          });
        }
      } catch (requestError) {
        if (!controller.signal.aborted) setError(getErrorMessage(requestError));
      } finally {
        if (!controller.signal.aborted) setStatsLoading(false);
      }
    }
    loadStats();
    return () => controller.abort();
  }, [reload, todayUtc]);

  useEffect(() => {
    if (!canManage) return undefined;
    const controller = new AbortController();
    async function loadFilterOptions() {
      try {
        const [allProperties, allTenants, allUnits] = await Promise.all([
          fetchAllPages("properties/", {}, controller.signal),
          fetchAllPages("tenants/", {}, controller.signal),
          fetchAllPages("units/", {}, controller.signal),
        ]);
        if (!controller.signal.aborted) {
          setProperties(allProperties);
          setTenants(allTenants);
          setUnits(allUnits);
        }
      } catch (requestError) {
        if (!controller.signal.aborted) {
          setFilterOptionsError(getErrorMessage(requestError));
        }
      }
    }
    loadFilterOptions();
    return () => controller.abort();
  }, [canManage]);

  const clearMessages = () => {
    setError("");
    setSuccess("");
  };

  const resetPage = (setter, value) => {
    setter(value);
    setPage(1);
  };

  const openCreateForm = async () => {
    clearMessages();
    setFormError("");
    setForm({ ...emptyForm, start_date: utcDateString() });
    setEditingLease(null);
    setSelectedLease(null);
    setActiveTenants([]);
    setShowForm(true);
    setActiveTenantsLoading(true);
    try {
      const availableTenants = await fetchAllPages("tenants/", { status: "active" });
      setActiveTenants(availableTenants.filter((tenant) => tenant.status === "active"));
    } catch (requestError) {
      setFormError(getErrorMessage(requestError));
    } finally {
      setActiveTenantsLoading(false);
    }
  };

  const handleTenantChange = async (event) => {
    const tenantId = event.target.value;
    setForm((current) => ({
      ...current,
      tenant: tenantId,
      unit: "",
      unit_number: "",
      property_name: "",
      base_rent: "",
      monthly_rent: "",
    }));
    setFormError("");
    if (!tenantId) return;

    const tenant = activeTenants.find((item) => String(item.id) === tenantId);
    if (!tenant) return;

    setPartyLoading(true);
    try {
      if (!tenant.application) {
        throw new Error("This tenant has no linked rental application.");
      }
      const applicationResponse = await api.get(`applications/${tenant.application}/`);
      const application = applicationResponse.data;
      if (application.status !== "approved") {
        throw new Error("The tenant's originating application is not approved.");
      }
      if (!application.listing) {
        throw new Error("The application does not include a listing reference.");
      }
      const listingResponse = await api.get(`listings/${application.listing}/`);
      const listing = listingResponse.data;
      if (!listing.unit) {
        throw new Error("The rental listing does not include a unit reference.");
      }
      const unitResponse = await api.get(`units/${listing.unit}/`);
      const unit = unitResponse.data;
      if (Number(unit.id) !== Number(listing.unit)) {
        throw new Error("The listing and unit references do not match.");
      }
      setForm((current) => ({
        ...current,
        unit: String(unit.id),
        unit_number: unit.unit_number,
        property_name: unit.property_name || listing.property_name || "",
        base_rent: String(unit.monthly_rent),
        monthly_rent: String(unit.monthly_rent),
      }));
    } catch (requestError) {
      setFormError(requestError.response
        ? getErrorMessage(requestError)
        : requestError.message || "Unable to resolve the tenant's unit.");
    } finally {
      setPartyLoading(false);
    }
  };

  const openEditForm = async (lease) => {
    clearMessages();
    setFormError("");
    setShowForm(true);
    setEditingLease(lease);
    setSelectedLease(null);
    setActiveTenants([]);
    setPartyLoading(true);
    try {
      const response = await api.get(`leases/${lease.id}/`);
      const detail = response.data;
      setEditingLease(detail);
      setForm({
        tenant: String(detail.tenant),
        unit: String(detail.unit),
        unit_number: detail.unit_number,
        property_name: detail.property_name,
        base_rent: String(detail.monthly_rent),
        start_date: detail.start_date,
        end_date: detail.end_date,
        monthly_rent: String(detail.monthly_rent),
        security_deposit: String(detail.security_deposit),
        payment_due_day: String(detail.payment_due_day),
        contract_terms: detail.contract_terms || "",
      });
    } catch (requestError) {
      setFormError(getErrorMessage(requestError));
    } finally {
      setPartyLoading(false);
    }
  };

  const closeForm = () => {
    if (saving || partyLoading) return;
    setShowForm(false);
    setEditingLease(null);
    setFormError("");
  };

  const validateForm = () => {
    if (!editingLease && !form.tenant) return "Select an active tenant.";
    if (!form.unit) return "The tenant's matching unit could not be resolved.";
    if (!form.start_date || !form.end_date) return "Enter both contract dates.";
    if (form.start_date < todayUtc) return "Start date cannot be in the past (UTC).";
    if (form.end_date <= form.start_date) return "End date must be after the start date.";
    if (!form.monthly_rent || !Number.isFinite(Number(form.monthly_rent)) || Number(form.monthly_rent) <= 0) {
      return "Monthly rent must be greater than zero.";
    }
    if (!Number.isFinite(Number(form.security_deposit)) || Number(form.security_deposit) < 0) {
      return "Security deposit cannot be negative.";
    }
    const dueDay = Number(form.payment_due_day);
    if (!Number.isInteger(dueDay) || dueDay < 1 || dueDay > 31) {
      return "Payment due day must be a whole number from 1 to 31.";
    }
    return "";
  };

  const handleSave = async (event) => {
    event.preventDefault();
    setFormError("");
    const validationError = validateForm();
    if (validationError) {
      setFormError(validationError);
      return;
    }

    const payload = {
      start_date: form.start_date,
      end_date: form.end_date,
      monthly_rent: form.monthly_rent,
      security_deposit: form.security_deposit,
      payment_due_day: Number(form.payment_due_day),
      contract_terms: form.contract_terms,
    };
    if (!editingLease) {
      payload.tenant = Number(form.tenant);
      payload.unit = Number(form.unit);
    }

    setSaving(true);
    try {
      if (editingLease) {
        await api.patch(`leases/${editingLease.id}/`, payload);
        setSuccess("Draft lease updated successfully.");
      } else {
        await api.post("leases/", payload);
        setSuccess("Draft lease created successfully. Drafts do not reserve or occupy units.");
      }
      setShowForm(false);
      setEditingLease(null);
      setPage(1);
      setReload((value) => value + 1);
    } catch (requestError) {
      setFormError(getErrorMessage(requestError));
    } finally {
      setSaving(false);
    }
  };

  const viewDetails = async (lease) => {
    clearMessages();
    setDetailsLoading(true);
    setSelectedLease(null);
    try {
      const response = await api.get(`leases/${lease.id}/`);
      setSelectedLease(response.data);
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setDetailsLoading(false);
    }
  };

  const runTransition = async (lease, action) => {
    const prompt = action === "activate"
        ? `Activate ${lease.lease_number}? The unit must be available. A future lease will remain scheduled until its start date.`
      : `Terminate ${lease.lease_number}? This will end the active contract.`;
    if (!window.confirm(prompt)) return;

    clearMessages();
    setSavingLeaseId(lease.id);
    try {
      await api.post(`leases/${lease.id}/${action}/`, {});
      setSuccess(action === "activate"
        ? `Lease ${lease.lease_number} activated${lease.start_date > todayUtc ? " and scheduled" : ""}.`
        : `Lease ${lease.lease_number} terminated.`);
      setReload((value) => value + 1);
      if (selectedLease?.id === lease.id) {
        const response = await api.get(`leases/${lease.id}/`);
        setSelectedLease(response.data);
      }
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setSavingLeaseId(null);
    }
  };

  const resetDetails = () => setSelectedLease(null);
  const clearFilters = () => {
    setSearch("");
    setSearchQuery("");
    setStatusFilter("");
    setPropertyFilter("");
    setTenantFilter("");
    setUnitFilter("");
    setPage(1);
  };

  return (
    <div className="leases-page">
      <div className="page-header">
        <div className="page-heading">
          <h1>Leases</h1>
          <p>Manage rental contracts and their lifecycle.</p>
        </div>
        {canManage && (
          <button type="button" className="primary-button" onClick={openCreateForm} disabled={saving}>
            <Plus size={18} /> Create Lease
          </button>
        )}
      </div>

      {error && <div className="listing-error" role="alert">{error}</div>}
      {success && <div className="listing-success" role="status" aria-live="polite">{success}</div>}

      <div className="lease-stats stats-grid" aria-label="Lease statistics">
        {[
          ["Total Leases", stats.total, FileText],
          ["Draft", stats.draft, Pencil],
          ["Active (incl. scheduled)", stats.active, CheckCircle2],
          ["Scheduled", stats.scheduled, CalendarDays],
          ["Expired", stats.expired, CalendarDays],
          ["Terminated", stats.terminated, Ban],
        ].map(([label, value, Icon]) => (
          <article className="stat-card lease-stat-card" key={label}>
            <div className="stat-icon"><Icon size={22} /></div>
            <p>{label}</p>
            <h2 aria-live="polite">{statsLoading ? "—" : value.toLocaleString()}</h2>
          </article>
        ))}
      </div>

      {selectedLease && (
        <section className="content-card lease-details-card" aria-labelledby="lease-details-title">
          <div className="application-details-header">
            <div>
              <h2 id="lease-details-title">Lease Details</h2>
              <p>{selectedLease.lease_number}</p>
            </div>
            <button type="button" className="listing-action-button" onClick={resetDetails}>
              <X size={17} /> Close
            </button>
          </div>
          <div className="application-details-grid">
            {[
              ["Lease Record ID", selectedLease.id],
              ["Tenant", selectedLease.tenant_name],
              ["Tenant Record ID", selectedLease.tenant],
              ["Property", selectedLease.property_name],
              ["Unit", selectedLease.unit_number],
              ["Unit ID", selectedLease.unit],
                      ["Contract Status", statusLabel(selectedLease, todayUtc)],
              ["Start Date", formatDate(selectedLease.start_date)],
              ["End Date", formatDate(selectedLease.end_date)],
              ["Monthly Rent", formatMoney(selectedLease.monthly_rent)],
              ["Security Deposit", formatMoney(selectedLease.security_deposit)],
              ["Payment Due Day", `Day ${selectedLease.payment_due_day} of each month`],
              ["Contract Terms", selectedLease.contract_terms || "No additional terms"],
              ["Created By User ID", selectedLease.created_by],
              ["Created", formatDateTime(selectedLease.created_at)],
              ["Last Updated", formatDateTime(selectedLease.updated_at)],
            ].map(([label, value]) => (
              <div className="application-detail" key={label}>
                <span>{label}</span>
                <strong>{String(value ?? "—")}</strong>
              </div>
            ))}
            {isScheduled(selectedLease, todayUtc) && (
              <p className="lease-scheduled-note">
                This lease is active in the system and scheduled to begin on {formatDate(selectedLease.start_date)} (UTC).
              </p>
            )}
          </div>
        </section>
      )}

      <section className="content-card">
        <div className="lease-filters">
          <div className="search-box">
            <Search size={19} aria-hidden="true" />
            <input
              type="search"
              aria-label="Search leases"
              placeholder="Search lease, tenant, property, or unit..."
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </div>
          <label>
            <span>Status</span>
            <select aria-label="Filter by lease status" value={statusFilter} onChange={(event) => resetPage(setStatusFilter, event.target.value)}>
              <option value="">All statuses</option>
              {STATUSES.map((status) => <option value={status} key={status}>{status[0].toUpperCase() + status.slice(1)}</option>)}
            </select>
          </label>
          {canManage && (
            <>
              <label>
                <span>Property</span>
                <select aria-label="Filter by property" value={propertyFilter} onChange={(event) => resetPage(setPropertyFilter, event.target.value)}>
                  <option value="">All properties</option>
                  {properties.map((property) => <option key={property.id} value={property.id}>{property.name}</option>)}
                </select>
              </label>
              <label>
                <span>Tenant</span>
                <select aria-label="Filter by tenant" value={tenantFilter} onChange={(event) => resetPage(setTenantFilter, event.target.value)}>
                  <option value="">All tenants</option>
                  {tenants.map((tenant) => <option key={tenant.id} value={tenant.id}>{tenant.full_name}</option>)}
                </select>
              </label>
              <label>
                <span>Unit</span>
                <select aria-label="Filter by unit" value={unitFilter} onChange={(event) => resetPage(setUnitFilter, event.target.value)}>
                  <option value="">All units</option>
                  {units.map((unit) => <option key={unit.id} value={unit.id}>{unit.property_name} · {unit.unit_number}</option>)}
                </select>
              </label>
            </>
          )}
          <span className="lease-result-count">{listCount.toLocaleString()} leases</span>
        </div>
        {filterOptionsError && canManage && (
          <p className="lease-filter-warning" role="status">Some filter options could not be loaded: {filterOptionsError}</p>
        )}

        {loading ? (
          <p className="lease-loading" role="status">Loading leases...</p>
        ) : leases.length === 0 ? (
          <div className="empty-state">
            <FileText size={40} aria-hidden="true" />
            <h3>{searchQuery || statusFilter || propertyFilter || tenantFilter || unitFilter ? "No leases match these filters" : "No leases yet"}</h3>
            <p>{searchQuery || statusFilter || propertyFilter || tenantFilter || unitFilter
              ? "Try changing or clearing your filters."
              : "Create a draft lease for an active tenant to get started."}</p>
            {(searchQuery || statusFilter || propertyFilter || tenantFilter || unitFilter) && (
              <button type="button" className="secondary-button" onClick={clearFilters}>Clear filters</button>
            )}
          </div>
        ) : (
          <div className="table-responsive">
            <table className="data-table lease-table">
              <thead>
                <tr>
                  <th scope="col">Lease Reference</th>
                  <th scope="col">Tenant</th>
                  <th scope="col">Property</th>
                  <th scope="col">Unit</th>
                  <th scope="col">Monthly Rent</th>
                  <th scope="col">Contract Dates</th>
                  <th scope="col">Status</th>
                  <th scope="col">Actions</th>
                </tr>
              </thead>
              <tbody>
                {leases.map((lease) => (
                  <tr key={lease.id}>
                    <td><strong>{lease.lease_number}</strong></td>
                    <td>{lease.tenant_name}</td>
                    <td>{lease.property_name}</td>
                    <td>{lease.unit_number}</td>
                    <td>{formatMoney(lease.monthly_rent)}</td>
                    <td>{formatDate(lease.start_date)} – {formatDate(lease.end_date)}</td>
                    <td>
                      <span className={`status-badge ${isScheduled(lease, todayUtc) ? "status-scheduled" : `status-${lease.status}`}`}>
                        {statusLabel(lease, todayUtc)}
                      </span>
                    </td>
                    <td>
                      <div className="lease-actions">
                        <button type="button" className="edit-button" onClick={() => viewDetails(lease)} disabled={detailsLoading || Boolean(savingLeaseId)}>
                          <Eye size={15} /> View
                        </button>
                        {canManage && lease.status === "draft" && (
                          <button type="button" className="edit-button" onClick={() => openEditForm(lease)} disabled={saving || Boolean(savingLeaseId)}>
                            <Pencil size={15} /> Edit
                          </button>
                        )}
                        {canManage && lease.status === "draft" && (
                          <button type="button" className="lease-action-primary" onClick={() => runTransition(lease, "activate")} disabled={saving || Boolean(savingLeaseId)}>
                            <CheckCircle2 size={15} /> {savingLeaseId === lease.id ? "Activating..." : "Activate"}
                          </button>
                        )}
                        {canManage && lease.status === "active" && (
                          <button type="button" className="lease-action-danger" onClick={() => runTransition(lease, "terminate")} disabled={saving || Boolean(savingLeaseId)}>
                            <Ban size={15} /> {savingLeaseId === lease.id ? "Terminating..." : "Terminate"}
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <nav className="pagination" aria-label="Lease pages">
          <button type="button" className="secondary-button" disabled={!previous || loading} onClick={() => setPage((current) => Math.max(1, current - 1))}>Previous</button>
          <span>Page {page} of {totalPages}</span>
          <button type="button" className="secondary-button" disabled={!next || loading} onClick={() => setPage((current) => current + 1)}>Next</button>
        </nav>
      </section>

      {showForm && (
        <div className="modal-overlay" role="presentation">
          <section className="modal-card lease-form-modal" role="dialog" aria-modal="true" aria-labelledby="lease-form-title">
            <div className="modal-header">
              <div>
                <h2 id="lease-form-title">{editingLease ? "Edit Draft Lease" : "Create Draft Lease"}</h2>
                <p>Draft leases do not reserve or occupy a unit.</p>
              </div>
              <button type="button" className="icon-button" aria-label="Close lease form" onClick={closeForm} disabled={saving || partyLoading}>
                <X size={20} />
              </button>
            </div>

            {formError && <div className="listing-error" role="alert">{formError}</div>}

            <form onSubmit={handleSave}>
              <div className="lease-form-grid">
                {editingLease ? (
                  <div className="lease-field lease-full-width">
                    <span className="lease-field-label">Tenant</span>
                    <div className="lease-readonly-value">{editingLease.tenant_name}</div>
                  </div>
                ) : (
                  <div className="lease-field lease-full-width">
                    <label htmlFor="lease-tenant">Active tenant</label>
                    <select id="lease-tenant" value={form.tenant} onChange={handleTenantChange} required disabled={activeTenantsLoading || partyLoading || saving}>
                      <option value="">{activeTenantsLoading ? "Loading tenants..." : "Select an active tenant"}</option>
                      {activeTenants.map((tenant) => <option key={tenant.id} value={tenant.id}>{tenant.full_name} — application #{tenant.application}</option>)}
                    </select>
                    {!activeTenantsLoading && activeTenants.length === 0 && (
                      <small>No active tenants are available for a new lease.</small>
                    )}
                  </div>
                )}

                <div className="lease-field lease-full-width">
                  <span className="lease-field-label">Matching unit</span>
                  <div className="lease-readonly-value" aria-live="polite">
                    {partyLoading ? "Resolving application and unit..." : form.unit
                      ? `${form.property_name} · ${form.unit_number} (unit #${form.unit})`
                      : "Select a tenant to load their application unit."}
                  </div>
                  {form.base_rent && <small>Unit monthly rent: {formatMoney(form.base_rent)}</small>}
                </div>

                <div className="lease-field">
                  <label htmlFor="lease-start">Start date (UTC)</label>
                  <input id="lease-start" type="date" min={todayUtc} value={form.start_date} onChange={(event) => setForm((current) => ({ ...current, start_date: event.target.value }))} required disabled={saving || partyLoading} />
                </div>
                <div className="lease-field">
                  <label htmlFor="lease-end">End date (UTC)</label>
                  <input id="lease-end" type="date" min={form.start_date || utcDateString()} value={form.end_date} onChange={(event) => setForm((current) => ({ ...current, end_date: event.target.value }))} required disabled={saving || partyLoading} />
                </div>
                <div className="lease-field">
                  <label htmlFor="lease-rent">Monthly rent</label>
                  <input id="lease-rent" type="number" min="0.01" step="0.01" inputMode="decimal" value={form.monthly_rent} onChange={(event) => setForm((current) => ({ ...current, monthly_rent: event.target.value }))} required disabled={saving || partyLoading || (!editingLease && !form.unit)} />
                </div>
                <div className="lease-field">
                  <label htmlFor="lease-deposit">Security deposit</label>
                  <input id="lease-deposit" type="number" min="0" step="0.01" inputMode="decimal" value={form.security_deposit} onChange={(event) => setForm((current) => ({ ...current, security_deposit: event.target.value }))} required disabled={saving || partyLoading} />
                </div>
                <div className="lease-field">
                  <label htmlFor="lease-due-day">Monthly payment due day</label>
                  <input id="lease-due-day" type="number" min="1" max="31" step="1" value={form.payment_due_day} onChange={(event) => setForm((current) => ({ ...current, payment_due_day: event.target.value }))} required disabled={saving || partyLoading} />
                  <small>Choose a calendar day from 1 to 31.</small>
                </div>
                <div className="lease-field lease-full-width">
                  <label htmlFor="lease-terms">Contract terms</label>
                  <textarea id="lease-terms" rows={4} value={form.contract_terms} onChange={(event) => setForm((current) => ({ ...current, contract_terms: event.target.value }))} disabled={saving || partyLoading} />
                </div>
              </div>
              <div className="lease-draft-notice" role="note">
                <FileText size={17} /> Saving creates a draft only. It does not reserve the unit or change its availability.
              </div>
              <div className="modal-actions">
                <button type="button" className="secondary-button" onClick={closeForm} disabled={saving || partyLoading}>Cancel</button>
                <button type="submit" className="primary-button" disabled={saving || partyLoading || activeTenantsLoading || (!editingLease && !form.unit)}>
                  {saving ? "Saving..." : editingLease ? "Save Draft" : "Create Draft Lease"}
                </button>
              </div>
            </form>
          </section>
        </div>
      )}
    </div>
  );
}

export default Leases;

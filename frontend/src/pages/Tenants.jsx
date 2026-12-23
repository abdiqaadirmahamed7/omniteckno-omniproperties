import { useEffect, useMemo, useState } from "react";
import {
  CheckCircle2,
  Eye,
  Search,
  UserRoundCheck,
  UserRoundX,
  Users,
  X,
} from "lucide-react";
import api from "../api/client";
import { useAuth } from "../context/useAuth";
import "./Tenants.css";

const PAGE_SIZE = 10;

function getErrorMessage(error) {
  const data = error.response?.data;
  if (!data) return "Unable to connect to the server. Please try again.";
  if (typeof data === "string") return data;

  return Object.entries(data)
    .map(([key, value]) => {
      const message = Array.isArray(value) ? value.join(", ") : String(value);
      return key === "detail" ? message : `${key}: ${message}`;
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

function Tenants() {
  const { user } = useAuth();
  const canManage = Boolean(
    user?.is_superuser
      || user?.roles?.includes("Owner")
      || user?.roles?.includes("Property Manager"),
  );

  const [tenants, setTenants] = useState([]);
  const [listCount, setListCount] = useState(0);
  const [totalCount, setTotalCount] = useState(0);
  const [activeCount, setActiveCount] = useState(0);
  const [inactiveCount, setInactiveCount] = useState(0);
  const [statsLoading, setStatsLoading] = useState(true);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [search, setSearch] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [page, setPage] = useState(1);
  const [next, setNext] = useState(null);
  const [previous, setPrevious] = useState(null);
  const [reload, setReload] = useState(0);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const [showConvert, setShowConvert] = useState(false);
  const [eligibleApplications, setEligibleApplications] = useState([]);
  const [applicationId, setApplicationId] = useState("");
  const [applicationsLoading, setApplicationsLoading] = useState(false);

  const [selectedTenant, setSelectedTenant] = useState(null);
  const [applicationDetails, setApplicationDetails] = useState(null);
  const [detailsLoading, setDetailsLoading] = useState(false);

  const totalPages = Math.max(1, Math.ceil(listCount / PAGE_SIZE));
  const selectedApplication = useMemo(
    () => eligibleApplications.find((application) => String(application.id) === applicationId),
    [eligibleApplications, applicationId],
  );

  useEffect(() => {
    const timer = setTimeout(() => {
      setSearchQuery(search.trim());
      setPage(1);
    }, 300);
    return () => clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    const controller = new AbortController();

    async function loadTenants() {
      setLoading(true);
      setError("");
      try {
        const response = await api.get("tenants/", {
          params: {
            search: searchQuery,
            status: statusFilter,
            page,
            page_size: PAGE_SIZE,
          },
          signal: controller.signal,
        });
        if (!controller.signal.aborted) {
          setTenants(response.data.results || []);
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

    const timer = setTimeout(loadTenants, 150);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [searchQuery, statusFilter, page, reload]);

  useEffect(() => {
    const controller = new AbortController();

    async function loadStats() {
      setStatsLoading(true);
      try {
        const [all, active, inactive] = await Promise.all([
          api.get("tenants/", { params: { page: 1, page_size: 1 }, signal: controller.signal }),
          api.get("tenants/", { params: { status: "active", page: 1, page_size: 1 }, signal: controller.signal }),
          api.get("tenants/", { params: { status: "inactive", page: 1, page_size: 1 }, signal: controller.signal }),
        ]);
        if (!controller.signal.aborted) {
          setTotalCount(all.data.count || 0);
          setActiveCount(active.data.count || 0);
          setInactiveCount(inactive.data.count || 0);
        }
      } catch (requestError) {
        if (!controller.signal.aborted) setError(getErrorMessage(requestError));
      } finally {
        if (!controller.signal.aborted) setStatsLoading(false);
      }
    }

    loadStats();
    return () => controller.abort();
  }, [reload]);

  const clearMessages = () => {
    setError("");
    setSuccess("");
  };

  const openConvertForm = async () => {
    clearMessages();
    setApplicationId("");
    setEligibleApplications([]);
    setShowConvert(true);
    setApplicationsLoading(true);

    const controller = new AbortController();
    try {
      const [approvedApplications, existingTenants] = await Promise.all([
        fetchAllPages("applications/", { status: "approved" }, controller.signal),
        fetchAllPages("tenants/", {}, controller.signal),
      ]);
      const convertedIds = new Set(existingTenants.map((tenant) => tenant.application));
      setEligibleApplications(
        approvedApplications.filter((application) => !convertedIds.has(application.id)),
      );
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setApplicationsLoading(false);
    }
  };

  const closeConvertForm = () => {
    if (saving) return;
    setShowConvert(false);
    setApplicationId("");
  };

  const handleConvert = async (event) => {
    event.preventDefault();
    clearMessages();
    if (!applicationId || saving) return;

    setSaving(true);
    try {
      await api.post("tenants/from-application/", {
        application_id: Number(applicationId),
      });
      setShowConvert(false);
      setApplicationId("");
      setSuccess("Tenant created from the approved application.");
      setPage(1);
      setReload((value) => value + 1);
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setSaving(false);
    }
  };

  const viewDetails = async (tenant) => {
    clearMessages();
    setDetailsLoading(true);
    setSelectedTenant(null);
    setApplicationDetails(null);
    try {
      const response = await api.get(`tenants/${tenant.id}/`);
      setSelectedTenant(response.data);
      try {
        const applicationResponse = await api.get(`applications/${response.data.application}/`);
        setApplicationDetails(applicationResponse.data);
      } catch {
        // The tenant record can remain visible when the caller cannot view the application.
        setApplicationDetails(null);
      }
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setDetailsLoading(false);
    }
  };

  const changeStatus = async (tenant) => {
    const nextStatus = tenant.status === "active" ? "inactive" : "active";
    const actionLabel = nextStatus === "inactive" ? "Deactivate" : "Reactivate";
    if (!window.confirm(`${actionLabel} ${tenant.full_name}?`)) return;

    clearMessages();
    setSaving(true);
    try {
      await api.patch(`tenants/${tenant.id}/status/`, { status: nextStatus });
      setSuccess(`Tenant ${nextStatus === "active" ? "reactivated" : "deactivated"} successfully.`);
      setReload((value) => value + 1);
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="tenants-page">
      <div className="page-header">
        <div className="page-heading">
          <h1>Tenants</h1>
          <p>Manage tenant records created from approved rental applications.</p>
        </div>
        {canManage && (
          <button
            className="primary-button"
            onClick={openConvertForm}
            disabled={applicationsLoading || saving}
          >
            <UserRoundCheck size={18} />
            {applicationsLoading ? "Loading applicants..." : "Convert Applicant"}
          </button>
        )}
      </div>

      {error && <div className="listing-error" role="alert">{error}</div>}
      {success && <div className="listing-success" role="status" aria-live="polite">{success}</div>}

      <section className="stats-grid tenant-stats" aria-label="Tenant statistics">
        {[
          ["Total Tenants", totalCount, Users],
          ["Active Tenants", activeCount, CheckCircle2],
          ["Inactive Tenants", inactiveCount, UserRoundX],
        ].map(([label, value, Icon]) => (
          <article className="stat-card tenant-stat-card" key={label}>
            <div className="stat-icon"><Icon size={22} /></div>
            <p>{label}</p>
            <h2 aria-live="polite">{statsLoading ? "—" : value.toLocaleString()}</h2>
          </article>
        ))}
      </section>

      {selectedTenant && (
        <section className="content-card tenant-details-card" aria-labelledby="tenant-details-title">
          <div className="application-details-header">
            <div>
              <h2 id="tenant-details-title">Tenant Details</h2>
              <p>Tenant record #{selectedTenant.id}</p>
            </div>
            <button
              type="button"
              className="listing-action-button"
              onClick={() => {
                setSelectedTenant(null);
                setApplicationDetails(null);
              }}
              aria-label="Close tenant details"
            >
              <X size={17} /> Close
            </button>
          </div>
          <div className="application-details-grid">
            {[
              ["Full Name", selectedTenant.full_name],
              ["Email", selectedTenant.email],
              ["Phone", selectedTenant.phone],
              ["Status", selectedTenant.status],
              ["Application ID", selectedTenant.application],
              ["Created", new Date(selectedTenant.created_at).toLocaleString()],
              ["Last Updated", new Date(selectedTenant.updated_at).toLocaleString()],
              ...(applicationDetails ? [
                ["Property", applicationDetails.property_name],
                ["Unit", applicationDetails.unit_number],
                ["Listing", applicationDetails.listing_title],
                ["Application Status", applicationDetails.status],
                ["Move-in Date", applicationDetails.move_in_date],
                ["Application Message", applicationDetails.message || "No message"],
                ...(applicationDetails.screening_notes
                  ? [["Screening Notes", applicationDetails.screening_notes]]
                  : []),
              ] : []),
            ].filter(([, value]) => value !== undefined && value !== null).map(([label, value]) => (
              <div className="application-detail" key={label}>
                <span>{label}</span>
                <strong>{String(value)}</strong>
              </div>
            ))}
            {!applicationDetails && (
              <p className="tenant-detail-note">
                Application details are unavailable for this account. Application #{selectedTenant.application} remains linked.
              </p>
            )}
          </div>
        </section>
      )}

      <section className="content-card">
        <div className="tenant-toolbar">
          <div className="search-box">
            <Search size={19} aria-hidden="true" />
            <input
              type="search"
              aria-label="Search tenants"
              placeholder="Search by name, email, phone, or listing..."
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </div>
          <label className="tenant-filter">
            <span>Status</span>
            <select
              aria-label="Filter tenants by status"
              value={statusFilter}
              onChange={(event) => {
                setStatusFilter(event.target.value);
                setPage(1);
              }}
            >
              <option value="">All statuses</option>
              <option value="active">Active</option>
              <option value="inactive">Inactive</option>
            </select>
          </label>
          <span className="tenant-result-count">{listCount.toLocaleString()} tenants</span>
        </div>

        {loading ? (
          <p className="tenant-loading" role="status">Loading tenants...</p>
        ) : tenants.length === 0 ? (
          <div className="empty-state">
            <Users size={40} aria-hidden="true" />
            <h3>{searchQuery || statusFilter ? "No tenants match these filters" : "No tenants yet"}</h3>
            <p>{searchQuery || statusFilter
              ? "Try changing your search or status filter."
              : "Convert an approved applicant to create the first tenant record."}</p>
          </div>
        ) : (
          <div className="table-responsive">
            <table className="data-table tenant-table">
              <thead>
                <tr>
                  <th scope="col">Name</th>
                  <th scope="col">Email</th>
                  <th scope="col">Phone</th>
                  <th scope="col">Application ID</th>
                  <th scope="col">Status</th>
                  <th scope="col">Actions</th>
                </tr>
              </thead>
              <tbody>
                {tenants.map((tenant) => (
                  <tr key={tenant.id}>
                    <td><strong>{tenant.full_name}</strong></td>
                    <td>{tenant.email}</td>
                    <td>{tenant.phone}</td>
                    <td>#{tenant.application}</td>
                    <td>
                      <span className={`status-badge status-${tenant.status}`}>
                        {tenant.status}
                      </span>
                    </td>
                    <td>
                      <div className="tenant-actions">
                        <button
                          type="button"
                          className="edit-button"
                          onClick={() => viewDetails(tenant)}
                          disabled={detailsLoading || saving}
                        >
                          <Eye size={15} /> View Details
                        </button>
                        {canManage && (
                          <button
                            type="button"
                            className={`tenant-status-button ${tenant.status === "active" ? "deactivate" : "reactivate"}`}
                            onClick={() => changeStatus(tenant)}
                            disabled={saving || detailsLoading}
                          >
                            {tenant.status === "active"
                              ? <><UserRoundX size={15} /> Deactivate</>
                              : <><UserRoundCheck size={15} /> Reactivate</>}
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

        <nav className="pagination" aria-label="Tenant pages">
          <button
            type="button"
            className="secondary-button"
            disabled={!previous || loading}
            onClick={() => setPage((current) => Math.max(1, current - 1))}
          >
            Previous
          </button>
          <span>Page {page} of {totalPages}</span>
          <button
            type="button"
            className="secondary-button"
            disabled={!next || loading}
            onClick={() => setPage((current) => current + 1)}
          >
            Next
          </button>
        </nav>
      </section>

      {showConvert && (
        <div className="modal-overlay" role="presentation">
          <section
            className="modal-card tenant-convert-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="convert-tenant-title"
          >
            <div className="modal-header">
              <div>
                <h2 id="convert-tenant-title">Convert Approved Applicant</h2>
                <p>Select an approved application that does not already have a tenant.</p>
              </div>
              <button
                type="button"
                className="icon-button"
                onClick={closeConvertForm}
                disabled={saving}
                aria-label="Close conversion form"
              >
                <X size={20} />
              </button>
            </div>

            {applicationsLoading ? (
              <p role="status">Loading approved applications...</p>
            ) : eligibleApplications.length === 0 ? (
              <div className="empty-state tenant-app-empty">
                <CheckCircle2 size={36} aria-hidden="true" />
                <h3>No eligible applications</h3>
                <p>There are no approved applications available to convert. Approved applications already linked to a tenant are excluded.</p>
              </div>
            ) : (
              <form onSubmit={handleConvert}>
                <div className="tenant-form-field">
                  <label htmlFor="approved-application">Approved application</label>
                  <select
                    id="approved-application"
                    value={applicationId}
                    onChange={(event) => setApplicationId(event.target.value)}
                    required
                    disabled={saving}
                  >
                    <option value="">Select an applicant</option>
                    {eligibleApplications.map((application) => (
                      <option key={application.id} value={application.id}>
                        {application.full_name} — {application.listing_title} (application #{application.id})
                      </option>
                    ))}
                  </select>
                </div>
                {selectedApplication && (
                  <div className="tenant-applicant-preview" aria-live="polite">
                    <strong>{selectedApplication.full_name}</strong>
                    <span>{selectedApplication.email}</span>
                    <span>{selectedApplication.phone}</span>
                    <span>
                      {selectedApplication.property_name || "Property"}
                      {selectedApplication.unit_number ? ` · Unit ${selectedApplication.unit_number}` : ""}
                    </span>
                    <small>Name, email, and phone will be copied from the application record.</small>
                  </div>
                )}
                <div className="modal-actions">
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={closeConvertForm}
                    disabled={saving}
                  >Cancel</button>
                  <button
                    type="submit"
                    className="primary-button"
                    disabled={saving || !applicationId}
                  >{saving ? "Converting..." : "Create Tenant"}</button>
                </div>
              </form>
            )}
          </section>
        </div>
      )}
    </div>
  );
}

export default Tenants;

import { useEffect, useState } from "react";
import {
  Plus,
  Search,
  Eye,
  Pencil,
  ClipboardCheck,
  CheckCircle,
  XCircle,
} from "lucide-react";
import api from "../api/client";
import "./Listings.css";
import "./Applications.css";

const initialForm = {
  listing: "",
  full_name: "",
  email: "",
  phone: "",
  move_in_date: "",
  message: "",
};

const statusLabels = {
  pending: "Pending",
  under_review: "Under Review",
  approved: "Approved",
  rejected: "Rejected",
};

function Applications() {
  const [applications, setApplications] = useState([]);
  const [listings, setListings] = useState([]);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [count, setCount] = useState(0);
  const [next, setNext] = useState(null);
  const [previous, setPrevious] = useState(null);

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [showForm, setShowForm] = useState(false);
  const [editing, setEditing] = useState(null);
  const [form, setForm] = useState(initialForm);

  const [selected, setSelected] = useState(null);
  const [decision, setDecision] = useState(null);
  const [notes, setNotes] = useState("");

  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const errorMessage = (err) => {
    const data = err.response?.data;

    if (!data) return "Unable to connect to the server.";
    if (typeof data === "string") return data;

    return Object.entries(data)
      .map(([key, value]) => `${key}: ${value}`)
      .join(" | ");
  };

  const fetchApplications = async () => {
    setLoading(true);

    try {
      const response = await api.get("applications/", {
        params: { search, status, page },
      });

      setApplications(response.data.results);
      setCount(response.data.count);
      setNext(response.data.next);
      setPrevious(response.data.previous);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  const fetchListings = async () => {
    try {
      let allListings = [];
      let currentPage = 1;
      let hasNext = true;

      while (hasNext) {
        const response = await api.get("listings/", {
          params: {
            status: "published",
            page: currentPage,
          },
        });

        allListings.push(...response.data.results);
        hasNext = Boolean(response.data.next);
        currentPage++;
      }

      setListings(
        allListings.filter(
          (listing) => listing.unit_status === "available"
        )
      );
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  useEffect(() => {
    fetchApplications();
  }, [search, status, page]);

  useEffect(() => {
    fetchListings();
  }, []);

  const clearMessages = () => {
    setError("");
    setSuccess("");
  };

  const openCreateForm = () => {
    clearMessages();
    setEditing(null);
    setForm(initialForm);
    setSelected(null);
    setDecision(null);
    setShowForm(true);
    fetchListings();
  };

  const openEditForm = (application) => {
    clearMessages();
    setEditing(application.id);

    setForm({
      listing: application.listing,
      full_name: application.full_name,
      email: application.email,
      phone: application.phone,
      move_in_date: application.move_in_date,
      message: application.message,
    });

    setSelected(null);
    setDecision(null);
    setShowForm(true);
  };

  const handleChange = (event) => {
    const { name, value } = event.target;

    setForm((current) => ({
      ...current,
      [name]: value,
    }));
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    clearMessages();
    setSaving(true);

    try {
      const payload = {
        ...form,
        listing: Number(form.listing),
      };

      if (editing) {
        await api.patch(
          `applications/${editing}/`,
          payload
        );

        setSuccess("Application updated successfully.");
      } else {
        await api.post("applications/", payload);
        setSuccess("Application submitted successfully.");
      }

      setShowForm(false);
      setEditing(null);
      setForm(initialForm);

      await fetchApplications();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const viewDetails = async (application) => {
    clearMessages();

    try {
      const response = await api.get(
        `applications/${application.id}/`
      );

      setSelected(response.data);
      setShowForm(false);
      setDecision(null);
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const startReview = async (application) => {
    if (!window.confirm("Start reviewing this application?")) {
      return;
    }

    clearMessages();
    setSaving(true);

    try {
      await api.post(
        `applications/${application.id}/review/`
      );

      setSuccess("Application is now under review.");
      setSelected(null);

      await fetchApplications();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const openDecision = (application, action) => {
    clearMessages();
    setSelected(null);
    setShowForm(false);
    setNotes("");

    setDecision({
      application,
      action,
    });
  };

  const submitDecision = async (event) => {
    event.preventDefault();
    clearMessages();

    if (!notes.trim()) {
      setError("Screening notes are required.");
      return;
    }

    setSaving(true);

    try {
      await api.post(
        `applications/${decision.application.id}/${decision.action}/`,
        {
          screening_notes: notes.trim(),
        }
      );

      setSuccess(
        decision.action === "approve"
          ? "Application approved successfully."
          : "Application rejected successfully."
      );

      setDecision(null);
      setNotes("");

      await fetchApplications();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="applications-page">
      <div className="page-header">
        <div>
          <h1>Applications</h1>
          <p>Manage tenant applications and screening.</p>
        </div>

        <button
          className="primary-button"
          onClick={openCreateForm}
        >
          <Plus size={18} />
          Add Application
        </button>
      </div>

      {error && (
        <div className="listing-error" role="alert">
          {error}
        </div>
      )}

      {success && (
        <div className="listing-success" role="status">
          {success}
        </div>
      )}

      {/* Application form */}

      {showForm && (
        <div className="content-card listing-form-card">
          <h2>
            {editing ? "Edit Application" : "Add Application"}
          </h2>

          <form onSubmit={handleSubmit}>
            <div className="listing-form-grid">

              <div className="listing-field listing-full-width">
                <label htmlFor="app-listing">Rental Listing</label>

                <select
                  id="app-listing"
                  name="listing"
                  value={form.listing}
                  onChange={handleChange}
                  disabled={Boolean(editing)}
                  required
                >
                  <option value="">Select a listing</option>

                  {editing &&
                    !listings.some(
                      (item) => item.id === Number(form.listing)
                    ) && (
                      <option value={form.listing}>
                        Existing listing #{form.listing}
                      </option>
                    )}

                  {listings.map((listing) => (
                    <option key={listing.id} value={listing.id}>
                      {listing.title} - {listing.unit_number}
                    </option>
                  ))}
                </select>
              </div>

              <div className="listing-field">
                <label htmlFor="app-name">Full Name</label>
                <input
                  id="app-name"
                  name="full_name"
                  value={form.full_name}
                  onChange={handleChange}
                  maxLength={150}
                  required
                />
              </div>

              <div className="listing-field">
                <label htmlFor="app-email">Email</label>
                <input
                  id="app-email"
                  type="email"
                  name="email"
                  value={form.email}
                  onChange={handleChange}
                  required
                />
              </div>

              <div className="listing-field">
                <label htmlFor="app-phone">Phone Number</label>
                <input
                  id="app-phone"
                  type="tel"
                  name="phone"
                  value={form.phone}
                  onChange={handleChange}
                  maxLength={30}
                  required
                />
              </div>

              <div className="listing-field">
                <label htmlFor="app-date">Move-in Date</label>
                <input
                  id="app-date"
                  type="date"
                  name="move_in_date"
                  value={form.move_in_date}
                  onChange={handleChange}
                  required
                />
              </div>

              <div className="listing-field listing-full-width">
                <label htmlFor="app-message">Message</label>
                <textarea
                  id="app-message"
                  name="message"
                  rows={4}
                  value={form.message}
                  onChange={handleChange}
                />
              </div>
            </div>

            <div className="listing-form-actions">
              <button
                type="button"
                className="listing-action-button"
                onClick={() => setShowForm(false)}
              >
                Cancel
              </button>

              <button
                type="submit"
                className="primary-button"
                disabled={saving}
              >
                {saving ? "Saving..." : "Save Application"}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Applicant details */}

      {selected && (
        <div className="content-card listing-form-card">
          <div className="application-details-header">
            <h2>Application Details</h2>

            <button
              className="listing-action-button"
              onClick={() => setSelected(null)}
            >
              Close
            </button>
          </div>

          <div className="application-details-grid">
            {[
              ["Full Name", selected.full_name],
              ["Email", selected.email],
              ["Phone", selected.phone],
              ["Property", selected.property_name],
              ["Unit", selected.unit_number],
              ["Listing", selected.listing_title],
              ["Move-in Date", selected.move_in_date],
              ["Status", statusLabels[selected.status]],
              ["Message", selected.message || "No message"],
              [
                "Screening Notes",
                selected.screening_notes || "No notes",
              ],
              [
                "Reviewed At",
                selected.reviewed_at
                  ? new Date(selected.reviewed_at).toLocaleString()
                  : "Not reviewed",
              ],
            ].map(([label, value]) => (
              <div className="application-detail" key={label}>
                <span>{label}</span>
                <strong>{value}</strong>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Screening decision form */}

      {decision && (
        <div className="content-card listing-form-card">
          <h2>
            {decision.action === "approve"
              ? "Approve Application"
              : "Reject Application"}
          </h2>

          <p className="decision-applicant">
            Applicant: {decision.application.full_name}
          </p>

          <form onSubmit={submitDecision}>
            <div className="listing-field">
              <label htmlFor="screening-notes">
                Screening Notes
              </label>

              <textarea
                id="screening-notes"
                rows={4}
                value={notes}
                onChange={(event) => setNotes(event.target.value)}
                placeholder="Explain the screening decision..."
                maxLength={2000}
                required
              />
            </div>

            <div className="listing-form-actions">
              <button
                type="button"
                className="listing-action-button"
                onClick={() => setDecision(null)}
              >
                Cancel
              </button>

              <button
                type="submit"
                className={
                  decision.action === "approve"
                    ? "application-approve-button"
                    : "application-reject-button"
                }
                disabled={saving}
              >
                {saving
                  ? "Processing..."
                  : decision.action === "approve"
                    ? "Confirm Approval"
                    : "Confirm Rejection"}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Applications table */}

      <div className="content-card">
        <div className="listing-filters">
          <div className="search-box">
            <Search size={18} />

            <input
              placeholder="Search applications..."
              aria-label="Search applications"
              value={search}
              onChange={(event) => {
                setSearch(event.target.value);
                setPage(1);
              }}
            />
          </div>

          <select
            aria-label="Filter applications by status"
            value={status}
            onChange={(event) => {
              setStatus(event.target.value);
              setPage(1);
            }}
          >
            <option value="">All Statuses</option>
            <option value="pending">Pending</option>
            <option value="under_review">Under Review</option>
            <option value="approved">Approved</option>
            <option value="rejected">Rejected</option>
          </select>
        </div>

        <p className="listing-count">
          {count} applications found
        </p>

        <div className="listing-table-wrapper">
          <table className="data-table">
            <thead>
              <tr>
                <th>Applicant</th>
                <th>Property / Unit</th>
                <th>Move-in Date</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>

            <tbody>
              {loading ? (
                <tr>
                  <td colSpan={5}>Loading applications...</td>
                </tr>
              ) : applications.length === 0 ? (
                <tr>
                  <td colSpan={5}>No applications found.</td>
                </tr>
              ) : (
                applications.map((application) => (
                  <tr key={application.id}>
                    <td>
                      <strong>{application.full_name}</strong>

                      <small className="listing-property">
                        {application.email}
                      </small>
                    </td>

                    <td>
                      {application.property_name}

                      <small className="listing-property">
                        Unit {application.unit_number}
                      </small>
                    </td>

                    <td>{application.move_in_date}</td>

                    <td>
                      <span
                        className={`application-badge application-${application.status}`}
                      >
                        {statusLabels[application.status]}
                      </span>
                    </td>

                    <td>
                      <div className="listing-actions">
                        <button
                          className="listing-action-button"
                          onClick={() => viewDetails(application)}
                        >
                          <Eye size={15} />
                          View
                        </button>

                        {application.status === "pending" && (
                          <>
                            <button
                              className="listing-action-button"
                              onClick={() => openEditForm(application)}
                              disabled={saving}
                            >
                              <Pencil size={15} />
                              Edit
                            </button>

                            <button
                              className="application-review-button"
                              onClick={() => startReview(application)}
                              disabled={saving}
                            >
                              <ClipboardCheck size={15} />
                              Review
                            </button>
                          </>
                        )}

                        {application.status === "under_review" && (
                          <>
                            <button
                              className="application-approve-button"
                              onClick={() =>
                                openDecision(application, "approve")
                              }
                              disabled={saving}
                            >
                              <CheckCircle size={15} />
                              Approve
                            </button>

                            <button
                              className="application-reject-button"
                              onClick={() =>
                                openDecision(application, "reject")
                              }
                              disabled={saving}
                            >
                              <XCircle size={15} />
                              Reject
                            </button>
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <div className="pagination">
          <button
            disabled={!previous || loading}
            onClick={() => setPage((p) => p - 1)}
          >
            Previous
          </button>

          <span>Page {page}</span>

          <button
            disabled={!next || loading}
            onClick={() => setPage((p) => p + 1)}
          >
            Next
          </button>
        </div>
      </div>
    </div>
  );
}

export default Applications;
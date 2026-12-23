import { useEffect, useState } from "react";
import {
  Plus,
  Search,
  Pencil,
  Send,
  XCircle,
} from "lucide-react";
import api from "../api/client";
import "./Listings.css";

const initialForm = {
  unit: "",
  title: "",
  description: "",
  available_from: "",
};

function Listings() {
  const [listings, setListings] = useState([]);
  const [units, setUnits] = useState([]);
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

  const fetchListings = async () => {
    setLoading(true);

    try {
      const response = await api.get("listings/", {
        params: { search, status, page },
      });

      setListings(response.data.results);
      setCount(response.data.count);
      setNext(response.data.next);
      setPrevious(response.data.previous);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  const fetchUnits = async () => {
    try {
      let allUnits = [];
      let currentPage = 1;
      let hasNext = true;

      while (hasNext) {
        const response = await api.get("units/", {
          params: { page: currentPage },
        });

        allUnits.push(...response.data.results);
        hasNext = Boolean(response.data.next);
        currentPage++;
      }

      setUnits(allUnits);
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  useEffect(() => {
    fetchListings();
  }, [search, status, page]);

  useEffect(() => {
    fetchUnits();
  }, []);

  const openCreateForm = () => {
    setEditing(null);
    setForm(initialForm);
    setError("");
    setSuccess("");
    setShowForm(true);
  };

  const openEditForm = (listing) => {
    setEditing(listing.id);

    setForm({
      unit: listing.unit,
      title: listing.title,
      description: listing.description,
      available_from: listing.available_from,
    });

    setError("");
    setSuccess("");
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

    setSaving(true);
    setError("");
    setSuccess("");

    try {
      const payload = {
        ...form,
        unit: Number(form.unit),
      };

      if (editing) {
        await api.patch(`listings/${editing}/`, payload);
        setSuccess("Listing updated successfully.");
      } else {
        await api.post("listings/", payload);
        setSuccess("Draft listing created successfully.");
      }

      setShowForm(false);
      setForm(initialForm);
      setEditing(null);

      await fetchListings();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const changeStatus = async (listing, action) => {
    const confirmed = window.confirm(
      `Are you sure you want to ${action} this listing?`
    );

    if (!confirmed) return;

    setError("");
    setSuccess("");
    setSaving(true);

    try {
      await api.post(`listings/${listing.id}/${action}/`);

      setSuccess(
        action === "publish"
          ? "Listing published successfully."
          : "Listing closed successfully."
      );

      await fetchListings();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="listings-page">
      <div className="page-header">
        <div>
          <h1>Listings</h1>
          <p>Manage rental listings and publication.</p>
        </div>

        <button
          className="primary-button"
          onClick={openCreateForm}
        >
          <Plus size={18} />
          Add Listing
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

      {showForm && (
        <div className="content-card listing-form-card">
          <h2>{editing ? "Edit Listing" : "Add Listing"}</h2>

          <form onSubmit={handleSubmit}>
            <div className="listing-form-grid">
              <div className="listing-field">
                <label htmlFor="listing-unit">Unit</label>

                <select
                  id="listing-unit"
                  name="unit"
                  value={form.unit}
                  onChange={handleChange}
                  disabled={Boolean(editing)}
                  required
                >
                  <option value="">Select a unit</option>

                  {units
                    .filter(
                      (unit) =>
                        unit.status === "available" ||
                        unit.id === Number(form.unit)
                    )
                    .map((unit) => (
                      <option key={unit.id} value={unit.id}>
                        {unit.property_name} - {unit.unit_number}
                      </option>
                    ))}
                </select>
              </div>

              <div className="listing-field">
                <label htmlFor="listing-date">
                  Available From
                </label>

                <input
                  id="listing-date"
                  type="date"
                  name="available_from"
                  value={form.available_from}
                  onChange={handleChange}
                  required
                />
              </div>

              <div className="listing-field listing-full-width">
                <label htmlFor="listing-title">Title</label>

                <input
                  id="listing-title"
                  name="title"
                  value={form.title}
                  onChange={handleChange}
                  placeholder="Enter listing title"
                  maxLength={200}
                  required
                />
              </div>

              <div className="listing-field listing-full-width">
                <label htmlFor="listing-description">
                  Description
                </label>

                <textarea
                  id="listing-description"
                  name="description"
                  value={form.description}
                  onChange={handleChange}
                  rows={4}
                  required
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
                {saving ? "Saving..." : "Save Listing"}
              </button>
            </div>
          </form>
        </div>
      )}

      <div className="content-card">
        <div className="listing-filters">
          <div className="search-box">
            <Search size={18} />

            <input
              placeholder="Search listings..."
              aria-label="Search listings"
              value={search}
              onChange={(event) => {
                setSearch(event.target.value);
                setPage(1);
              }}
            />
          </div>

          <select
            aria-label="Filter by status"
            value={status}
            onChange={(event) => {
              setStatus(event.target.value);
              setPage(1);
            }}
          >
            <option value="">All Statuses</option>
            <option value="draft">Draft</option>
            <option value="published">Published</option>
            <option value="closed">Closed</option>
          </select>
        </div>

        <p className="listing-count">
          {count} listings found
        </p>

        <div className="listing-table-wrapper">
          <table className="data-table">
            <thead>
              <tr>
                <th>Listing</th>
                <th>Unit</th>
                <th>Monthly Rent</th>
                <th>Available From</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>

            <tbody>
              {loading ? (
                <tr>
                  <td colSpan={6}>Loading listings...</td>
                </tr>
              ) : listings.length === 0 ? (
                <tr>
                  <td colSpan={6}>No listings found.</td>
                </tr>
              ) : (
                listings.map((listing) => (
                  <tr key={listing.id}>
                    <td>
                      <strong>{listing.title}</strong>
                      <small className="listing-property">
                        {listing.property_name}
                      </small>
                    </td>

                    <td>{listing.unit_number}</td>

                    <td>
                      ${Number(listing.monthly_rent).toFixed(2)}
                    </td>

                    <td>{listing.available_from}</td>

                    <td>
                      <span
                        className={`listing-badge listing-${listing.status}`}
                      >
                        {listing.status}
                      </span>
                    </td>

                    <td>
                      <div className="listing-actions">
                        {listing.status === "draft" && (
                          <>
                            <button
                              className="listing-action-button"
                              onClick={() => openEditForm(listing)}
                              disabled={saving}
                            >
                              <Pencil size={15} />
                              Edit
                            </button>

                            <button
                              className="listing-publish-button"
                              onClick={() =>
                                changeStatus(listing, "publish")
                              }
                              disabled={saving}
                            >
                              <Send size={15} />
                              Publish
                            </button>
                          </>
                        )}

                        {listing.status === "published" && (
                          <button
                            className="listing-close-button"
                            onClick={() =>
                              changeStatus(listing, "close")
                            }
                            disabled={saving}
                          >
                            <XCircle size={15} />
                            Close
                          </button>
                        )}

                        {listing.status === "closed" && (
                          <span>Closed</span>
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

export default Listings;
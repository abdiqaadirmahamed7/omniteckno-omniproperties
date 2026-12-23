import { useCallback, useEffect, useMemo, useState } from "react";
import { BedDouble, Building2, MapPin, Search, X } from "lucide-react";
import api from "../api/client";
import { useAuth } from "../context/useAuth";
import "./BrowseListings.css";

const PAGE_SIZE = 8;

function getErrorMessage(error) {
  const data = error.response?.data;
  if (!data) return "Unable to connect to the server. Please try again.";
  if (typeof data === "string") return data;
  if (Array.isArray(data)) return data.map(String).join(" | ");
  return Object.entries(data).map(([key, value]) => {
    const message = Array.isArray(value) ? value.join(", ") : String(value);
    return key === "detail" || key === "non_field_errors" ? message : `${key}: ${message}`;
  }).join(" | ");
}

function BrowseListings() {
  const { user } = useAuth();
  const [listings, setListings] = useState([]);
  const [count, setCount] = useState(0);
  const [page, setPage] = useState(1);
  const [next, setNext] = useState(null);
  const [previous, setPrevious] = useState(null);
  const [search, setSearch] = useState("");
  const [unitType, setUnitType] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [appliedListingIds, setAppliedListingIds] = useState(new Set());
  const [selectedListing, setSelectedListing] = useState(null);
  const [form, setForm] = useState({
    full_name: [user?.first_name, user?.last_name].filter(Boolean).join(" ") || user?.username || "",
    email: user?.email || "",
    phone: "",
    move_in_date: "",
    message: "",
  });
  const [saving, setSaving] = useState(false);
  const [success, setSuccess] = useState("");

  const fetchListings = useCallback(async (signal, { clearError = true, startLoading = true } = {}) => {
    if (startLoading) setLoading(true);
    try {
      const response = await api.get("available-listings/", {
        params: { search: search.trim(), unit_type: unitType, page, page_size: PAGE_SIZE },
        signal,
      });
      setListings(response.data.results || []);
      setCount(response.data.count || 0);
      setNext(response.data.next);
      setPrevious(response.data.previous);
      if (clearError) setError("");
    } catch (requestError) {
      if (requestError.code !== "ERR_CANCELED") setError(getErrorMessage(requestError));
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [page, search, unitType]);

  const fetchApplications = useCallback(async () => {
    try {
      const ids = new Set();
      let pageNumber = 1;
      let hasNext = true;
      while (hasNext) {
        const response = await api.get("applications/", {
          params: { page: pageNumber, page_size: 100 },
        });
        (response.data.results || []).forEach((application) => ids.add(Number(application.listing)));
        hasNext = Boolean(response.data.next);
        pageNumber += 1;
      }
      setAppliedListingIds(ids);
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    // oxlint-disable-next-line react/set-state-in-effect -- Network completion updates the page state.
    fetchListings(controller.signal, { startLoading: false });
    return () => controller.abort();
  }, [fetchListings]);

  useEffect(() => {
    // oxlint-disable-next-line react/set-state-in-effect -- Application pagination is loaded from the API.
    fetchApplications();
  }, [fetchApplications]);

  const visibleListings = useMemo(() => listings, [listings]);

  const refreshData = async () => {
    setLoading(true);
    setError("");
    await Promise.all([fetchListings(), fetchApplications()]);
  };

  const updateForm = (event) => {
    const { name, value } = event.target;
    setForm((current) => ({ ...current, [name]: value }));
  };

  const submitApplication = async (event) => {
    event.preventDefault();
    if (!selectedListing || saving || appliedListingIds.has(selectedListing.id)) return;
    setSaving(true);
    setError("");
    setSuccess("");
    try {
      await api.post("applications/", {
        ...form,
        listing: selectedListing.id,
      });
      setAppliedListingIds((current) => new Set(current).add(selectedListing.id));
      setSuccess("Your application was submitted successfully.");
      setSelectedListing(null);
      await refreshData();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
      // A listing may have become ineligible since it was displayed.
      await fetchListings(undefined, { clearError: false });
      await fetchApplications();
    } finally {
      setSaving(false);
    }
  };

  const money = (amount) => Number(amount || 0).toLocaleString(undefined, {
    style: "currency", currency: "USD", maximumFractionDigits: 2,
  });

  return (
    <section className="browse-page">
      <header className="page-header browse-header">
        <div>
          <h1>Browse Listings</h1>
          <p>Explore currently available homes and submit an application.</p>
        </div>
        <button type="button" className="browse-refresh-button" onClick={refreshData} disabled={loading || saving}>
          Refresh listings
        </button>
      </header>

      {error && <div className="listing-error" role="alert">{error}</div>}
      {success && <div className="listing-success" role="status">{success}</div>}

      <div className="content-card browse-filter-card">
        <div className="browse-search">
          <Search size={18} aria-hidden="true" />
          <input
            type="search"
            aria-label="Search available listings"
            placeholder="Search by listing, property, city or unit..."
            value={search}
            onChange={(event) => { setLoading(true); setError(""); setSearch(event.target.value); setPage(1); }}
          />
        </div>
        <label className="browse-filter">
          <span>Unit type</span>
          <select aria-label="Filter listings by unit type" value={unitType} onChange={(event) => { setLoading(true); setError(""); setUnitType(event.target.value); setPage(1); }}>
            <option value="">All types</option>
            <option value="apartment">Apartment</option>
            <option value="office">Office</option>
            <option value="shop">Shop</option>
            <option value="room">Room</option>
            <option value="house">House</option>
          </select>
        </label>
      </div>

      <p className="browse-result-count" aria-live="polite">{count} available {count === 1 ? "listing" : "listings"}</p>

      {loading ? (
        <div className="content-card browse-state" role="status">Loading available listings…</div>
      ) : visibleListings.length === 0 ? (
        <div className="content-card browse-state">
          <Building2 size={30} aria-hidden="true" />
          <h2>No available listings found</h2>
          <p>Try another search or unit type, or check again later.</p>
        </div>
      ) : (
        <div className="browse-grid">
          {visibleListings.map((listing) => {
            const alreadyApplied = appliedListingIds.has(listing.id);
            return (
              <article className="content-card browse-listing-card" key={listing.id}>
                <div className="browse-card-heading">
                  <span className="browse-type">{listing.unit_type.replaceAll("_", " ")}</span>
                  <strong className="browse-rent">{money(listing.monthly_rent)}<small> / month</small></strong>
                </div>
                <h2>{listing.title}</h2>
                <p className="browse-property"><Building2 size={16} />{listing.property_name}</p>
                <p className="browse-location"><MapPin size={16} />{listing.city} <span>·</span> Unit {listing.unit_number}</p>
                <p className="browse-description">{listing.description}</p>
                <div className="browse-card-meta">
                  <span><BedDouble size={16} />{listing.bedrooms} bed · {listing.bathrooms} bath</span>
                  <span>Available {listing.available_from}</span>
                </div>
                <button
                  type="button"
                  className="primary-button browse-apply-button"
                  disabled={alreadyApplied}
                  onClick={() => { setError(""); setSelectedListing(listing); }}
                >
                  {alreadyApplied ? "Application submitted" : "Apply Now"}
                </button>
              </article>
            );
          })}
        </div>
      )}

      <nav className="browse-pagination" aria-label="Listing pages">
        <button type="button" disabled={!previous || loading} onClick={() => { setLoading(true); setPage((current) => Math.max(1, current - 1)); }}>Previous</button>
        <span>Page {page}</span>
        <button type="button" disabled={!next || loading} onClick={() => { setLoading(true); setPage((current) => current + 1); }}>Next</button>
      </nav>

      {selectedListing && (
        <div className="browse-modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget && !saving) setSelectedListing(null); }}>
          <section className="browse-application-modal" role="dialog" aria-modal="true" aria-labelledby="browse-apply-title">
            <header className="browse-modal-header">
              <div><span>Review listing</span><h2 id="browse-apply-title">Apply for {selectedListing.title}</h2></div>
              <button type="button" className="browse-close-button" aria-label="Close application form" onClick={() => setSelectedListing(null)} disabled={saving}><X size={20} /></button>
            </header>
            <div className="browse-review-summary">
              <strong>{selectedListing.property_name} · Unit {selectedListing.unit_number}</strong>
              <span>{selectedListing.city} · {selectedListing.unit_type} · {money(selectedListing.monthly_rent)} per month</span>
              <p>{selectedListing.description}</p>
            </div>
            <form onSubmit={submitApplication}>
              <div className="browse-form-grid">
                <label>Full name<input name="full_name" value={form.full_name} onChange={updateForm} maxLength={150} required /></label>
                <label>Email<input name="email" type="email" value={form.email} onChange={updateForm} required /></label>
                <label>Phone number<input name="phone" type="tel" value={form.phone} onChange={updateForm} maxLength={30} required /></label>
                <label>Preferred move-in date<input name="move_in_date" type="date" value={form.move_in_date} onChange={updateForm} required /></label>
                <label className="browse-form-wide">Message (optional)<textarea name="message" rows={3} value={form.message} onChange={updateForm} /></label>
              </div>
              <p className="browse-application-note">Your application will be reviewed by the property team. Listing availability is checked again when you submit.</p>
              <div className="browse-form-actions">
                <button type="button" className="browse-refresh-button" onClick={() => setSelectedListing(null)} disabled={saving}>Cancel</button>
                <button type="submit" className="primary-button" disabled={saving}>{saving ? "Submitting…" : "Submit Application"}</button>
              </div>
            </form>
          </section>
        </div>
      )}
    </section>
  );
}

export default BrowseListings;

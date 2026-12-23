import { useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  CalendarDays,
  CheckCircle2,
  CircleDollarSign,
  Eye,
  History,
  Search,
  X,
} from "lucide-react";
import api from "../api/client";
import { useAuth } from "../context/useAuth";
import "./RentPayments.css";

const PAGE_SIZE = 10;
const SCHEDULE_STATUSES = ["pending", "partially_paid", "paid", "overdue", "cancelled"];

function utcDateString(date = new Date()) {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "UTC", year: "numeric", month: "2-digit", day: "2-digit",
  }).formatToParts(date);
  const values = Object.fromEntries(parts.map(({ type, value }) => [type, value]));
  return `${values.year}-${values.month}-${values.day}`;
}

function formatMoney(value) {
  if (value === undefined || value === null || value === "") return "—";
  return Number(value).toLocaleString("en-US", { style: "currency", currency: "USD" });
}

function toCents(value) {
  return Math.round(Number(value || 0) * 100);
}

function formatStatus(value) {
  return (value || "unknown").split("_")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1)).join(" ");
}

function formatDate(value) {
  if (!value) return "—";
  return new Date(`${value}T00:00:00Z`).toLocaleDateString(undefined, {
    timeZone: "UTC", year: "numeric", month: "short", day: "numeric",
  });
}

function formatDateTime(value) {
  if (!value) return "—";
  return new Date(value).toLocaleString();
}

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

async function fetchAllPages(resource, params = {}, signal) {
  let response = await api.get(resource, { params: { ...params, page: 1, page_size: 100 }, signal });
  const rows = [...(response.data.results || [])];
  let next = response.data.next;
  const seen = new Set();
  while (next && !seen.has(next)) {
    seen.add(next);
    response = await api.get(next, { signal });
    rows.push(...(response.data.results || []));
    next = response.data.next;
  }
  return rows;
}

function RentPayments() {
  const { user } = useAuth();
  const canManage = Boolean(user?.is_superuser
    || user?.roles?.includes("Owner")
    || user?.roles?.includes("Property Manager"));

  const [schedules, setSchedules] = useState([]);
  const [count, setCount] = useState(0);
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [hasPrevious, setHasPrevious] = useState(false);
  const [search, setSearch] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [propertyFilter, setPropertyFilter] = useState("");
  const [periodFrom, setPeriodFrom] = useState("");
  const [periodTo, setPeriodTo] = useState("");
  const [propertyOptions, setPropertyOptions] = useState([]);

  const [summary, setSummary] = useState({ scheduled: 0, collected: 0, outstanding: 0, futureOutstanding: 0, overdue: 0 });
  const [loading, setLoading] = useState(true);
  const [summaryLoading, setSummaryLoading] = useState(true);
  const [error, setError] = useState("");
  const [summaryError, setSummaryError] = useState("");
  const [success, setSuccess] = useState("");
  const [reload, setReload] = useState(0);

  const [selectedSchedule, setSelectedSchedule] = useState(null);
  const [leaseDetails, setLeaseDetails] = useState(null);
  const [payments, setPayments] = useState([]);
  const [detailsLoading, setDetailsLoading] = useState(false);
  const [detailsError, setDetailsError] = useState("");
  const [leaseError, setLeaseError] = useState("");
  const [paymentForm, setPaymentForm] = useState({ amount: "", payment_date: utcDateString(), reference: "", notes: "" });
  const [paymentError, setPaymentError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const totalPages = Math.max(1, Math.ceil(count / PAGE_SIZE));
  const statusOptions = useMemo(() => SCHEDULE_STATUSES, []);
  const canRecordPayment = canManage
    && selectedSchedule?.status !== "paid"
    && selectedSchedule?.status !== "cancelled"
    && Number(selectedSchedule?.outstanding_amount || 0) > 0;

  useEffect(() => {
    const timer = setTimeout(() => {
      setSearchQuery(search.trim());
      setPage(1);
    }, 300);
    return () => clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    const controller = new AbortController();
    async function loadSchedules() {
      setLoading(true);
      setError("");
      try {
        const response = await api.get("rent-schedules/", {
          params: {
            search: searchQuery,
            status: statusFilter,
            property: propertyFilter,
            period_from: periodFrom,
            period_to: periodTo,
            page,
            page_size: PAGE_SIZE,
          },
          signal: controller.signal,
        });
        if (!controller.signal.aborted) {
          setSchedules(response.data.results || []);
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
    loadSchedules();
    return () => controller.abort();
  }, [page, periodFrom, periodTo, propertyFilter, reload, searchQuery, statusFilter]);

  useEffect(() => {
    const controller = new AbortController();
    async function loadSummary() {
      setSummaryLoading(true);
      setSummaryError("");
      try {
        // The API has no aggregate endpoint, so totals use every authorized page.
        const allSchedules = await fetchAllPages("rent-schedules/", {}, controller.signal);
        if (controller.signal.aborted) return;
        const today = utcDateString();
        const totals = allSchedules.reduce((sum, schedule) => {
          if (schedule.status === "cancelled" || schedule.is_cancelled) return sum;
          const outstanding = toCents(schedule.outstanding_amount);
          sum.scheduled += toCents(schedule.amount_due);
          sum.collected += toCents(schedule.total_paid);
          sum.outstanding += outstanding;
          if (schedule.status === "overdue" || schedule.due_date < today) sum.overdue += outstanding;
          else sum.futureOutstanding += outstanding;
          return sum;
        }, { scheduled: 0, collected: 0, outstanding: 0, futureOutstanding: 0, overdue: 0 });
        setSummary(totals);
        const properties = new Map();
        allSchedules.forEach((schedule) => {
          if (schedule.property !== null && schedule.property !== undefined) {
            properties.set(String(schedule.property), schedule.property_name || `Property ${schedule.property}`);
          }
        });
        setPropertyOptions([...properties].map(([id, name]) => ({ id, name }))
          .sort((left, right) => left.name.localeCompare(right.name)));
      } catch (requestError) {
        if (!controller.signal.aborted) setSummaryError(getErrorMessage(requestError));
      } finally {
        if (!controller.signal.aborted) setSummaryLoading(false);
      }
    }
    loadSummary();
    return () => controller.abort();
  }, [reload]);

  const loadDetails = async (scheduleId) => {
    setDetailsLoading(true);
    setDetailsError("");
    setLeaseError("");
    setPayments([]);
    setLeaseDetails(null);
    try {
      const [scheduleResponse, paymentsResponse] = await Promise.all([
        api.get(`rent-schedules/${scheduleId}/`),
        api.get(`rent-schedules/${scheduleId}/payments/`),
      ]);
      const paymentRows = Array.isArray(paymentsResponse.data)
        ? paymentsResponse.data
        : paymentsResponse.data.results || [];
      setSelectedSchedule(scheduleResponse.data);
      setPayments(paymentRows);
      try {
        const leaseResponse = await api.get(`leases/${scheduleResponse.data.lease}/`);
        setLeaseDetails(leaseResponse.data);
      } catch (requestError) {
        setLeaseError(getErrorMessage(requestError));
      }
    } catch (requestError) {
      setDetailsError(getErrorMessage(requestError));
    } finally {
      setDetailsLoading(false);
    }
  };

  const openDetails = async (schedule) => {
    setSelectedSchedule(schedule);
    setPayments([]);
    setPaymentError("");
    setPaymentForm({ amount: "", payment_date: utcDateString(), reference: "", notes: "" });
    await loadDetails(schedule.id);
  };

  const closeDetails = () => {
    if (submitting) return;
    setSelectedSchedule(null);
    setLeaseDetails(null);
    setPayments([]);
    setDetailsError("");
    setPaymentError("");
  };

  const submitPayment = async (event) => {
    event.preventDefault();
    if (!canRecordPayment || submitting) return;
    setPaymentError("");
    const amount = Number(paymentForm.amount);
    const outstanding = Number(selectedSchedule.outstanding_amount || 0);
    if (!Number.isFinite(amount) || amount <= 0) {
      setPaymentError("Enter a payment amount greater than zero.");
      return;
    }
    if (Number(amount.toFixed(2)) !== amount) {
      setPaymentError("Payment amounts can have no more than two decimal places.");
      return;
    }
    if (amount > outstanding) {
      setPaymentError(`Payment cannot exceed the outstanding balance of ${formatMoney(outstanding)}.`);
      return;
    }
    if (!paymentForm.payment_date) {
      setPaymentError("Select a payment date.");
      return;
    }

    setSubmitting(true);
    try {
      await api.post(`rent-schedules/${selectedSchedule.id}/payments/`, {
        amount: paymentForm.amount,
        payment_date: paymentForm.payment_date,
        reference: paymentForm.reference.trim(),
        notes: paymentForm.notes.trim(),
      });
      setSuccess(`Rent payment recorded for ${selectedSchedule.lease_number}.`);
      setPaymentForm({ amount: "", payment_date: utcDateString(), reference: "", notes: "" });
      setReload((current) => current + 1);
      await loadDetails(selectedSchedule.id);
    } catch (requestError) {
      setPaymentError(getErrorMessage(requestError));
    } finally {
      setSubmitting(false);
    }
  };

  const resetFilters = () => {
    setSearch("");
    setSearchQuery("");
    setStatusFilter("");
    setPropertyFilter("");
    setPeriodFrom("");
    setPeriodTo("");
    setPage(1);
  };

  return (
    <div className="rent-payments-page">
      <div className="page-header">
        <div className="page-heading">
          <h1>Rent &amp; Payments</h1>
          <p>Review scheduled rent, outstanding balances and payment history.</p>
        </div>
      </div>

      {error && <div className="listing-error" role="alert">{error}</div>}
      {success && <div className="listing-success" role="status" aria-live="polite">{success}</div>}
      {summaryError && <div className="listing-error" role="alert">Summary unavailable: {summaryError}</div>}

      <section className="stats-grid rent-payment-stats" aria-label="Rent summary">
        {[
          ["Total Scheduled Rent", summary.scheduled, CalendarDays],
          ["Total Rent Collected", summary.collected, CheckCircle2],
          ["Total Outstanding", summary.outstanding, CircleDollarSign],
          ["Overdue Rent", summary.overdue, AlertCircle],
        ].map(([label, cents, Icon]) => (
          <article className="stat-card rent-payment-stat" key={label}>
            <div className="stat-icon"><Icon size={22} /></div>
            <p>{label}</p>
            <h2 aria-live="polite">{summaryLoading ? "—" : formatMoney(cents / 100)}</h2>
            {label === "Total Outstanding" && !summaryLoading && (
              <small className="rent-stat-breakdown">
                Future / not overdue: {formatMoney(summary.futureOutstanding / 100)}
              </small>
            )}
            {label === "Overdue Rent" && <small className="rent-stat-breakdown">Unpaid balance past due date</small>}
          </article>
        ))}
      </section>

      <section className="content-card">
        <div className="rent-filters">
          <label className="search-box">
            <Search size={18} aria-hidden="true" />
            <input
              type="search"
              aria-label="Search rent schedules"
              placeholder="Search lease, tenant, property or unit..."
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </label>
          <label className="rent-filter-field">
            <span>Status</span>
            <select aria-label="Filter by rent status" value={statusFilter} onChange={(event) => {
              setStatusFilter(event.target.value);
              setPage(1);
            }}>
              <option value="">All statuses</option>
              {statusOptions.map((status) => <option value={status} key={status}>{formatStatus(status)}</option>)}
            </select>
          </label>
          <label className="rent-filter-field">
            <span>Property</span>
            <select aria-label="Filter by property" value={propertyFilter} onChange={(event) => {
              setPropertyFilter(event.target.value);
              setPage(1);
            }}>
              <option value="">All properties</option>
              {propertyOptions.map((property) => <option value={property.id} key={property.id}>{property.name}</option>)}
            </select>
          </label>
          <label className="rent-filter-field">
            <span>Period from</span>
            <input type="date" aria-label="Rental period begins on or after" value={periodFrom} onChange={(event) => {
              setPeriodFrom(event.target.value);
              setPage(1);
            }} />
          </label>
          <label className="rent-filter-field">
            <span>Period to</span>
            <input type="date" aria-label="Rental period ends on or before" value={periodTo} onChange={(event) => {
              setPeriodTo(event.target.value);
              setPage(1);
            }} />
          </label>
          <button type="button" className="edit-button rent-clear-button" onClick={resetFilters}>Clear filters</button>
          <span className="rent-result-count">{count.toLocaleString()} schedules</span>
        </div>

        <div className="listing-table-wrapper rent-table-wrapper">
          <table className="data-table rent-schedule-table">
            <thead>
              <tr>
                <th>Lease</th><th>Tenant</th><th>Property / Unit</th><th>Rental Period</th>
                <th>Due Date</th><th>Amount Due</th><th>Total Paid</th><th>Outstanding</th><th>Status</th><th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr><td colSpan={10} className="rent-table-message">Loading rent schedules...</td></tr>
              ) : error ? (
                <tr><td colSpan={10} className="rent-table-message">Rent schedules could not be loaded.</td></tr>
              ) : schedules.length === 0 ? (
                <tr><td colSpan={10} className="rent-table-message">No rent schedules match these filters.</td></tr>
              ) : schedules.map((schedule) => (
                <tr key={schedule.id}>
                  <td><strong>{schedule.lease_number}</strong></td>
                  <td>{schedule.tenant_name}</td>
                  <td>{schedule.property_name}<small>Unit {schedule.unit_number}</small></td>
                  <td>{formatDate(schedule.period_start)} – {formatDate(schedule.period_end)}</td>
                  <td>{formatDate(schedule.due_date)}</td>
                  <td>{formatMoney(schedule.amount_due)}</td>
                  <td>{formatMoney(schedule.total_paid)}</td>
                  <td>{formatMoney(schedule.outstanding_amount)}</td>
                  <td><span className={`status-badge rent-status rent-status-${schedule.status}`}>{formatStatus(schedule.status)}</span></td>
                  <td>
                    <div className="rent-row-actions">
                      <button type="button" className="listing-action-button" onClick={() => openDetails(schedule)} disabled={submitting}>
                        <Eye size={15} /> Details
                      </button>
                      {canManage && schedule.status !== "paid" && schedule.status !== "cancelled"
                        && Number(schedule.outstanding_amount) > 0 && (
                          <button type="button" className="rent-pay-action" onClick={() => openDetails(schedule)} disabled={submitting}>
                            <CircleDollarSign size={15} /> Record Payment
                          </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="pagination" aria-label="Rent schedule pages">
          <button type="button" disabled={!hasPrevious || loading} onClick={() => setPage((value) => Math.max(1, value - 1))}>Previous</button>
          <span>Page {page} of {totalPages}</span>
          <button type="button" disabled={!hasNext || loading} onClick={() => setPage((value) => value + 1)}>Next</button>
        </div>
      </section>

      {selectedSchedule && (
        <div className="modal-overlay rent-modal-overlay" role="presentation" onMouseDown={(event) => {
          if (event.target === event.currentTarget) closeDetails();
        }}>
          <section className="modal-card rent-detail-modal" role="dialog" aria-modal="true" aria-labelledby="rent-detail-title">
            <div className="modal-header">
              <div>
                <h2 id="rent-detail-title">Rent Schedule Details</h2>
                <p>{selectedSchedule.lease_number} · {selectedSchedule.tenant_name}</p>
              </div>
              <button type="button" className="icon-button" aria-label="Close rent schedule details" onClick={closeDetails} disabled={submitting}><X /></button>
            </div>

            {detailsLoading && <p className="rent-loading">Loading schedule, lease and payment history...</p>}
            {detailsError && <div className="listing-error" role="alert">{detailsError}</div>}
            {!detailsLoading && !detailsError && (
              <>
                <div className="rent-detail-grid">
                  {[
                    ["Lease", selectedSchedule.lease_number],
                    ["Lease status", leaseDetails?.status ? formatStatus(leaseDetails.status) : "Unavailable"],
                    ["Lease dates", leaseDetails ? `${formatDate(leaseDetails.start_date)} – ${formatDate(leaseDetails.end_date)}` : "Unavailable"],
                    ["Tenant", selectedSchedule.tenant_name],
                    ["Tenant record", selectedSchedule.tenant],
                    ["Property", selectedSchedule.property_name],
                    ["Unit", selectedSchedule.unit_number],
                    ["Rental period", `${formatDate(selectedSchedule.period_start)} – ${formatDate(selectedSchedule.period_end)}`],
                    ["Due date", formatDate(selectedSchedule.due_date)],
                    ["Amount due", formatMoney(selectedSchedule.amount_due)],
                    ["Total paid", formatMoney(selectedSchedule.total_paid)],
                    ["Outstanding balance", formatMoney(selectedSchedule.outstanding_amount)],
                    ["Status", formatStatus(selectedSchedule.status)],
                  ].map(([label, value]) => <div className="rent-detail-item" key={label}><span>{label}</span><strong>{value}</strong></div>)}
                  {selectedSchedule.is_cancelled && (
                    <>
                      <div className="rent-detail-item"><span>Cancelled at</span><strong>{formatDateTime(selectedSchedule.cancelled_at)}</strong></div>
                      <div className="rent-detail-item rent-cancellation-reason"><span>Cancellation reason</span><strong>{selectedSchedule.cancellation_reason || "No reason provided"}</strong></div>
                      <div className="rent-detail-item"><span>Cancelled by user</span><strong>{selectedSchedule.cancelled_by || "—"}</strong></div>
                    </>
                  )}
                </div>
                {leaseError && <p className="rent-info-note" role="status">Lease detail could not be loaded: {leaseError}</p>}

                <section className="rent-progress-section" aria-label="Payment progress">
                  <div className="rent-progress-label">
                    <strong>Payment progress</strong>
                    <span>{formatMoney(selectedSchedule.total_paid)} of {formatMoney(selectedSchedule.amount_due)}</span>
                  </div>
                  <div className="rent-progress-track" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.min(100, Math.round((Number(selectedSchedule.total_paid || 0) / Math.max(Number(selectedSchedule.amount_due || 0), 0.01)) * 100))}>
                    <span style={{ width: `${Math.min(100, (Number(selectedSchedule.total_paid || 0) / Math.max(Number(selectedSchedule.amount_due || 0), 0.01)) * 100)}%` }} />
                  </div>
                </section>

                <section className="rent-history" aria-labelledby="rent-history-title">
                  <h3 id="rent-history-title"><History size={17} /> Payment History</h3>
                  {payments.length === 0 ? <p className="rent-empty-history">No payments have been recorded for this period.</p> : (
                    <div className="rent-history-list">
                      {payments.map((payment) => (
                        <article className="rent-history-item" key={payment.id}>
                          <div>
                            <strong>{formatMoney(payment.amount)}</strong>
                            <small>Payment date: {formatDate(payment.payment_date)} · Recorded {formatDateTime(payment.created_at)}</small>
                            <small>Recorded by {payment.recorded_by_name || `User ${payment.recorded_by}`}</small>
                          </div>
                          <div className="rent-history-meta">
                            {payment.reference && <span>Reference: {payment.reference}</span>}
                            {payment.notes && <span>Notes: {payment.notes}</span>}
                          </div>
                        </article>
                      ))}
                    </div>
                  )}
                </section>

                {canManage && (
                  <section className="rent-payment-form-section" aria-labelledby="record-rent-payment-title">
                    <h3 id="record-rent-payment-title">Record Payment</h3>
                    {!canRecordPayment ? (
                      <p className="rent-info-note">
                        {selectedSchedule.status === "cancelled"
                          ? "Payments cannot be recorded against a cancelled schedule."
                          : "This rent schedule has no outstanding balance."}
                      </p>
                    ) : (
                      <form onSubmit={submitPayment} noValidate>
                        {paymentError && <div className="listing-error" role="alert">{paymentError}</div>}
                        <div className="rent-payment-form-grid">
                          <label className="rent-form-field">
                            <span>Amount</span>
                            <input type="number" min="0.01" step="0.01" max={selectedSchedule.outstanding_amount} value={paymentForm.amount} onChange={(event) => setPaymentForm((current) => ({ ...current, amount: event.target.value }))} disabled={submitting} required />
                            <small>Outstanding: {formatMoney(selectedSchedule.outstanding_amount)}</small>
                          </label>
                          <label className="rent-form-field">
                            <span>Payment date</span>
                            <input type="date" value={paymentForm.payment_date} onChange={(event) => setPaymentForm((current) => ({ ...current, payment_date: event.target.value }))} disabled={submitting} required />
                          </label>
                          <label className="rent-form-field">
                            <span>Reference</span>
                            <input type="text" maxLength={100} value={paymentForm.reference} onChange={(event) => setPaymentForm((current) => ({ ...current, reference: event.target.value }))} disabled={submitting} />
                          </label>
                          <label className="rent-form-field rent-form-full">
                            <span>Notes</span>
                            <textarea rows={3} value={paymentForm.notes} onChange={(event) => setPaymentForm((current) => ({ ...current, notes: event.target.value }))} disabled={submitting} />
                          </label>
                        </div>
                        <button type="submit" className="primary-button rent-submit-button" disabled={submitting || detailsLoading}>
                          {submitting ? "Recording..." : "Record Payment"}
                        </button>
                      </form>
                    )}
                  </section>
                )}
              </>
            )}
          </section>
        </div>
      )}
    </div>
  );
}

export default RentPayments;

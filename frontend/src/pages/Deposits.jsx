import { useEffect, useMemo, useState } from "react";
import { AlertCircle, Eye, Filter, History, Search, Wallet, X } from "lucide-react";
import api from "../api/client";
import { useAuth } from "../context/useAuth";
import "./Deposits.css";

const PAGE_SIZE = 10;
const DEPOSIT_STATUSES = [
  "not_required", "unpaid", "partially_paid", "paid", "partially_settled", "settled",
];

function formatMoney(value) {
  if (value === undefined || value === null || value === "") return "—";
  return Number(value).toLocaleString("en-US", { style: "currency", currency: "USD" });
}

function toCents(value) {
  return Math.round(Number(value || 0) * 100);
}

function formatStatus(status) {
  return (status || "unknown").split("_").map((word) => word[0].toUpperCase() + word.slice(1)).join(" ");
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

function Deposits() {
  const { user } = useAuth();
  const canManage = Boolean(user?.is_superuser
    || user?.roles?.includes("Owner")
    || user?.roles?.includes("Property Manager"));

  const [deposits, setDeposits] = useState([]);
  const [count, setCount] = useState(0);
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [hasPrevious, setHasPrevious] = useState(false);
  const [search, setSearch] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [summary, setSummary] = useState({ required: 0, received: 0, outstanding: 0, held: 0 });
  const [loading, setLoading] = useState(true);
  const [summaryLoading, setSummaryLoading] = useState(true);
  const [error, setError] = useState("");
  const [summaryError, setSummaryError] = useState("");
  const [success, setSuccess] = useState("");
  const [reload, setReload] = useState(0);

  const [selectedDeposit, setSelectedDeposit] = useState(null);
  const [leaseInfo, setLeaseInfo] = useState(null);
  const [leaseInfoError, setLeaseInfoError] = useState("");
  const [transactions, setTransactions] = useState([]);
  const [detailsLoading, setDetailsLoading] = useState(false);
  const [detailError, setDetailError] = useState("");
  const [transactionType, setTransactionType] = useState("payment");
  const [transactionForm, setTransactionForm] = useState({ amount: "", reference: "", notes: "" });
  const [transactionError, setTransactionError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [savingDepositId, setSavingDepositId] = useState(null);

  const totalPages = Math.max(1, Math.ceil(count / PAGE_SIZE));
  const settlementStarted = transactions.some((item) => ["refund", "deduction"].includes(item.transaction_type));
  const heldAmount = Number(selectedDeposit?.balance_held || 0);
  const outstandingAmount = Number(selectedDeposit?.outstanding_amount || 0);
  const settledLease = ["expired", "terminated"].includes(leaseInfo?.status);
  const allowedTypes = useMemo(() => {
    if (!canManage || !selectedDeposit) return [];
    const types = [];
    if (!settlementStarted && outstandingAmount > 0) types.push("payment");
    if (settledLease && heldAmount > 0) types.push("refund", "deduction");
    return types;
  }, [canManage, heldAmount, outstandingAmount, selectedDeposit, settledLease, settlementStarted]);

  useEffect(() => {
    const timer = setTimeout(() => {
      setSearchQuery(search.trim());
      setPage(1);
    }, 300);
    return () => clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    const controller = new AbortController();
    async function loadDeposits() {
      setLoading(true);
      setError("");
      try {
        const response = await api.get("deposits/", {
          params: { search: searchQuery, status: statusFilter, page, page_size: PAGE_SIZE },
          signal: controller.signal,
        });
        if (!controller.signal.aborted) {
          setDeposits(response.data.results || []);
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
    loadDeposits();
    return () => controller.abort();
  }, [page, reload, searchQuery, statusFilter]);

  useEffect(() => {
    const controller = new AbortController();
    async function loadSummary() {
      setSummaryLoading(true);
      setSummaryError("");
      try {
        // The list API has no aggregate endpoint, so fetch every authorized page.
        const records = await fetchAllPages("deposits/", {}, controller.signal);
        if (!controller.signal.aborted) {
          setSummary(records.reduce((totals, deposit) => ({
            required: totals.required + toCents(deposit.required_amount),
            received: totals.received + toCents(deposit.total_received),
            outstanding: totals.outstanding + toCents(deposit.outstanding_amount),
            held: totals.held + toCents(deposit.balance_held),
          }), { required: 0, received: 0, outstanding: 0, held: 0 }));
        }
      } catch (requestError) {
        if (!controller.signal.aborted) setSummaryError(getErrorMessage(requestError));
      } finally {
        if (!controller.signal.aborted) setSummaryLoading(false);
      }
    }
    loadSummary();
    return () => controller.abort();
  }, [reload]);

  const loadDetails = async (depositId) => {
    setDetailsLoading(true);
    setDetailError("");
    setLeaseInfoError("");
    setTransactions([]);
    setLeaseInfo(null);
    try {
      const [depositResponse, transactionResponse] = await Promise.all([
        api.get(`deposits/${depositId}/`),
        api.get(`deposits/${depositId}/transactions/`),
      ]);
      const transactionRows = Array.isArray(transactionResponse.data)
        ? transactionResponse.data
        : transactionResponse.data.results || [];
      setSelectedDeposit(depositResponse.data);
      setTransactions(transactionRows);
      try {
        // Lease status is intentionally fetched from the lease endpoint, not inferred from the deposit.
        const leaseResponse = await api.get(`leases/${depositResponse.data.lease_id}/`);
        setLeaseInfo(leaseResponse.data);
        const leaseIsSettled = ["expired", "terminated"].includes(leaseResponse.data.status);
        if (!transactionRows.some((item) => ["refund", "deduction"].includes(item.transaction_type))
            && Number(depositResponse.data.outstanding_amount) > 0) {
          setTransactionType("payment");
        } else if (leaseIsSettled && Number(depositResponse.data.balance_held) > 0) {
          setTransactionType("refund");
        }
      } catch (requestError) {
        setLeaseInfoError(getErrorMessage(requestError));
      }
    } catch (requestError) {
      setDetailError(getErrorMessage(requestError));
    } finally {
      setDetailsLoading(false);
    }
  };

  const openDetails = async (deposit) => {
    setSelectedDeposit(deposit);
    setLeaseInfo(null);
    setTransactions([]);
    setTransactionForm({ amount: "", reference: "", notes: "" });
    setTransactionError("");
    await loadDetails(deposit.id);
  };

  const closeDetails = () => {
    if (submitting) return;
    setSelectedDeposit(null);
    setLeaseInfo(null);
    setTransactions([]);
    setDetailError("");
    setTransactionError("");
  };

  const submitTransaction = async (event) => {
    event.preventDefault();
    if (!selectedDeposit || submitting || !canManage) return;
    setTransactionError("");
    const amount = Number(transactionForm.amount);
    if (!Number.isFinite(amount) || amount <= 0) {
      setTransactionError("Enter an amount greater than zero.");
      return;
    }
    const maxAmount = transactionType === "payment" ? outstandingAmount : heldAmount;
    if (amount > maxAmount) {
      setTransactionError(`Amount cannot exceed ${formatMoney(maxAmount)} for this transaction.`);
      return;
    }
    if (transactionType === "deduction" && !transactionForm.notes.trim()) {
      setTransactionError("A reason is required for deductions.");
      return;
    }
    if (["refund", "deduction"].includes(transactionType) && !settledLease) {
      setTransactionError("Refunds and deductions are available only after the lease expires or is terminated.");
      return;
    }
    if (transactionType === "payment" && settlementStarted) {
      setTransactionError("Payments cannot be recorded after settlement begins.");
      return;
    }

    setSubmitting(true);
    setSavingDepositId(selectedDeposit.id);
    try {
      await api.post(`deposits/${selectedDeposit.id}/transactions/`, {
        transaction_type: transactionType,
        amount: transactionForm.amount,
        reference: transactionForm.reference.trim(),
        notes: transactionForm.notes.trim(),
      });
      setSuccess(`${formatStatus(transactionType)} recorded successfully for ${selectedDeposit.lease_number}.`);
      setTransactionForm({ amount: "", reference: "", notes: "" });
      setReload((current) => current + 1);
      await loadDetails(selectedDeposit.id);
    } catch (requestError) {
      setTransactionError(getErrorMessage(requestError));
    } finally {
      setSubmitting(false);
      setSavingDepositId(null);
    }
  };

  return (
    <div className="deposits-page">
      <div className="page-header">
        <div className="page-heading">
          <h1>Security Deposits</h1>
          <p>Review deposit balances and track payments and settlements.</p>
        </div>
      </div>

      {error && <div className="listing-error" role="alert">{error}</div>}
      {success && <div className="listing-success" role="status" aria-live="polite">{success}</div>}
      {summaryError && <div className="listing-error" role="alert">Summary unavailable: {summaryError}</div>}

      <section className="stats-grid deposit-stats" aria-label="Security deposit totals">
        {[
          ["Total Required", summary.required, Wallet],
          ["Total Received", summary.received, History],
          ["Outstanding", summary.outstanding, AlertCircle],
          ["Balance Held", summary.held, Wallet],
        ].map(([label, value, Icon]) => (
          <article className="stat-card deposit-stat-card" key={label}>
            <div className="stat-icon"><Icon size={22} /></div>
            <p>{label}</p>
            <h2 aria-live="polite">{summaryLoading ? "—" : formatMoney(value / 100)}</h2>
          </article>
        ))}
      </section>

      <section className="content-card">
        <div className="deposit-toolbar">
          <label className="search-box">
            <Search size={18} aria-hidden="true" />
            <input
              type="search"
              aria-label="Search deposits"
              placeholder="Search lease, tenant, property or unit..."
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </label>
          <label className="deposit-filter">
            <Filter size={17} aria-hidden="true" />
            <span>Status</span>
            <select aria-label="Filter deposits by status" value={statusFilter} onChange={(event) => {
              setStatusFilter(event.target.value);
              setPage(1);
            }}>
              <option value="">All statuses</option>
              {DEPOSIT_STATUSES.map((status) => <option key={status} value={status}>{formatStatus(status)}</option>)}
            </select>
          </label>
          <span className="deposit-result-count">{count.toLocaleString()} deposits</span>
        </div>

        <div className="listing-table-wrapper deposit-table-wrapper">
          <table className="data-table deposit-table">
            <thead>
              <tr>
                <th>Lease</th><th>Tenant</th><th>Property / Unit</th><th>Required</th>
                <th>Received</th><th>Outstanding</th><th>Balance Held</th><th>Status</th><th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr><td colSpan={9} className="deposit-table-message">Loading deposits...</td></tr>
              ) : error ? (
                <tr><td colSpan={9} className="deposit-table-message">Deposits could not be loaded.</td></tr>
              ) : deposits.length === 0 ? (
                <tr><td colSpan={9} className="deposit-table-message">No security deposits match these filters.</td></tr>
              ) : deposits.map((deposit) => (
                <tr key={deposit.id}>
                  <td><strong>{deposit.lease_number}</strong></td>
                  <td>{deposit.tenant_name}</td>
                  <td>{deposit.property_name}<small>Unit {deposit.unit_number}</small></td>
                  <td>{formatMoney(deposit.required_amount)}</td>
                  <td>{formatMoney(deposit.total_received)}</td>
                  <td>{formatMoney(deposit.outstanding_amount)}</td>
                  <td>{formatMoney(deposit.balance_held)}</td>
                  <td><span className={`status-badge deposit-status deposit-status-${deposit.status}`}>{formatStatus(deposit.status)}</span></td>
                  <td>
                    <div className="deposit-actions">
                      <button type="button" className="listing-action-button" onClick={() => openDetails(deposit)} disabled={submitting}>
                        <Eye size={15} /> View
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="pagination" aria-label="Deposit pages">
          <button type="button" disabled={!hasPrevious || loading} onClick={() => setPage((value) => Math.max(1, value - 1))}>Previous</button>
          <span>Page {page} of {totalPages}</span>
          <button type="button" disabled={!hasNext || loading} onClick={() => setPage((value) => value + 1)}>Next</button>
        </div>
      </section>

      {selectedDeposit && (
        <div className="modal-overlay deposit-modal-overlay" role="presentation" onMouseDown={(event) => {
          if (event.target === event.currentTarget) closeDetails();
        }}>
          <section className="modal-card deposit-detail-modal" role="dialog" aria-modal="true" aria-labelledby="deposit-detail-title">
            <div className="modal-header">
              <div>
                <h2 id="deposit-detail-title">Security Deposit Details</h2>
                <p>{selectedDeposit.lease_number} · {selectedDeposit.tenant_name}</p>
              </div>
              <button type="button" className="icon-button" aria-label="Close deposit details" onClick={closeDetails} disabled={submitting}><X /></button>
            </div>

            {detailsLoading && <p className="deposit-loading">Loading deposit details and transaction history...</p>}
            {detailError && <div className="listing-error" role="alert">{detailError}</div>}
            {!detailsLoading && !detailError && (
              <>
                <div className="deposit-detail-grid">
                  {[
                    ["Lease", selectedDeposit.lease_number],
                    ["Lease status", leaseInfo?.status ? formatStatus(leaseInfo.status) : "Unavailable"],
                    ["Tenant", selectedDeposit.tenant_name],
                    ["Property", selectedDeposit.property_name],
                    ["Unit", selectedDeposit.unit_number],
                    ["Deposit status", formatStatus(selectedDeposit.status)],
                    ["Required amount", formatMoney(selectedDeposit.required_amount)],
                    ["Total received", formatMoney(selectedDeposit.total_received)],
                    ["Outstanding", formatMoney(selectedDeposit.outstanding_amount)],
                    ["Total refunded", formatMoney(selectedDeposit.total_refunded)],
                    ["Total deducted", formatMoney(selectedDeposit.total_deducted)],
                    ["Balance held", formatMoney(selectedDeposit.balance_held)],
                    ["Account created", formatDateTime(selectedDeposit.created_at)],
                    ["Last updated", formatDateTime(selectedDeposit.updated_at)],
                  ].map(([label, value]) => <div className="deposit-detail-item" key={label}><span>{label}</span><strong>{value}</strong></div>)}
                </div>
                {leaseInfoError && <p className="deposit-info-note" role="status">Lease status could not be verified. Refunds and deductions are disabled; the backend will validate every transaction.</p>}

                <section className="deposit-history" aria-labelledby="deposit-history-title">
                  <h3 id="deposit-history-title">Transaction History</h3>
                  {transactions.length === 0 ? <p className="deposit-empty-history">No transactions have been recorded.</p> : (
                    <div className="deposit-history-list">
                      {transactions.map((item) => (
                        <article className="deposit-history-item" key={item.id}>
                          <div>
                            <strong>{formatStatus(item.transaction_type)} · {formatMoney(item.amount)}</strong>
                            <small>{formatDateTime(item.created_at)} · Recorded by {item.recorded_by_name || `User ${item.recorded_by}`}</small>
                          </div>
                          <div className="deposit-history-meta">
                            {item.reference && <span>Reference: {item.reference}</span>}
                            {item.notes && <span>Notes: {item.notes}</span>}
                          </div>
                        </article>
                      ))}
                    </div>
                  )}
                </section>

                {canManage && (
                  <section className="deposit-transaction-section" aria-labelledby="deposit-transaction-title">
                    <h3 id="deposit-transaction-title">Record Transaction</h3>
                    {allowedTypes.length === 0 ? (
                      <p className="deposit-info-note">
                        {selectedDeposit.status === "not_required"
                          ? "No deposit is required for this lease."
                          : settlementStarted
                            ? "Settlement has started. No further payments or remaining settlements are available."
                            : !settledLease
                              ? "Refunds and deductions are available after the lease expires or is terminated."
                              : "No eligible deposit transaction is currently available."}
                      </p>
                    ) : (
                      <form onSubmit={submitTransaction} noValidate>
                        {transactionError && <div className="listing-error" role="alert">{transactionError}</div>}
                        <div className="deposit-transaction-grid">
                          <label className="deposit-form-field">
                            <span>Transaction type</span>
                            <select value={transactionType} onChange={(event) => setTransactionType(event.target.value)} disabled={submitting}>
                              {allowedTypes.map((type) => <option value={type} key={type}>{formatStatus(type)}</option>)}
                            </select>
                          </label>
                          <label className="deposit-form-field">
                            <span>Amount</span>
                            <input type="number" min="0.01" step="0.01" max={transactionType === "payment" ? outstandingAmount : heldAmount} value={transactionForm.amount} onChange={(event) => setTransactionForm((form) => ({ ...form, amount: event.target.value }))} required disabled={submitting} />
                            <small>Available limit: {formatMoney(transactionType === "payment" ? outstandingAmount : heldAmount)}</small>
                          </label>
                          <label className="deposit-form-field">
                            <span>Reference</span>
                            <input type="text" maxLength={100} value={transactionForm.reference} onChange={(event) => setTransactionForm((form) => ({ ...form, reference: event.target.value }))} disabled={submitting} />
                          </label>
                          <label className="deposit-form-field deposit-form-full">
                            <span>Notes{transactionType === "deduction" ? " (required reason)" : ""}</span>
                            <textarea rows={3} value={transactionForm.notes} onChange={(event) => setTransactionForm((form) => ({ ...form, notes: event.target.value }))} required={transactionType === "deduction"} disabled={submitting} />
                          </label>
                        </div>
                        <button type="submit" className="primary-button deposit-submit-button" disabled={submitting || detailsLoading || !allowedTypes.includes(transactionType)}>
                          {submitting ? "Recording..." : `Record ${formatStatus(transactionType)}`}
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
      {savingDepositId && <span className="sr-only" role="status">Saving transaction for deposit {savingDepositId}</span>}
    </div>
  );
}

export default Deposits;

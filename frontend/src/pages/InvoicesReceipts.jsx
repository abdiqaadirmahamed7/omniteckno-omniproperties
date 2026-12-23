import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  Check,
  Clipboard,
  Download,
  FileText,
  ReceiptText,
  Search,
  X,
} from "lucide-react";
import api from "../api/client";
import { useAuth } from "../context/useAuth";
import "./InvoicesReceipts.css";

const PAGE_SIZE = 10;
const INVOICE_STATUSES = ["pending", "partially_paid", "paid", "overdue", "cancelled"];

function formatMoney(value) {
  if (value === null || value === undefined || value === "") return "—";
  return Number(value).toLocaleString("en-US", { style: "currency", currency: "USD" });
}

function formatDate(value) {
  if (!value) return "—";
  const date = new Date(`${value}T00:00:00Z`);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString(undefined, {
    timeZone: "UTC", year: "numeric", month: "short", day: "numeric",
  });
}

function formatDateTime(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function formatStatus(value) {
  return (value || "unknown").split("_")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1)).join(" ");
}

function getErrorMessage(error) {
  const status = error.response?.status;
  if (status === 401) return "Your session has expired. Sign in again to access these documents.";
  if (status === 403) return "You do not have permission to access this document.";
  const data = error.response?.data;
  if (data instanceof Blob) return data.text().then((body) => {
    try {
      const parsed = JSON.parse(body);
      return parsed.detail || Object.values(parsed).flat().join(" ") || "The document request failed.";
    } catch {
      return body || "The document request failed.";
    }
  });
  if (!data) return "Unable to connect to the server. Please try again.";
  if (typeof data === "string") return data;
  if (Array.isArray(data)) return data.map(String).join(" | ");
  return Object.entries(data).map(([key, value]) => {
    const message = Array.isArray(value) ? value.join(", ") : String(value);
    return key === "detail" || key === "non_field_errors" ? message : `${key}: ${message}`;
  }).join(" | ");
}

async function fetchAllPages(resource) {
  const rows = [];
  let page = 1;
  let hasNext = true;
  while (hasNext) {
    const response = await api.get(resource, { params: { page, page_size: 100 } });
    const data = response.data;
    const pageRows = Array.isArray(data) ? data : data.results || [];
    rows.push(...pageRows);
    hasNext = Boolean(data.next);
    page += 1;
  }
  return rows;
}

function safeFilename(value, fallback) {
  const withoutControls = [...(value || fallback)].filter((character) => character.charCodeAt(0) >= 32).join("");
  const normalized = withoutControls.replace(/[\\/:*?"<>|]/g, "_").trim();
  return normalized.toLowerCase().endsWith(".pdf") ? normalized : `${normalized}.pdf`;
}

function filenameFromResponse(response, fallback) {
  const header = response.headers?.["content-disposition"] || "";
  const encoded = header.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
  const standard = header.match(/filename="?([^";]+)"?/i)?.[1];
  let filename = encoded || standard;
  if (filename) {
    try { filename = decodeURIComponent(filename); } catch { /* retain the header value */ }
  }
  return safeFilename(filename, fallback);
}

function DocumentNumber({ value, onCopy }) {
  return (
    <span className="ir-document-number" title={value || "—"}>
      <span>{value || "—"}</span>
      {value && <button type="button" className="ir-copy-button" aria-label={`Copy ${value}`} onClick={() => onCopy(value)}><Clipboard size={14} /></button>}
    </span>
  );
}

function InvoicesReceipts() {
  const { user } = useAuth();
  const canSelectProperty = Boolean(user?.is_superuser
    || user?.roles?.includes("Owner")
    || user?.roles?.includes("Property Manager"));
  const [tab, setTab] = useState("invoices");
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  const [property, setProperty] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [dueFrom, setDueFrom] = useState("");
  const [dueTo, setDueTo] = useState("");
  const [properties, setProperties] = useState([]);
  const [rows, setRows] = useState([]);
  const [count, setCount] = useState(0);
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [hasPrevious, setHasPrevious] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [summary, setSummary] = useState({ invoiced: 0, received: 0, outstanding: 0, receipts: 0 });
  const [summaryLoading, setSummaryLoading] = useState(true);
  const [summaryError, setSummaryError] = useState("");
  const [selected, setSelected] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState("");
  const [downloading, setDownloading] = useState("");
  const [copied, setCopied] = useState(false);

  const totalPages = Math.max(1, Math.ceil(count / PAGE_SIZE));
  const isInvoice = tab === "invoices";
  const pageTitle = isInvoice ? "Invoices" : "Receipts";

  useEffect(() => {
    const timer = setTimeout(() => {
      setQuery(search.trim());
      setPage(1);
    }, 300);
    return () => clearTimeout(timer);
  }, [search]);

  const changeTab = (nextTab) => {
    setTab(nextTab);
    setPage(1);
    setStatus("");
    setProperty("");
    setDateFrom("");
    setDateTo("");
    setDueFrom("");
    setDueTo("");
  };

  useEffect(() => {
    const controller = new AbortController();
    async function loadRows() {
      setLoading(true);
      setError("");
      const params = { search: query, page, page_size: PAGE_SIZE };
      if (property) params.property = property;
      if (isInvoice) {
        if (status) params.status = status;
        if (dateFrom) params.issued_after = dateFrom;
        if (dateTo) params.issued_before = dateTo;
        if (dueFrom) params.due_after = dueFrom;
        if (dueTo) params.due_before = dueTo;
      } else {
        if (dateFrom) params.payment_after = dateFrom;
        if (dateTo) params.payment_before = dateTo;
      }
      try {
        const response = await api.get(`${tab}/`, { params, signal: controller.signal });
        if (!controller.signal.aborted) {
          setRows(response.data.results || []);
          setCount(response.data.count || 0);
          setHasNext(Boolean(response.data.next));
          setHasPrevious(Boolean(response.data.previous));
        }
      } catch (requestError) {
        if (!controller.signal.aborted) setError(await getErrorMessage(requestError));
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    loadRows();
    return () => controller.abort();
  }, [dateFrom, dateTo, dueFrom, dueTo, isInvoice, page, property, query, status, tab]);

  useEffect(() => {
    const controller = new AbortController();
    async function loadSummary() {
      setSummaryLoading(true);
      setSummaryError("");
      try {
        const [invoices, receipts, propertyRows] = await Promise.all([
          fetchAllPages("invoices/"),
          fetchAllPages("receipts/"),
          canSelectProperty ? fetchAllPages("properties/") : Promise.resolve([]),
        ]);
        if (controller.signal.aborted) return;
        const totals = invoices.reduce((value, invoice) => {
          // Cancelled schedules are not current payable obligations. Their recorded
          // payments remain historical receipts and are included in received totals.
          value.received += Number(invoice.total_paid || 0);
          if (invoice.status !== "cancelled") {
            value.invoiced += Number(invoice.original_amount || 0);
            value.outstanding += Number(invoice.outstanding_balance || 0);
          }
          return value;
        }, { invoiced: 0, received: 0, outstanding: 0 });
        setSummary({ ...totals, receipts: receipts.length });
        setProperties(propertyRows.map((row) => ({ id: row.id, name: row.name }))
          .sort((a, b) => a.name.localeCompare(b.name)));
      } catch (requestError) {
        if (!controller.signal.aborted) setSummaryError(await getErrorMessage(requestError));
      } finally {
        if (!controller.signal.aborted) setSummaryLoading(false);
      }
    }
    loadSummary();
    return () => controller.abort();
  }, [canSelectProperty]);

  const openDetails = useCallback(async (document) => {
    setSelected({ type: tab, row: document });
    setDetailLoading(true);
    setDetailError("");
    try {
      const response = await api.get(`${tab}/${document.id}/`);
      setSelected({ type: tab, row: response.data });
    } catch (requestError) {
      setDetailError(await getErrorMessage(requestError));
    } finally {
      setDetailLoading(false);
    }
  }, [tab]);

  const downloadPdf = async (document) => {
    const key = `${tab}-${document.id}`;
    if (downloading) return;
    setDownloading(key);
    try {
      const response = await api.get(`${tab}/${document.id}/pdf/`, { responseType: "blob" });
      const fallback = `${tab === "invoices" ? "invoice" : "receipt"}-${document[tab === "invoices" ? "invoice_number" : "receipt_number"]}`;
      const filename = filenameFromResponse(response, fallback);
      const blob = response.data instanceof Blob
        ? response.data
        : new Blob([response.data], { type: "application/pdf" });
      const objectUrl = URL.createObjectURL(blob);
      const link = window.document.createElement("a");
      link.href = objectUrl;
      link.download = filename;
      link.style.display = "none";
      window.document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    } catch (requestError) {
      setError(await getErrorMessage(requestError));
    } finally {
      setDownloading("");
    }
  };

  const copyNumber = async (value) => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setError("Could not copy the document number. Select and copy it from the details panel.");
    }
  };

  const resetFilters = () => {
    setSearch("");
    setQuery("");
    setStatus("");
    setProperty("");
    setDateFrom("");
    setDateTo("");
    setDueFrom("");
    setDueTo("");
    setPage(1);
  };

  const detailFields = useMemo(() => {
    if (!selected) return [];
    const doc = selected.row;
    if (selected.type === "invoices") return [
      ["Document record", doc.id], ["Rent schedule record", doc.rent_schedule],
      ["Invoice number", doc.invoice_number], ["Tenant", doc.tenant_name], ["Tenant email", doc.tenant_email],
      ["Property", doc.property_name], ["Property address", `${doc.property_address || ""}${doc.property_city ? `, ${doc.property_city}` : ""}`],
      ["Unit", doc.unit_number], ["Lease", doc.lease_number], ["Rental period", `${formatDate(doc.period_start)} – ${formatDate(doc.period_end)}`],
      ["Issued date", formatDate(doc.issued_date)], ["Due date", formatDate(doc.due_date)],
      ["Original amount", formatMoney(doc.original_amount)], ["Total paid", formatMoney(doc.total_paid)],
      ["Outstanding balance", formatMoney(doc.outstanding_balance)], ["Current status", formatStatus(doc.status)],
      ["Created", formatDateTime(doc.created_at)],
    ];
    return [
      ["Document record", doc.id], ["Payment record", doc.rent_payment], ["Invoice record", doc.invoice],
      ["Receipt number", doc.receipt_number], ["Related invoice", doc.invoice_number], ["Tenant", doc.tenant_name],
      ["Property", doc.property_name], ["Property address", `${doc.property_address || ""}${doc.property_city ? `, ${doc.property_city}` : ""}`],
      ["Unit", doc.unit_number], ["Lease", doc.lease_number], ["Rental period", `${formatDate(doc.period_start)} – ${formatDate(doc.period_end)}`],
      ["Payment amount", formatMoney(doc.payment_amount)], ["Payment date", formatDate(doc.payment_date)],
      ["Receipt issued", formatDate(doc.issued_date)], ["Payment reference", doc.payment_reference || "—"],
      ["Recorded by", doc.recorded_by_name || "—"], ["Created", formatDateTime(doc.created_at)],
    ];
  }, [selected]);

  return (
    <div className="invoices-receipts-page">
      <div className="page-header">
        <div className="page-heading">
          <h1>Invoices &amp; Receipts</h1>
          <p>Review issued rent invoices and immutable payment receipts.</p>
        </div>
      </div>

      {summaryError && <div className="listing-error" role="alert">Financial summary unavailable: {summaryError}</div>}
      <section className="stats-grid ir-summary" aria-label="Invoice and receipt summary">
        {[
          ["Total Invoiced", summary.invoiced, FileText],
          ["Total Received", summary.received, Check],
          ["Outstanding Balance", summary.outstanding, AlertCircle],
          ["Total Receipts", summary.receipts, ReceiptText],
        ].map(([label, value, Icon]) => (
          <article className="stat-card" key={label}>
            <div className="stat-icon"><Icon size={22} /></div>
            <p>{label}</p>
            <h2 aria-live="polite">{summaryLoading ? "—" : label === "Total Receipts" ? Number(value).toLocaleString() : formatMoney(value)}</h2>
          </article>
        ))}
      </section>

      <section className="content-card ir-content">
        <div className="ir-tabs" role="tablist" aria-label="Financial documents">
          <button type="button" role="tab" aria-selected={isInvoice} className={isInvoice ? "active" : ""} onClick={() => changeTab("invoices")}><FileText size={17} /> Invoices</button>
          <button type="button" role="tab" aria-selected={!isInvoice} className={!isInvoice ? "active" : ""} onClick={() => changeTab("receipts")}><ReceiptText size={17} /> Receipts</button>
        </div>
        {error && <div className="listing-error" role="alert">{error}</div>}
        {copied && <div className="listing-success" role="status">Document number copied.</div>}

        <div className="ir-filters">
          <label className="search-box ir-search">
            <Search size={18} aria-hidden="true" />
            <input aria-label={`Search ${pageTitle.toLowerCase()}`} value={search} onChange={(event) => setSearch(event.target.value)} placeholder={isInvoice ? "Search number, tenant, property, unit..." : "Search receipt, invoice, tenant, property..."} />
          </label>
          {isInvoice && <label className="ir-filter-field"><span>Status</span><select value={status} onChange={(event) => { setStatus(event.target.value); setPage(1); }}><option value="">All statuses</option>{INVOICE_STATUSES.map((item) => <option key={item} value={item}>{formatStatus(item)}</option>)}</select></label>}
          {canSelectProperty && <label className="ir-filter-field"><span>Property</span><select value={property} onChange={(event) => { setProperty(event.target.value); setPage(1); }}><option value="">All properties</option>{properties.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>}
          <label className="ir-filter-field"><span>{isInvoice ? "Issued from" : "Payment from"}</span><input type="date" value={dateFrom} onChange={(event) => { setDateFrom(event.target.value); setPage(1); }} /></label>
          <label className="ir-filter-field"><span>{isInvoice ? "Issued to" : "Payment to"}</span><input type="date" value={dateTo} onChange={(event) => { setDateTo(event.target.value); setPage(1); }} /></label>
          {isInvoice && <>
            <label className="ir-filter-field"><span>Due from</span><input type="date" value={dueFrom} onChange={(event) => { setDueFrom(event.target.value); setPage(1); }} /></label>
            <label className="ir-filter-field"><span>Due to</span><input type="date" value={dueTo} onChange={(event) => { setDueTo(event.target.value); setPage(1); }} /></label>
          </>}
          <button type="button" className="secondary-button ir-clear" onClick={resetFilters}>Clear filters</button>
        </div>

        <div className="ir-count">{loading ? "Loading documents..." : `${count.toLocaleString()} ${pageTitle.toLowerCase()}`}</div>
        <div className="table-responsive ir-table-wrap">
          {isInvoice ? (
            <table className="data-table ir-table ir-invoice-table">
              <thead><tr><th>Invoice</th><th>Tenant</th><th>Property / Unit</th><th>Rental period</th><th>Issued</th><th>Due</th><th>Original</th><th>Paid</th><th>Outstanding</th><th>Status</th><th>Actions</th></tr></thead>
              <tbody>
                {loading ? <tr><td colSpan={11} className="ir-message">Loading invoices...</td></tr> : error ? <tr><td colSpan={11} className="ir-message">Invoices could not be loaded.</td></tr> : rows.length === 0 ? <tr><td colSpan={11} className="ir-message">No invoices match these filters.</td></tr> : rows.map((invoice) => (
                  <tr key={invoice.id}>
                    <td><DocumentNumber value={invoice.invoice_number} onCopy={copyNumber} /></td><td>{invoice.tenant_name}</td>
                    <td>{invoice.property_name}<small>Unit {invoice.unit_number}</small></td><td>{formatDate(invoice.period_start)} – {formatDate(invoice.period_end)}</td>
                    <td>{formatDate(invoice.issued_date)}</td><td>{formatDate(invoice.due_date)}</td><td>{formatMoney(invoice.original_amount)}</td>
                    <td>{formatMoney(invoice.total_paid)}</td><td>{formatMoney(invoice.outstanding_balance)}</td>
                    <td><span className={`status-badge ir-status ir-status-${invoice.status}`}>{formatStatus(invoice.status)}</span></td>
                    <td><div className="ir-actions"><button type="button" className="listing-action-button" onClick={() => openDetails(invoice)}><FileText size={14} /> Details</button><button type="button" className="ir-download" disabled={Boolean(downloading)} onClick={() => downloadPdf(invoice)}><Download size={14} />{downloading === `invoices-${invoice.id}` ? "Downloading" : "PDF"}</button></div></td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <table className="data-table ir-table ir-receipt-table">
              <thead><tr><th>Receipt</th><th>Invoice</th><th>Tenant</th><th>Property / Unit</th><th>Payment amount</th><th>Payment date</th><th>Reference</th><th>Recorded by</th><th>Actions</th></tr></thead>
              <tbody>
                {loading ? <tr><td colSpan={9} className="ir-message">Loading receipts...</td></tr> : error ? <tr><td colSpan={9} className="ir-message">Receipts could not be loaded.</td></tr> : rows.length === 0 ? <tr><td colSpan={9} className="ir-message">No receipts match these filters.</td></tr> : rows.map((receipt) => (
                  <tr key={receipt.id}>
                    <td><DocumentNumber value={receipt.receipt_number} onCopy={copyNumber} /></td><td><DocumentNumber value={receipt.invoice_number} onCopy={copyNumber} /></td>
                    <td>{receipt.tenant_name}</td><td>{receipt.property_name}<small>Unit {receipt.unit_number}</small></td>
                    <td>{formatMoney(receipt.payment_amount)}</td><td>{formatDate(receipt.payment_date)}</td><td className="ir-wrap-cell">{receipt.payment_reference || "—"}</td><td>{receipt.recorded_by_name || "—"}</td>
                    <td><div className="ir-actions"><button type="button" className="listing-action-button" onClick={() => openDetails(receipt)}><FileText size={14} /> Details</button><button type="button" className="ir-download" disabled={Boolean(downloading)} onClick={() => downloadPdf(receipt)}><Download size={14} />{downloading === `receipts-${receipt.id}` ? "Downloading" : "PDF"}</button></div></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
        <div className="pagination" aria-label={`${pageTitle} pages`}>
          <button type="button" disabled={!hasPrevious || loading} onClick={() => setPage((value) => Math.max(1, value - 1))}>Previous</button>
          <span>Page {page} of {totalPages}</span>
          <button type="button" disabled={!hasNext || loading} onClick={() => setPage((value) => value + 1)}>Next</button>
        </div>
      </section>

      {selected && <div className="modal-overlay ir-modal-overlay" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setSelected(null); }}>
        <section className="modal-card ir-detail-modal" role="dialog" aria-modal="true" aria-labelledby="ir-detail-title">
          <div className="modal-header"><div><h2 id="ir-detail-title">{selected.type === "invoices" ? "Invoice details" : "Receipt details"}</h2><p>{selected.type === "invoices" ? selected.row.invoice_number : selected.row.receipt_number}</p></div><button type="button" className="icon-button" aria-label="Close document details" onClick={() => setSelected(null)}><X /></button></div>
          {detailError && <div className="listing-error" role="alert">{detailError}</div>}
          {detailLoading ? <p className="ir-detail-loading">Loading document details...</p> : <>
            <div className="ir-detail-number"><strong>{selected.type === "invoices" ? "Invoice number" : "Receipt number"}</strong><code>{selected.type === "invoices" ? selected.row.invoice_number : selected.row.receipt_number}</code><button type="button" className="secondary-button" onClick={() => copyNumber(selected.type === "invoices" ? selected.row.invoice_number : selected.row.receipt_number)}><Clipboard size={14} /> Copy number</button></div>
            <div className="ir-detail-grid">{detailFields.map(([label, value]) => <div className="ir-detail-item" key={label}><span>{label}</span><strong>{value || "—"}</strong></div>)}</div>
          </>}
          <div className="ir-modal-actions"><button type="button" className="primary-button" disabled={Boolean(downloading)} onClick={() => downloadPdf(selected.row)}><Download size={15} />{downloading ? "Downloading..." : "Download PDF"}</button><button type="button" className="secondary-button" onClick={() => setSelected(null)}>Close</button></div>
        </section>
      </div>}
    </div>
  );
}

export default InvoicesReceipts;

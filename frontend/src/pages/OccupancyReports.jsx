import { useEffect, useState } from "react";
import { Download, FileBarChart2, RefreshCw, Search, TriangleAlert } from "lucide-react";
import api from "../api/client";
import { useAuth } from "../context/useAuth";
import "./OccupancyReports.css";

const PAGE_SIZE = 10;
const UNIT_TYPES = ["apartment", "office", "shop", "room", "house"];
const CHART_COLORS = { occupied: "#3b82f6", available: "#22c55e", maintenance: "#f59e0b" };

function formatPercent(value) {
  return value === null || value === undefined ? "N/A" : `${Number(value).toFixed(2)}%`;
}

function formatDate(value) {
  if (!value) return "—";
  const [year, month, day] = value.split("-").map(Number);
  return new Intl.DateTimeFormat(undefined, {
    year: "numeric", month: "short", day: "numeric", timeZone: "UTC",
  }).format(new Date(Date.UTC(year, month - 1, day)));
}

function daysInclusive(start, end) {
  const [startYear, startMonth, startDay] = start.split("-").map(Number);
  const [endYear, endMonth, endDay] = end.split("-").map(Number);
  return Math.floor((Date.UTC(endYear, endMonth - 1, endDay) - Date.UTC(startYear, startMonth - 1, startDay)) / 86400000) + 1;
}

function validDateString(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value || "")) return false;
  const [year, month, day] = value.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day)).toISOString().slice(0, 10) === value;
}

function getErrorMessage(error) {
  if (error.response?.status === 401) return "Your session has expired. Please sign in again.";
  if (error.response?.status === 403) return "You do not have permission to view occupancy reports.";
  const data = error.response?.data;
  if (!data) return "Unable to connect to the server. Please try again.";
  if (typeof data === "string") return data;
  if (Array.isArray(data)) return data.map(String).join(" | ");
  return Object.entries(data).map(([key, value]) => {
    const message = Array.isArray(value) ? value.join(", ") : String(value);
    return key === "detail" ? message : `${key}: ${message}`;
  }).join(" | ");
}

async function fetchAllPages(resource, params, signal) {
  const rows = [];
  let page = 1;
  let hasNext = true;
  while (hasNext) {
    const response = await api.get(resource, { params: { ...params, page, page_size: 100 }, signal });
    rows.push(...(response.data.results || []));
    hasNext = Boolean(response.data.next);
    page += 1;
  }
  return rows;
}

function OccupancyDonut({ summary }) {
  const total = Number(summary?.total_units || 0);
  const segments = [
    { key: "occupied", label: "Occupied", count: Number(summary?.occupied_units || 0), rate: summary?.occupancy_rate },
    { key: "available", label: "Available", count: Number(summary?.available_units || 0), rate: summary?.available_unit_rate },
    { key: "maintenance", label: "Maintenance", count: Number(summary?.maintenance_units || 0), rate: summary?.maintenance_rate },
  ];
  const circumference = 2 * Math.PI * 43;
  let preceding = 0;
  return (
    <div className="occupancy-donut-layout">
      {total === 0 ? <div className="occupancy-donut-empty" role="img" aria-label="No units in the selected report"><FileBarChart2 size={32} /><span>No units</span></div> : (
        <svg className="occupancy-donut" viewBox="0 0 120 120" role="img" aria-label={`Occupancy distribution. ${summary.occupied_units} occupied, ${summary.available_units} available, ${summary.maintenance_units} under maintenance.`}>
          <circle cx="60" cy="60" r="43" fill="none" stroke="#e2e8f0" strokeWidth="18" />
          {segments.filter((item) => item.count > 0).map((item) => {
            const length = circumference * item.count / total;
            const circle = <circle key={item.key} cx="60" cy="60" r="43" fill="none" stroke={CHART_COLORS[item.key]} strokeWidth="18" strokeDasharray={`${length} ${circumference - length}`} strokeDashoffset={-preceding} transform="rotate(-90 60 60)" />;
            preceding += length;
            return circle;
          })}
          <text x="60" y="57" textAnchor="middle" className="occupancy-donut-value">{formatPercent(summary.occupancy_rate)}</text>
          <text x="60" y="72" textAnchor="middle" className="occupancy-donut-caption">occupied</text>
        </svg>
      )}
      <div className="occupancy-donut-legend" aria-label="Unit status distribution">
        {segments.map((item) => <div className="occupancy-legend-row" key={item.key}><span><i style={{ backgroundColor: CHART_COLORS[item.key] }} />{item.label}</span><strong>{item.count.toLocaleString()} <small>({formatPercent(item.rate)})</small></strong></div>)}
      </div>
    </div>
  );
}

function PropertyRateChart({ properties }) {
  if (properties.length === 0) return <div className="occupancy-chart-empty">No property data matches the current filters.</div>;
  return <div className="occupancy-rate-chart" role="img" aria-label={`Occupancy rates for ${properties.length} properties on the current table page`}>
    {properties.map((property) => <div className="occupancy-rate-row" key={property.property_id}>
      <span className="occupancy-rate-name" title={property.property_name}>{property.property_name}</span>
      <div className="occupancy-rate-track"><div className="occupancy-rate-fill" style={{ width: `${Math.max(0, Math.min(100, Number(property.occupancy_rate || 0)))}%` }} /></div>
      <strong>{formatPercent(property.occupancy_rate)}</strong>
    </div>)}
  </div>;
}

function lineSegments(points) {
  const groups = [];
  let current = [];
  points.forEach((point) => {
    if (point.value === null || point.value === undefined || !Number.isFinite(Number(point.value))) {
      if (current.length) groups.push(current);
      current = [];
    } else current.push(point);
  });
  if (current.length) groups.push(current);
  return groups;
}

function TrendChart({ buckets }) {
  if (!buckets.length) return <div className="occupancy-chart-empty">No trend data is available for this date range.</div>;
  const width = Math.max(820, buckets.length * 54);
  const height = 250;
  const left = 46;
  const right = width - 18;
  const top = 18;
  const bottom = 202;
  const x = (index) => buckets.length === 1 ? (left + right) / 2 : left + index * (right - left) / (buckets.length - 1);
  const y = (value) => bottom - Math.max(0, Math.min(100, Number(value))) / 100 * (bottom - top);
  const actual = lineSegments(buckets.map((bucket, index) => ({ index, value: bucket.occupancy_rate_excluding_maintenance })));
  const projected = lineSegments(buckets.map((bucket, index) => ({ index, value: bucket.projected_occupancy_rate })));
  const labelStep = Math.max(1, Math.ceil(buckets.length / 12));
  return <div className="occupancy-trend-chart-scroll" role="region" aria-label="Scrollable occupancy trend chart" tabIndex="0"><svg className="occupancy-trend-chart" style={{ width: `${width}px` }} viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Elapsed actual occupancy through the server date, excluding maintenance, compared with full-period projected occupancy including reservations">
    {[0, 25, 50, 75, 100].map((value) => <g key={value}><line x1={left} x2={right} y1={y(value)} y2={y(value)} className="trend-grid-line" /><text x={left - 8} y={y(value) + 4} textAnchor="end" className="trend-axis-label">{value}%</text></g>)}
    {actual.map((group, index) => <polyline key={`actual-${index}`} points={group.map((point) => `${x(point.index)},${y(point.value)}`).join(" ")} className="trend-actual-line" />)}
    {projected.map((group, index) => <polyline key={`projected-${index}`} points={group.map((point) => `${x(point.index)},${y(point.value)}`).join(" ")} className="trend-projected-line" />)}
    {buckets.map((bucket, index) => <g key={bucket.bucket}>
      {bucket.occupancy_rate_excluding_maintenance !== null && <circle cx={x(index)} cy={y(bucket.occupancy_rate_excluding_maintenance)} r="3.5" className="trend-actual-point"><title>{bucket.bucket}: elapsed actual occupancy, excluding maintenance {formatPercent(bucket.occupancy_rate_excluding_maintenance)}</title></circle>}
      {bucket.projected_occupancy_rate !== null && <circle cx={x(index)} cy={y(bucket.projected_occupancy_rate)} r="3.5" className="trend-projected-point"><title>{bucket.bucket}: full-period projected occupancy {formatPercent(bucket.projected_occupancy_rate)}</title></circle>}
      {(index % labelStep === 0 || index === buckets.length - 1) && <text x={x(index)} y={bottom + 22} textAnchor="middle" className="trend-axis-label">{bucket.bucket}</text>}
    </g>)}
  </svg></div>;
}

function OccupancyReports() {
  const { user } = useAuth();
  const canView = Boolean(user?.is_superuser
    || user?.roles?.includes("Owner")
    || user?.roles?.includes("Property Manager"));
  const [section, setSection] = useState("overview");
  const [properties, setProperties] = useState([]);
  const [optionsError, setOptionsError] = useState("");
  const [report, setReport] = useState(null);
  const [reportError, setReportError] = useState("");
  const [reportLoading, setReportLoading] = useState(true);
  const [propertyFilter, setPropertyFilter] = useState("");
  const [unitTypeFilter, setUnitTypeFilter] = useState("");
  const [search, setSearch] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [hasPrevious, setHasPrevious] = useState(false);
  const [reloadReport, setReloadReport] = useState(0);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState("");
  const [trendDraft, setTrendDraft] = useState({ start_date: "", end_date: "", granularity: "daily", property: "", unit_type: "" });
  const [trendApplied, setTrendApplied] = useState({ start_date: "", end_date: "", granularity: "daily", property: "", unit_type: "" });
  const [trendDefaults, setTrendDefaults] = useState({ start_date: "", end_date: "" });
  const [trendData, setTrendData] = useState(null);
  const [trendError, setTrendError] = useState("");
  const [trendLoading, setTrendLoading] = useState(true);
  const [trendValidationError, setTrendValidationError] = useState("");
  const [reloadTrend, setReloadTrend] = useState(0);
  const [showConflicts, setShowConflicts] = useState(false);

  const propertyRows = report?.results || [];
  const totalPages = Math.max(1, Math.ceil((report?.count || 0) / PAGE_SIZE));
  const portfolio = report?.portfolio_summary;

  useEffect(() => {
    const timer = setTimeout(() => {
      setSearchQuery(search.trim());
      setPage(1);
    }, 300);
    return () => clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    if (!canView) return undefined;
    const controller = new AbortController();
    async function loadProperties() {
      try {
        const rows = await fetchAllPages("properties/", {}, controller.signal);
        if (!controller.signal.aborted) setProperties(rows);
      } catch (requestError) {
        if (!controller.signal.aborted) setOptionsError(getErrorMessage(requestError));
      }
    }
    loadProperties();
    return () => controller.abort();
  }, [canView]);

  useEffect(() => {
    if (!canView) return undefined;
    const controller = new AbortController();
    async function loadReport() {
      setReportLoading(true);
      setReportError("");
      const params = {
        property: propertyFilter,
        unit_type: unitTypeFilter,
        search: searchQuery,
        page,
        page_size: PAGE_SIZE,
      };
      Object.keys(params).forEach((key) => { if (params[key] === "") delete params[key]; });
      try {
        const response = await api.get("occupancy-reports/", { params, signal: controller.signal });
        if (!controller.signal.aborted) {
          setReport(response.data);
          setHasNext(Boolean(response.data.next));
          setHasPrevious(Boolean(response.data.previous));
        }
      } catch (requestError) {
        if (!controller.signal.aborted) {
          setReport(null);
          setReportError(getErrorMessage(requestError));
        }
      } finally {
        if (!controller.signal.aborted) setReportLoading(false);
      }
    }
    loadReport();
    return () => controller.abort();
  }, [canView, propertyFilter, unitTypeFilter, searchQuery, page, reloadReport]);

  useEffect(() => {
    if (!canView || section !== "trends") return undefined;
    const controller = new AbortController();
    async function loadTrends() {
      setTrendLoading(true);
      setTrendError("");
      const params = {
        ...(trendApplied.start_date ? { start_date: trendApplied.start_date } : {}),
        ...(trendApplied.end_date ? { end_date: trendApplied.end_date } : {}),
        ...(trendApplied.property ? { property: trendApplied.property } : {}),
        ...(trendApplied.unit_type ? { unit_type: trendApplied.unit_type } : {}),
        granularity: trendApplied.granularity,
      };
      try {
        const response = await api.get("occupancy-reports/trends/", { params, signal: controller.signal });
        if (!controller.signal.aborted) {
          setTrendData(response.data);
          if (!trendDefaults.start_date) {
            const defaults = {
              start_date: response.data.applied_filters.start_date,
              end_date: response.data.applied_filters.end_date,
            };
            setTrendDefaults(defaults);
            setTrendDraft((previous) => ({ ...previous, ...defaults }));
            setTrendApplied((previous) => ({ ...previous, ...defaults }));
          }
        }
      } catch (requestError) {
        if (!controller.signal.aborted) setTrendError(getErrorMessage(requestError));
      } finally {
        if (!controller.signal.aborted) setTrendLoading(false);
      }
    }
    loadTrends();
    return () => controller.abort();
  }, [canView, section, trendApplied, trendDefaults.start_date, reloadTrend]);

  const downloadCsv = async () => {
    if (exporting) return;
    setExporting(true);
    setExportError("");
    try {
      const params = {
        property: propertyFilter,
        unit_type: unitTypeFilter,
        search: searchQuery,
      };
      Object.keys(params).forEach((key) => { if (params[key] === "") delete params[key]; });
      const response = await api.get("occupancy-reports/export/", { params, responseType: "blob" });
      const disposition = response.headers["content-disposition"] || "";
      const encodedName = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
      const basicName = disposition.match(/filename="?([^";]+)"?/i)?.[1];
      const candidate = encodedName ? decodeURIComponent(encodedName) : basicName;
      const filename = candidate && /^[a-zA-Z0-9._-]+\.csv$/.test(candidate)
        ? candidate
        : `occupancy-report-${report?.server_date || "export"}.csv`;
      const objectUrl = URL.createObjectURL(new Blob([response.data], { type: "text/csv;charset=utf-8" }));
      const anchor = document.createElement("a");
      anchor.href = objectUrl;
      anchor.download = filename;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    } catch (requestError) {
      const responseData = requestError.response?.data;
      if (responseData instanceof Blob) {
        try {
          const parsed = JSON.parse(await responseData.text());
          setExportError(getErrorMessage({
            response: { status: requestError.response?.status, data: parsed },
          }));
        } catch {
          setExportError("The occupancy CSV could not be downloaded. Please try again.");
        }
      } else setExportError(getErrorMessage(requestError));
    } finally {
      setExporting(false);
    }
  };

  const applyTrendFilters = () => {
    setTrendValidationError("");
    const { start_date: start, end_date: end } = trendDraft;
    if (!validDateString(start) || !validDateString(end)) {
      setTrendValidationError("Choose valid start and end dates.");
      return;
    }
    if (end < start) {
      setTrendValidationError("End date must be on or after start date.");
      return;
    }
    if (daysInclusive(start, end) > 366) {
      setTrendValidationError("Date ranges cannot exceed 366 inclusive days.");
      return;
    }
    setTrendApplied({ ...trendDraft });
  };

  const resetTrendFilters = () => {
    setTrendValidationError("");
    const reset = {
      ...trendDefaults,
      granularity: "daily",
      property: "",
      unit_type: "",
    };
    setTrendDraft(reset);
    setTrendApplied(reset);
  };

  const changeReportFilter = (setter, value) => {
    setter(value);
    setPage(1);
  };

  if (!canView) {
    return <div className="occupancy-page"><div className="error" role="alert">You do not have permission to view occupancy reports.</div></div>;
  }

  return (
    <div className="occupancy-page">
      <div className="page-header occupancy-header">
        <div className="page-heading"><h1>Occupancy Reports</h1><p>Review current unit operations, property performance, and date-based occupancy trends.</p></div>
        <div className="occupancy-server-date">Server date <strong>{formatDate(report?.server_date || trendData?.server_date)}</strong></div>
      </div>

      <div className="occupancy-section-switch" role="group" aria-label="Occupancy report section">
        <button type="button" className={section === "overview" ? "active" : ""} aria-pressed={section === "overview"} onClick={() => setSection("overview")}>Current Overview</button>
        <button type="button" className={section === "trends" ? "active" : ""} aria-pressed={section === "trends"} onClick={() => setSection("trends")}>Occupancy Trends</button>
      </div>

      {section === "overview" ? <>
        <section className="occupancy-summary-grid" aria-label="Filtered portfolio summary">
          {[
            ["Total Properties", "total_properties", "properties"],
            ["Total Units", "total_units", "units"],
            ["Occupied Units", "occupied_units", "occupied"],
            ["Available Units", "available_units", "available"],
            ["Maintenance Units", "maintenance_units", "maintenance"],
            ["Occupancy Rate", "occupancy_rate", "rate"],
          ].map(([label, key, tone]) => {
            const value = portfolio?.[key];
            const shown = tone === "rate" ? formatPercent(value) : (value === undefined ? "—" : Number(value).toLocaleString());
            return <article className="stat-card occupancy-stat-card" key={key}><p>{label}</p><h2 className={`occupancy-value-${tone}`}>{reportLoading ? "…" : shown}</h2></article>;
          })}
        </section>
        <p className="occupancy-filter-context">Summary cards and property rows reflect the selected property, unit type, and search filters. Portfolio rates use total unit counts from all matching properties, before table pagination.</p>

        <section className="occupancy-secondary-grid" aria-label="Additional occupancy measures">
          <article><span>Occupancy excluding maintenance</span><strong>{reportLoading ? "…" : formatPercent(portfolio?.occupancy_rate_excluding_maintenance)}</strong></article>
          <article><span>Available unit rate</span><strong>{reportLoading ? "…" : formatPercent(portfolio?.available_unit_rate)}</strong></article>
          <article><span>Units with availability conflicts</span><strong>{reportLoading ? "…" : Number(portfolio?.units_with_availability_conflicts || 0).toLocaleString()}</strong></article>
          <article><span>Unit status discrepancies</span><strong>{reportLoading ? "…" : Number(portfolio?.unit_status_discrepancies || 0).toLocaleString()}</strong></article>
        </section>

        <section className="occupancy-filters-card content-card">
          <div className="occupancy-filters">
            <label className="occupancy-filter-field"><span>Property</span><select aria-label="Filter by property" value={propertyFilter} onChange={(event) => changeReportFilter(setPropertyFilter, event.target.value)}><option value="">All properties</option>{properties.map((property) => <option key={property.id} value={property.id}>{property.name}</option>)}</select></label>
            <label className="occupancy-filter-field"><span>Unit type</span><select aria-label="Filter by unit type" value={unitTypeFilter} onChange={(event) => changeReportFilter(setUnitTypeFilter, event.target.value)}><option value="">All unit types</option>{UNIT_TYPES.map((type) => <option key={type} value={type}>{type.charAt(0).toUpperCase() + type.slice(1)}</option>)}</select></label>
            <label className="occupancy-filter-field occupancy-search-field"><span>Property search</span><div className="search-box"><Search size={17} /><input aria-label="Search properties or units" placeholder="Search property or unit" value={search} onChange={(event) => { setSearch(event.target.value); setPage(1); }} /></div></label>
            <button type="button" className="secondary-button occupancy-clear-button" onClick={() => { setPropertyFilter(""); setUnitTypeFilter(""); setSearch(""); setSearchQuery(""); setPage(1); }}>Clear filters</button>
            <button type="button" className="primary-button occupancy-export-button" onClick={downloadCsv} disabled={exporting}><Download size={16} />{exporting ? "Preparing CSV…" : "Export CSV"}</button>
          </div>
          {optionsError && <p className="occupancy-options-error" role="alert">Property options could not be loaded. {optionsError}</p>}
          {exportError && <p className="occupancy-export-error" role="alert">{exportError}</p>}
        </section>

        {report?.data_quality_warnings?.length > 0 && <section className="occupancy-warning-box" aria-label="Data quality warnings"><div className="occupancy-warning-title"><TriangleAlert size={18} /><strong>Data quality and methodology</strong></div><ul>{report.data_quality_warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul>{report.methodology?.current_overview && <p>{report.methodology.current_overview}</p>}</section>}

        <div className="occupancy-charts-grid">
          <section className="content-card occupancy-chart-card"><div className="occupancy-card-heading"><div><h2>Occupancy distribution</h2><p>Stored unit statuses across matching properties</p></div></div>{reportError ? <div className="occupancy-chart-empty">Unable to load distribution.</div> : reportLoading ? <div className="occupancy-chart-empty">Loading distribution…</div> : <OccupancyDonut summary={portfolio || {}} />}</section>
          <section className="content-card occupancy-chart-card"><div className="occupancy-card-heading"><div><h2>Property occupancy</h2><p>Occupancy rates for the current property table page</p></div></div>{reportError ? <div className="occupancy-chart-empty">Unable to load property rates.</div> : reportLoading ? <div className="occupancy-chart-empty">Loading property rates…</div> : <PropertyRateChart properties={propertyRows} />}</section>
        </div>

        <section className="content-card occupancy-table-card">
          <div className="occupancy-table-heading"><div><h2>Property breakdown</h2><p>{report?.count?.toLocaleString() || 0} matching properties</p></div><button type="button" className="occupancy-refresh-button" onClick={() => setReloadReport((value) => value + 1)} disabled={reportLoading} aria-label="Refresh occupancy report"><RefreshCw size={17} /></button></div>
          {reportError ? <div className="occupancy-state occupancy-error-state" role="alert"><TriangleAlert size={22} /><p>{reportError}</p><button type="button" className="secondary-button" onClick={() => setReloadReport((value) => value + 1)}>Retry</button></div>
            : reportLoading ? <div className="occupancy-state" role="status">Loading occupancy report…</div>
              : propertyRows.length === 0 ? <div className="empty-state occupancy-empty"><FileBarChart2 size={42} /><h3>No matching properties</h3><p>Change the filters to view another authorized property set.</p></div>
                : <div className="occupancy-table-scroll" role="region" aria-label="Scrollable property occupancy table" tabIndex="0"><table className="occupancy-table"><thead><tr><th>Property</th><th>Total units</th><th>Occupied</th><th>Available</th><th>Maintenance</th><th>Occupancy</th><th>Available rate</th><th>Maintenance rate</th><th>Excl. maintenance</th><th>Conflicts</th><th>Discrepancies</th></tr></thead><tbody>{propertyRows.map((item) => <tr key={item.property_id}><td><strong title={item.property_name}>{item.property_name}</strong></td><td>{item.total_units}</td><td>{item.occupied_units}</td><td>{item.available_units}</td><td>{item.maintenance_units}</td><td>{formatPercent(item.occupancy_rate)}</td><td>{formatPercent(item.available_unit_rate)}</td><td>{formatPercent(item.maintenance_rate)}</td><td>{formatPercent(item.occupancy_rate_excluding_maintenance)}</td><td>{item.availability_conflict_count}</td><td>{item.unit_status_discrepancy_count}</td></tr>)}</tbody></table></div>}
          {!reportError && <div className="pagination occupancy-pagination"><button type="button" className="secondary-button" disabled={!hasPrevious || reportLoading} onClick={() => setPage((value) => Math.max(1, value - 1))}>Previous</button><span>Page {page} of {totalPages}</span><button type="button" className="secondary-button" disabled={!hasNext || reportLoading} onClick={() => setPage((value) => value + 1)}>Next</button></div>}
          {report?.conflicts?.length > 0 && <div className="occupancy-conflict-section"><button type="button" className="occupancy-conflict-toggle" aria-expanded={showConflicts} onClick={() => setShowConflicts((value) => !value)}><TriangleAlert size={17} />{report.conflicts.length} availability conflict records<span>{showConflicts ? "Hide" : "Show"}</span></button>{showConflicts && <div className="occupancy-conflict-list">{report.conflicts.map((item) => <article key={item.unit_id}><strong>{item.property_name} · Unit {item.unit_number}</strong><span>Stored status: {item.stored_unit_status}. Calculated availability: {item.calculated_availability}.</span>{item.details.map((detail, index) => <small key={`${detail.type || "conflict"}-${index}`}>{detail.reason}</small>)}</article>)}</div>}</div>}
        </section>
      </> : <section className="occupancy-trends-section">
        <div className="content-card occupancy-trend-filters">
          <div className="occupancy-trend-filter-grid">
            <label className="occupancy-filter-field"><span>Start date</span><input type="date" value={trendDraft.start_date} onChange={(event) => setTrendDraft((previous) => ({ ...previous, start_date: event.target.value }))} /></label>
            <label className="occupancy-filter-field"><span>End date</span><input type="date" value={trendDraft.end_date} onChange={(event) => setTrendDraft((previous) => ({ ...previous, end_date: event.target.value }))} /></label>
            <label className="occupancy-filter-field"><span>Granularity</span><select value={trendDraft.granularity} onChange={(event) => setTrendDraft((previous) => ({ ...previous, granularity: event.target.value }))}><option value="daily">Daily</option><option value="monthly">Monthly</option></select></label>
            <label className="occupancy-filter-field"><span>Property</span><select value={trendDraft.property} onChange={(event) => setTrendDraft((previous) => ({ ...previous, property: event.target.value }))}><option value="">All properties</option>{properties.map((property) => <option key={property.id} value={property.id}>{property.name}</option>)}</select></label>
            <label className="occupancy-filter-field"><span>Unit type</span><select value={trendDraft.unit_type} onChange={(event) => setTrendDraft((previous) => ({ ...previous, unit_type: event.target.value }))}><option value="">All unit types</option>{UNIT_TYPES.map((type) => <option key={type} value={type}>{type.charAt(0).toUpperCase() + type.slice(1)}</option>)}</select></label>
            <div className="occupancy-trend-actions"><button type="button" className="primary-button" onClick={applyTrendFilters}>Apply</button><button type="button" className="secondary-button" onClick={resetTrendFilters}>Reset</button></div>
          </div>
          {trendValidationError && <p className="occupancy-export-error" role="alert">{trendValidationError}</p>}
        </div>
        {trendError ? <section className="content-card occupancy-state occupancy-error-state" role="alert"><TriangleAlert size={22} /><p>{trendError}</p><button type="button" className="secondary-button" onClick={() => setReloadTrend((value) => value + 1)}>Retry</button></section>
          : trendLoading ? <section className="content-card occupancy-state" role="status">Loading occupancy trends…</section>
            : trendData && <>
              <p className="occupancy-trend-cohort">Current inventory cohort · {trendData.inventory_cohort_units} matching units · {formatDate(trendData.applied_filters.start_date)} through {formatDate(trendData.applied_filters.end_date)}</p>
              <section className="occupancy-trend-metrics">
                <article><span>Eligible unit-days</span><strong>{Number(trendData.summary.eligible_unit_days).toLocaleString()}</strong></article>
                <article><span>Data coverage</span><strong>{formatPercent(trendData.summary.data_coverage_rate)}</strong><small>{Number(trendData.summary.known_unit_days).toLocaleString()} known unit-days in the full period</small></article>
                <article><span>Elapsed occupied unit-days</span><strong>{Number(trendData.summary.elapsed_status_unit_days.occupied).toLocaleString()}</strong><small>Through server date, inclusive</small></article>
                <article><span>Reserved unit-days</span><strong>{Number(trendData.summary.projected_reserved_unit_days).toLocaleString()}</strong><small>Future confirmed reservations</small></article>
                <article><span>Unknown unit-days</span><strong>{Number(trendData.summary.unknown_unit_days).toLocaleString()}</strong><small>Excluded from rate denominators</small></article>
                <article><span>Actual occupancy</span><strong>{formatPercent(trendData.summary.occupancy_rate_excluding_maintenance)}</strong><small>Elapsed through server date; excludes maintenance and unknown unit-days</small></article>
                <article><span>Projected occupancy</span><strong>{formatPercent(trendData.summary.projected_occupancy_rate)}</strong><small>Full period; includes reserved unit-days and excludes maintenance and unknown unit-days</small></article>
              </section>
              <section className="content-card occupancy-trend-chart-card"><div className="occupancy-card-heading"><div><h2>Occupancy trend</h2><p>Actual occupancy uses elapsed unit-days through the server date and excludes maintenance. Projected occupancy uses the full period and includes reservations.</p></div></div><div className="occupancy-trend-legend"><span><i className="occupancy-trend-key actual" />Actual, elapsed and excluding maintenance</span><span><i className="occupancy-trend-key projected" />Projected, full period and including reservations</span></div><TrendChart buckets={trendData.buckets || []} /></section>
              <section className="content-card occupancy-trend-table-card"><div className="occupancy-card-heading"><div><h2>Trend data</h2><p>Actual occupancy is elapsed through the server date and excludes maintenance; projected occupancy covers the full period.</p></div></div><div className="occupancy-table-scroll"><table className="occupancy-trend-table"><thead><tr><th>Period</th><th>Occupied</th><th>Available</th><th>Reserved</th><th>Maintenance</th><th>Unknown</th><th>Actual occupancy (elapsed, excl. maintenance)</th><th>Projected occupancy (full period)</th><th>Coverage</th></tr></thead><tbody>{trendData.buckets.map((bucket) => <tr key={bucket.bucket}><td>{formatDate(bucket.period_start)}{bucket.period_end !== bucket.period_start && <small>through {formatDate(bucket.period_end)}</small>}</td><td>{bucket.status_unit_days.occupied}</td><td>{bucket.status_unit_days.available}</td><td>{bucket.status_unit_days.reserved}</td><td>{bucket.status_unit_days.maintenance}</td><td>{bucket.unknown_unit_days}</td><td>{formatPercent(bucket.occupancy_rate_excluding_maintenance)}</td><td>{formatPercent(bucket.projected_occupancy_rate)}</td><td>{formatPercent(bucket.data_coverage_rate)}</td></tr>)}</tbody></table></div></section>
              <section className="occupancy-warning-box occupancy-trend-warnings"><div className="occupancy-warning-title"><TriangleAlert size={18} /><strong>Historical coverage and methodology</strong></div><ul>{trendData.data_quality_warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul><div className="occupancy-methodology-list">{Object.entries(trendData.methodology).map(([key, value]) => <p key={key}><strong>{key.replaceAll("_", " ")}.</strong> {value}</p>)}</div></section>
            </>}
      </section>}
    </div>
  );
}

export default OccupancyReports;

import { useEffect, useMemo, useState } from "react";
import {
  AlertCircle, CalendarDays, ChevronLeft, ChevronRight, Clock3,
  DoorOpen, RefreshCw, Search, X,
} from "lucide-react";
import api from "../api/client";
import { useAuth } from "../context/useAuth";
import "./AvailabilityCalendar.css";

const PAGE_SIZE = 10;
const STATUS_META = {
  available: { label: "Available", short: "A" },
  occupied: { label: "Occupied", short: "O" },
  reserved: { label: "Reserved", short: "R" },
  maintenance: { label: "Maintenance", short: "M" },
  unknown: { label: "Unknown", short: "?" },
};

function dateString(year, monthIndex, day) {
  return `${year}-${String(monthIndex + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

function monthRange(monthValue) {
  const [year, month] = monthValue.split("-").map(Number);
  const lastDay = new Date(Date.UTC(year, month, 0)).getUTCDate();
  return { start: dateString(year, month - 1, 1), end: dateString(year, month - 1, lastDay) };
}

function shiftMonth(value, amount) {
  const [year, month] = value.split("-").map(Number);
  const next = new Date(Date.UTC(year, month - 1 + amount, 1));
  return `${next.getUTCFullYear()}-${String(next.getUTCMonth() + 1).padStart(2, "0")}`;
}

function daysBetween(start, end) {
  const [sy, sm, sd] = start.split("-").map(Number);
  const [ey, em, ed] = end.split("-").map(Number);
  return Math.floor((Date.UTC(ey, em - 1, ed) - Date.UTC(sy, sm - 1, sd)) / 86400000) + 1;
}

function addDays(value, offset) {
  const [year, month, day] = value.split("-").map(Number);
  const date = new Date(Date.UTC(year, month - 1, day + offset));
  return dateString(date.getUTCFullYear(), date.getUTCMonth(), date.getUTCDate());
}

function dateLabel(value, options = { month: "short", day: "numeric", year: "numeric" }) {
  if (!value) return "—";
  const [year, month, day] = value.split("-").map(Number);
  return new Intl.DateTimeFormat(undefined, { ...options, timeZone: "UTC" })
    .format(new Date(Date.UTC(year, month - 1, day)));
}

function formatMoney(value) {
  if (value === undefined || value === null || value === "") return "—";
  return Number(value).toLocaleString("en-US", { style: "currency", currency: "USD" });
}

function statusAt(unit, day) {
  return unit.availability_periods?.find((period) => period.start_date <= day && period.end_date >= day);
}

function getErrorMessage(error) {
  if (error.response?.status === 401) return "Your session has expired. Please sign in again.";
  if (error.response?.status === 403) return "You do not have permission to view the availability calendar.";
  const data = error.response?.data;
  if (!data) return "Unable to connect to the server. Please try again.";
  if (typeof data === "string") return data;
  if (Array.isArray(data)) return data.join(" ");
  return Object.entries(data).map(([key, value]) => {
    const message = Array.isArray(value) ? value.join(", ") : String(value);
    return key === "detail" ? message : `${key}: ${message}`;
  }).join(" | ");
}

async function getAllPages(resource, signal) {
  const items = [];
  let page = 1;
  let hasNext = true;
  while (hasNext) {
    const { data } = await api.get(resource, {
      params: { page, page_size: 100 },
      signal,
    });
    if (Array.isArray(data)) return data;
    items.push(...(data.results || []));
    hasNext = Boolean(data.next);
    page += 1;
  }
  return items;
}

function AvailabilityCalendar() {
  const { user } = useAuth();
  const canView = Boolean(user?.is_superuser
    || user?.roles?.includes("Owner")
    || user?.roles?.includes("Property Manager"));

  const [units, setUnits] = useState([]);
  const [count, setCount] = useState(0);
  const [page, setPage] = useState(1);
  const [nextPage, setNextPage] = useState(null);
  const [previousPage, setPreviousPage] = useState(null);
  const [range, setRange] = useState({ start: "", end: "" });
  const [draftRange, setDraftRange] = useState({ start: "", end: "" });
  const [currentDate, setCurrentDate] = useState("");
  const [properties, setProperties] = useState([]);
  const [unitOptions, setUnitOptions] = useState([]);
  const [propertyFilter, setPropertyFilter] = useState("");
  const [unitFilter, setUnitFilter] = useState("");
  const [unitTypeFilter, setUnitTypeFilter] = useState("");
  const [search, setSearch] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [stats, setStats] = useState({ total: 0, available: 0, occupied: 0, maintenance: 0 });
  const [limitations, setLimitations] = useState([]);
  const [loading, setLoading] = useState(true);
  const [statsLoading, setStatsLoading] = useState(true);
  const [optionsError, setOptionsError] = useState("");
  const [error, setError] = useState("");
  const [statsError, setStatsError] = useState("");
  const [rangeError, setRangeError] = useState("");
  const [selected, setSelected] = useState(null);
  const [reload, setReload] = useState(0);

  const totalPages = Math.max(1, Math.ceil(count / PAGE_SIZE));
  const activeMonth = (range.start || currentDate).slice(0, 7);
  const eligibleUnits = useMemo(() => unitOptions.filter((unit) =>
    !propertyFilter || String(unit.property) === propertyFilter), [unitOptions, propertyFilter]);

  useEffect(() => {
    const timer = setTimeout(() => {
      setSearchQuery(search.trim());
      setPage(1);
    }, 300);
    return () => clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    if (!selected) return undefined;
    const closeOnEscape = (event) => {
      if (event.key === "Escape") setSelected(null);
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [selected]);

  useEffect(() => {
    if (!canView) return undefined;
    const controller = new AbortController();
    async function loadOptions() {
      try {
        const [propertyRows, unitsRows] = await Promise.all([
          getAllPages("properties/", controller.signal),
          getAllPages("units/", controller.signal),
        ]);
        if (!controller.signal.aborted) {
          setProperties(propertyRows);
          setUnitOptions(unitsRows);
        }
      } catch (requestError) {
        if (!controller.signal.aborted) setOptionsError(getErrorMessage(requestError));
      }
    }
    loadOptions();
    return () => controller.abort();
  }, [canView]);

  const baseFilters = useMemo(() => ({
    ...(propertyFilter ? { property: propertyFilter } : {}),
    ...(unitFilter ? { unit: unitFilter } : {}),
    ...(unitTypeFilter ? { unit_type: unitTypeFilter } : {}),
    ...(searchQuery ? { search: searchQuery } : {}),
  }), [propertyFilter, unitFilter, unitTypeFilter, searchQuery]);

  useEffect(() => {
    if (!canView) return undefined;
    const controller = new AbortController();
    async function loadCalendar() {
      setLoading(true);
      setError("");
      setStatsLoading(true);
      setStatsError("");
      try {
        const params = {
          ...baseFilters,
          ...(range.start && range.end ? { start_date: range.start, end_date: range.end } : {}),
          page,
          page_size: PAGE_SIZE,
        };
        const { data } = await api.get("availability/", { params, signal: controller.signal });
        if (controller.signal.aborted) return;
        setUnits(data.results || []);
        setCount(data.count || 0);
        setNextPage(data.next || null);
        setPreviousPage(data.previous || null);
        setCurrentDate(data.current_date || "");
        setLimitations(data.limitations || []);
        if (!range.start || !range.end) {
          setRange({ start: data.start_date, end: data.end_date });
          setDraftRange({ start: data.start_date, end: data.end_date });
        }
        setLoading(false);

        const todayParams = { ...baseFilters, start_date: data.current_date, end_date: data.current_date, page: 1, page_size: 100 };
        const todayResponse = await api.get("availability/", { params: todayParams, signal: controller.signal });
        const summary = { total: todayResponse.data.count || 0, available: 0, occupied: 0, maintenance: 0 };
        const countAvailability = (records) => records.forEach((unit) => {
          const period = statusAt(unit, data.current_date);
          if (period?.status === "available") summary.available += 1;
          if (period?.status === "occupied") summary.occupied += 1;
          if (period?.status === "maintenance") summary.maintenance += 1;
        });
        countAvailability(todayResponse.data.results || []);
        let next = todayResponse.data.next;
        let guard = 0;
        while (next && guard < 1000 && !controller.signal.aborted) {
          const following = await api.get(next, { signal: controller.signal });
          countAvailability(following.data.results || []);
          next = following.data.next;
          guard += 1;
        }
        if (!controller.signal.aborted) setStats(summary);
      } catch (requestError) {
        if (!controller.signal.aborted) {
          setError(getErrorMessage(requestError));
          setStatsError(getErrorMessage(requestError));
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
          setStatsLoading(false);
        }
      }
    }
    loadCalendar();
    return () => controller.abort();
  }, [canView, baseFilters, range.start, range.end, page, reload]);

  const changeProperty = (value) => {
    setPropertyFilter(value);
    setUnitFilter("");
    setPage(1);
  };

  const chooseMonth = (month) => {
    if (!month) return;
    const newRange = monthRange(month);
    setRange(newRange);
    setDraftRange(newRange);
    setRangeError("");
    setPage(1);
  };

  const applyCustomRange = () => {
    setRangeError("");
    if (!draftRange.start || !draftRange.end) {
      setRangeError("Choose both a start date and an end date.");
      return;
    }
    const [startYear, startMonth, startDay] = draftRange.start.split("-").map(Number);
    const [endYear, endMonth, endDay] = draftRange.end.split("-").map(Number);
    const validStart = Number.isFinite(Date.UTC(startYear, startMonth - 1, startDay))
      && new Date(Date.UTC(startYear, startMonth - 1, startDay)).toISOString().slice(0, 10) === draftRange.start;
    const validEnd = Number.isFinite(Date.UTC(endYear, endMonth - 1, endDay))
      && new Date(Date.UTC(endYear, endMonth - 1, endDay)).toISOString().slice(0, 10) === draftRange.end;
    if (!validStart || !validEnd) {
      setRangeError("Enter valid calendar dates.");
      return;
    }
    if (draftRange.end < draftRange.start) {
      setRangeError("End date must be on or after start date.");
      return;
    }
    if (daysBetween(draftRange.start, draftRange.end) > 366) {
      setRangeError("The selected range cannot exceed 366 inclusive days.");
      return;
    }
    setRange({ ...draftRange });
    setPage(1);
  };

  const clearFilters = () => {
    setPropertyFilter("");
    setUnitFilter("");
    setUnitTypeFilter("");
    setSearch("");
    setSearchQuery("");
    setPage(1);
    if (currentDate) chooseMonth(currentDate.slice(0, 7));
  };

  const moveMonth = (amount) => chooseMonth(shiftMonth(activeMonth || currentDate.slice(0, 7), amount));
  const goToToday = () => currentDate && chooseMonth(currentDate.slice(0, 7));

  const openDetails = (unit, day) => {
    const period = statusAt(unit, day);
    if (period) setSelected({ unit, day, period });
  };

  if (!canView) {
    return <div className="av-page"><div className="error" role="alert">You do not have permission to view the availability calendar.</div></div>;
  }

  const days = range.start && range.end && daysBetween(range.start, range.end) <= 366
    ? Array.from({ length: daysBetween(range.start, range.end) }, (_, index) => addDays(range.start, index))
    : [];

  return (
    <div className="av-page">
      <div className="page-header av-header">
        <div className="page-heading">
          <h1>Availability Calendar</h1>
          <p>Review unit availability across your authorized properties.</p>
        </div>
        <div className="av-header-date"><CalendarDays size={17} /> Server date: <strong>{dateLabel(currentDate)}</strong></div>
      </div>

      <section className="stats-grid av-stats" aria-label="Availability today">
        {[
          { title: "Authorized Units", value: stats.total, icon: DoorOpen, tone: "navy" },
          { title: "Available Today", value: stats.available, icon: CalendarDays, tone: "green" },
          { title: "Occupied Today", value: stats.occupied, icon: Clock3, tone: "blue" },
          { title: "Under Maintenance", value: stats.maintenance, icon: AlertCircle, tone: "amber" },
        ].map(({ title, value, icon: Icon, tone }) => (
          <article className="stat-card av-stat-card" key={title}>
            <div className={`stat-icon av-stat-icon av-${tone}`}><Icon size={21} /></div>
            <p>{title}</p>
            <h2>{statsLoading ? "…" : value.toLocaleString()}</h2>
            <small>Current server date{title === "Authorized Units" ? "; matching filters" : ""}</small>
          </article>
        ))}
      </section>
      {statsError && <p className="av-inline-error" role="alert">Today’s summary could not be loaded. {statsError}</p>}

      <section className="content-card av-controls">
        <div className="av-calendar-nav">
          <div className="av-month-controls">
            <button type="button" className="secondary-button" aria-label="Previous month" onClick={() => moveMonth(-1)} disabled={!activeMonth}>
              <ChevronLeft size={17} />
            </button>
            <label className="av-month-picker"><span className="sr-only">Calendar month</span>
              <input type="month" value={activeMonth} onChange={(event) => chooseMonth(event.target.value)} aria-label="Select calendar month" />
            </label>
            <button type="button" className="secondary-button" aria-label="Next month" onClick={() => moveMonth(1)} disabled={!activeMonth}>
              <ChevronRight size={17} />
            </button>
            <button type="button" className="secondary-button av-today-button" onClick={goToToday}>Today</button>
          </div>
          <div className="av-legend" aria-label="Availability legend">
            {Object.entries(STATUS_META).map(([key, item]) => <span key={key}><i className={`av-swatch av-status-${key}`} />{item.label}</span>)}
          </div>
        </div>

        <div className="av-filters">
          <label className="av-filter-field av-search-field"><span>Search</span>
            <div className="search-box"><Search size={17} /><input aria-label="Search property or unit" placeholder="Property or unit" value={search} onChange={(event) => { setSearch(event.target.value); setPage(1); }} /></div>
          </label>
          <label className="av-filter-field"><span>Property</span>
            <select value={propertyFilter} onChange={(event) => changeProperty(event.target.value)} aria-label="Filter by property"><option value="">All properties</option>{properties.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select>
          </label>
          <label className="av-filter-field"><span>Unit</span>
            <select value={unitFilter} onChange={(event) => { setUnitFilter(event.target.value); setPage(1); }} aria-label="Filter by unit"><option value="">All units</option>{eligibleUnits.map((item) => <option key={item.id} value={item.id}>{item.unit_number} · {item.property_name}</option>)}</select>
          </label>
          <label className="av-filter-field"><span>Unit type</span>
            <select value={unitTypeFilter} onChange={(event) => { setUnitTypeFilter(event.target.value); setPage(1); }} aria-label="Filter by unit type"><option value="">All types</option>{["apartment", "office", "shop", "room", "house"].map((type) => <option key={type} value={type}>{type.charAt(0).toUpperCase() + type.slice(1)}</option>)}</select>
          </label>
          <label className="av-filter-field"><span>Start date</span><input type="date" value={draftRange.start} onChange={(event) => setDraftRange((previous) => ({ ...previous, start: event.target.value }))} aria-label="Custom range start date" /></label>
          <label className="av-filter-field"><span>End date</span><input type="date" value={draftRange.end} onChange={(event) => setDraftRange((previous) => ({ ...previous, end: event.target.value }))} aria-label="Custom range end date" /></label>
          <div className="av-filter-actions"><button type="button" className="primary-button" onClick={applyCustomRange}>Apply dates</button><button type="button" className="secondary-button" onClick={clearFilters}>Clear filters</button></div>
        </div>
        {optionsError && <div className="av-inline-error" role="alert">{optionsError}</div>}
        {rangeError && <div className="av-inline-error" role="alert">{rangeError}</div>}
      </section>

      {limitations.length > 0 && <aside className="av-limitations" aria-label="Availability data limitations"><AlertCircle size={18} /><div><strong>Availability data limitations</strong><ul>{limitations.map((item) => <li key={item}>{item}</li>)}</ul></div></aside>}

      <section className="content-card av-calendar-card">
        <div className="av-calendar-heading"><div><h2>Unit timeline</h2><p>{count.toLocaleString()} matching units · {range.start ? `${dateLabel(range.start)} – ${dateLabel(range.end)}` : "Loading date range"}</p></div><button type="button" className="av-refresh" onClick={() => setReload((value) => value + 1)} disabled={loading} aria-label="Refresh calendar"><RefreshCw size={17} /></button></div>
        {error ? <div className="av-error-state" role="alert"><AlertCircle size={22} /><p>{error}</p><button className="secondary-button" type="button" onClick={() => setReload((value) => value + 1)}>Retry</button></div>
          : loading ? <div className="av-loading" role="status">Loading availability…</div>
            : units.length === 0 ? <div className="empty-state av-empty"><DoorOpen size={42} /><h3>No matching units</h3><p>Try changing the search or filters.</p></div>
              : <div className="av-calendar-scroll" role="region" aria-label="Scrollable unit availability calendar" tabIndex="0">
                <table className="av-timeline-table">
                  <thead><tr><th className="av-unit-column">Property / Unit</th>{days.map((day) => <th key={day} className={day === currentDate ? "av-today-column" : ""} title={dateLabel(day)}><span>{dateLabel(day, { weekday: "short" })}</span><strong>{Number(day.slice(-2))}</strong></th>)}</tr></thead>
                  <tbody>
                    {units.map((unit, index) => {
                      const previous = units[index - 1];
                      const groupStart = !previous || previous.property !== unit.property;
                      return <FragmentRows key={unit.unit} groupStart={groupStart} propertyName={unit.property_name} unit={unit} days={days} currentDate={currentDate} onSelect={openDetails} />;
                    })}
                  </tbody>
                </table>
              </div>}
        {!error && <div className="pagination av-pagination"><button className="secondary-button" disabled={!previousPage || loading} onClick={() => setPage((value) => Math.max(1, value - 1))}>Previous</button><span>Page {page} of {totalPages}</span><button className="secondary-button" disabled={!nextPage || loading} onClick={() => setPage((value) => value + 1)}>Next</button></div>}
      </section>

      {selected && <div className="modal-backdrop av-modal-backdrop" onClick={() => setSelected(null)}>
        <section className="modal av-details" role="dialog" aria-modal="true" aria-labelledby="av-detail-title" onClick={(event) => event.stopPropagation()}>
          <div className="modal-header"><div><h2 id="av-detail-title">Availability details</h2><p>{selected.unit.property_name} · Unit {selected.unit.unit_number}</p></div><button type="button" className="close-button" aria-label="Close details" onClick={() => setSelected(null)}><X size={19} /></button></div>
          <div className="av-detail-body">
            <div className="av-detail-status"><span className={`av-status-pill av-status-${selected.period.status}`}>{STATUS_META[selected.period.status]?.label || selected.period.status}</span><strong>{dateLabel(selected.period.start_date)} – {dateLabel(selected.period.end_date)}</strong></div>
            <dl className="av-detail-grid"><dt>Property</dt><dd>{selected.unit.property_name}</dd><dt>Unit</dt><dd>{selected.unit.unit_number}</dd><dt>Selected date</dt><dd>{dateLabel(selected.day)}</dd><dt>Monthly rent</dt><dd>{formatMoney(selected.unit.monthly_rent)}</dd><dt>Explanation</dt><dd>{selected.period.reason}</dd></dl>
            {selected.period.leases?.length > 0 && <div className="av-detail-section"><h3>Relevant leases</h3>{selected.period.leases.map((lease) => <div className="av-lease-detail" key={lease.id}><strong>{lease.lease_number}</strong><span>{dateLabel(lease.start_date)} – {dateLabel(lease.end_date)}</span><small>Status: {lease.status}</small></div>)}</div>}
            {selected.unit.maintenance_restriction?.currently_restricted && <div className="av-detail-section av-maintenance-note"><h3>Maintenance restriction</h3><p>{selected.unit.maintenance_restriction.reason}</p><p>End date: unknown</p></div>}
            {selected.period.conflicts?.length > 0 && <div className="av-detail-section av-conflict-note"><h3>Availability conflicts</h3>{selected.period.conflicts.map((conflict, index) => <p key={`${conflict.type || "conflict"}-${index}`}>{conflict.reason || JSON.stringify(conflict)}</p>)}</div>}
            {selected.period.status === "unknown" && <p className="av-unknown-note">Availability is unknown for this date. Review the limitation details above before relying on the calendar.</p>}
          </div>
        </section>
      </div>}
    </div>
  );
}

function FragmentRows({ groupStart, propertyName, unit, days, currentDate, onSelect }) {
  return <>
    {groupStart && <tr className="av-property-group"><th className="av-unit-column" colSpan={days.length + 1}>{propertyName}</th></tr>}
    <tr>
      <th scope="row" className="av-unit-column av-unit-label"><strong>{unit.unit_number}</strong><span>{propertyName}</span></th>
      {days.map((day) => {
        const period = statusAt(unit, day);
        const status = period?.status || "unknown";
        const meta = STATUS_META[status] || STATUS_META.unknown;
        return <td key={`${unit.unit}-${day}`} className={day === currentDate ? "av-today-column" : ""}>
          <button type="button" className={`av-day-cell av-status-${status}`} onClick={() => onSelect(unit, day)} aria-label={`${unit.unit_number}, ${dateLabel(day)}, ${meta.label}${period?.conflict ? ", availability conflict" : ""}`} title={`${dateLabel(day)}: ${meta.label}${period?.reason ? ` — ${period.reason}` : ""}`}>
            <span aria-hidden="true">{meta.short}</span>
          </button>
        </td>;
      })}
    </tr>
  </>;
}

export default AvailabilityCalendar;

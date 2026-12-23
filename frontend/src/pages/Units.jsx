import { useEffect, useState } from "react";
import { Plus, Search, Pencil, DoorOpen } from "lucide-react";
import api from "../api/client";
import UnitForm from "../components/UnitForm";
import { useAuth } from "../context/useAuth";

function Units() {
  const { user } = useAuth();

  const [units, setUnits] = useState([]);
  const [properties, setProperties] = useState([]);
  const [search, setSearch] = useState("");
  const [propertyFilter, setPropertyFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");

  const [loading, setLoading] = useState(true);
  const [propertiesReady, setPropertiesReady] = useState(false);
  const [propertyError, setPropertyError] = useState("");
  const [error, setError] = useState("");

  const [showForm, setShowForm] = useState(false);
  const [selectedUnit, setSelectedUnit] = useState(null);

  const [page, setPage] = useState(1);
  const [count, setCount] = useState(0);
  const [reload, setReload] = useState(0);

  const totalPages = Math.max(1, Math.ceil(count / 10));

  const canManage =
    user.is_superuser ||
    user.roles?.includes("Owner") ||
    user.roles?.includes("Property Manager");

  useEffect(() => {
    const controller = new AbortController();

    const fetchProperties = async () => {
      try {
        let currentPage = 1;
        let allProperties = [];
        let hasNext = true;

        while (hasNext) {
          const response = await api.get("properties/", {
            params: {
              page: currentPage,
              page_size: 100,
            },
            signal: controller.signal,
          });

          allProperties.push(...response.data.results);
          hasNext = Boolean(response.data.next);
          currentPage++;
        }

        if (!controller.signal.aborted) {
          setProperties(allProperties);
          setPropertiesReady(true);
        }
      } catch {
        if (!controller.signal.aborted) {
          setPropertyError("Unable to load property options.");
        }
      }
    };

    fetchProperties();

    return () => controller.abort();
  }, []);

  useEffect(() => {
    const controller = new AbortController();

    const fetchUnits = async () => {
      setLoading(true);
      setError("");

      try {
        const response = await api.get("units/", {
          params: {
            search,
            property: propertyFilter,
            status: statusFilter,
            page,
            page_size: 10,
          },
          signal: controller.signal,
        });

        if (!controller.signal.aborted) {
          setUnits(response.data.results);
          setCount(response.data.count);
        }
      } catch (err) {
        if (!controller.signal.aborted) {
          setError(
            err.response?.status === 401
              ? "Your session has expired. Please sign in again."
              : "Unable to load units."
          );
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    };

    const timer = setTimeout(fetchUnits, 300);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [search, propertyFilter, statusFilter, page, reload]);

  const handleAdd = () => {
    setSelectedUnit(null);
    setShowForm(true);
  };

  const handleEdit = (unit) => {
    setSelectedUnit(unit);
    setShowForm(true);
  };

  const handleSaved = () => {
    setShowForm(false);
    setPage(1);
    setReload((previous) => previous + 1);
  };

  return (
    <>
      <div className="page-header">
        <div className="page-heading">
          <h1>Units</h1>
          <p>Manage rental units and availability.</p>
        </div>

        {canManage && (
          <button
            className="primary-button"
            onClick={handleAdd}
            disabled={
              !propertiesReady ||
              !properties.some((p) => p.is_active)
            }
          >
            <Plus size={18} />
            Add Unit
          </button>
        )}
      </div>

      {propertyError && (
        <div className="error" role="alert">
          {propertyError}
        </div>
      )}

      <div className="content-card">
        <div className="unit-filters">
          <div className="search-box">
            <Search size={19} />

            <input
              aria-label="Search units"
              placeholder="Search units..."
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
          </div>

          <select
            aria-label="Filter by property"
            value={propertyFilter}
            onChange={(e) => {
              setPropertyFilter(e.target.value);
              setPage(1);
            }}
          >
            <option value="">All Properties</option>

            {properties.map((property) => (
              <option key={property.id} value={property.id}>
                {property.name}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(1);
            }}
          >
            <option value="">All Statuses</option>
            <option value="available">Available</option>
            <option value="occupied">Occupied</option>
            <option value="maintenance">Maintenance</option>
          </select>
        </div>

        <p className="result-count">{count} units found</p>

        {error ? (
          <div className="error" role="alert">{error}</div>
        ) : loading ? (
          <p>Loading units...</p>
        ) : units.length === 0 ? (
          <div className="empty-state">
            <DoorOpen size={40} />
            <h3>No units found</h3>
            <p>Add a unit or change your filters.</p>
          </div>
        ) : (
          <div className="table-responsive">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Unit</th>
                  <th>Property</th>
                  <th>Type</th>
                  <th>Monthly Rent</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>

              <tbody>
                {units.map((unit) => (
                  <tr key={unit.id}>
                    <td>
                      <strong>{unit.unit_number}</strong>
                      <small>
                        {unit.bedrooms} bed · {unit.bathrooms} bath
                      </small>
                    </td>

                    <td>{unit.property_name}</td>

                    <td className="capitalize">
                      {unit.unit_type}
                    </td>

                    <td>
                      {Number(unit.monthly_rent).toLocaleString(
                        "en-US",
                        {
                          style: "currency",
                          currency: "USD",
                        }
                      )}
                    </td>

                    <td>
                      <span
                        className={`status-badge status-${unit.status}`}
                      >
                        {unit.status}
                      </span>
                    </td>

                    <td>
                      {canManage && (
                        <button
                          className="edit-button"
                          onClick={() => handleEdit(unit)}
                          disabled={!propertiesReady}
                        >
                          <Pencil size={15} />
                          Edit
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="pagination">
          <button
            className="secondary-button"
            disabled={page === 1 || loading}
            onClick={() => setPage(page - 1)}
          >
            Previous
          </button>

          <span>Page {page} of {totalPages}</span>

          <button
            className="secondary-button"
            disabled={page >= totalPages || loading}
            onClick={() => setPage(page + 1)}
          >
            Next
          </button>
        </div>
      </div>

      {showForm && (
        <UnitForm
          unit={selectedUnit}
          properties={properties}
          onClose={() => setShowForm(false)}
          onSaved={handleSaved}
        />
      )}
    </>
  );
}

export default Units;

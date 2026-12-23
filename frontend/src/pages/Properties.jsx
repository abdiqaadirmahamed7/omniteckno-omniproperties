import { useEffect, useState } from "react";
import { Plus, Search, Pencil, Building2 } from "lucide-react";
import api from "../api/client";
import PropertyForm from "../components/PropertyForm";
import { useAuth } from "../context/useAuth";

function Properties() {
  const { user } = useAuth();

  const [properties, setProperties] = useState([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [selectedProperty, setSelectedProperty] = useState(null);
  const [page, setPage] = useState(1);
  const [count, setCount] = useState(0);
  const [reload, setReload] = useState(0);

  const canCreate =
    user.is_superuser || user.roles.includes("Owner");

  const totalPages = Math.max(1, Math.ceil(count / 10));

  useEffect(() => {
    const controller = new AbortController();

    const fetchProperties = async () => {
      setLoading(true);
      setError("");

      try {
        const response = await api.get("properties/", {
          params: {
            search,
            page,
            page_size: 10,
          },
          signal: controller.signal,
        });

        setProperties(response.data.results);
        setCount(response.data.count);
      } catch (err) {
        if (!controller.signal.aborted) {
          setError(
            err.response?.status === 401
              ? "Your session has expired. Please sign in again."
              : "Unable to load properties."
          );
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    };

    const timer = setTimeout(fetchProperties, 300);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [search, page, reload]);

  const handleAdd = () => {
    setSelectedProperty(null);
    setShowForm(true);
  };

  const handleEdit = (property) => {
    setSelectedProperty(property);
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
          <h1>Properties</h1>
          <p>Manage your property portfolio.</p>
        </div>

        {canCreate && (
          <button className="primary-button" onClick={handleAdd}>
            <Plus size={18} />
            Add Property
          </button>
        )}
      </div>

      <div className="content-card">
        <div className="table-toolbar">
          <div className="search-box">
            <Search size={19} />
            <input
              aria-label="Search properties"
              placeholder="Search properties..."
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
          </div>

          <span>{count} properties found</span>
        </div>

        {error ? (
          <div className="error" role="alert">{error}</div>
        ) : loading ? (
          <p>Loading properties...</p>
        ) : properties.length === 0 ? (
          <div className="empty-state">
            <Building2 size={40} />
            <h3>No properties found</h3>
            <p>Add a property or change your search.</p>
          </div>
        ) : (
          <div className="table-responsive">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Property Name</th>
                  <th>City</th>
                  <th>Type</th>
                  <th>Units</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>

              <tbody>
                {properties.map((property) => (
                  <tr key={property.id}>
                    <td>
                      <strong>{property.name}</strong>
                      <small>{property.address}</small>
                    </td>

                    <td>{property.city}</td>

                    <td className="capitalize">
                      {property.property_type}
                    </td>

                    <td>{property.total_units}</td>

                    <td>
                      <span
                        className={`status-badge ${
                          property.is_active
                            ? "status-active"
                            : "status-inactive"
                        }`}
                      >
                        {property.is_active ? "Active" : "Inactive"}
                      </span>
                    </td>

                    <td>
                      <button
                        className="edit-button"
                        onClick={() => handleEdit(property)}
                      >
                        <Pencil size={15} />
                        Edit
                      </button>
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
        <PropertyForm
          property={selectedProperty}
          onClose={() => setShowForm(false)}
          onSaved={handleSaved}
        />
      )}
    </>
  );
}

export default Properties;

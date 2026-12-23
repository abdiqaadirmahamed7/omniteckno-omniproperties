import { useState } from "react";
import { X } from "lucide-react";
import api from "../api/client";

function PropertyForm({ property, onClose, onSaved }) {
  const [form, setForm] = useState({
    name: property?.name || "",
    address: property?.address || "",
    city: property?.city || "",
    property_type: property?.property_type || "residential",
    description: property?.description || "",
    is_active: property?.is_active ?? true,
  });

  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const handleChange = (e) => {
    const { name, value, type, checked } = e.target;

    setForm((previous) => ({
      ...previous,
      [name]: type === "checkbox" ? checked : value,
    }));
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setSaving(true);
    setError("");

    try {
      if (property) {
        await api.patch(`properties/${property.id}/`, form);
      } else {
        await api.post("properties/", form);
      }

      onSaved();
    } catch (err) {
      const data = err.response?.data;

      setError(
        data
          ? JSON.stringify(data)
          : "Unable to save property."
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="modal-overlay">
      <div
        className="modal-card"
        role="dialog"
        aria-modal="true"
        aria-labelledby="property-form-title"
      >
        <div className="modal-header">
          <h2 id="property-form-title">
            {property ? "Edit Property" : "Add Property"}
          </h2>

          <button
            type="button"
            className="icon-button"
            aria-label="Close form"
            onClick={onClose}
            disabled={saving}
          >
            <X size={22} />
          </button>
        </div>

        {error && (
          <div className="error" role="alert">{error}</div>
        )}

        <form onSubmit={handleSubmit}>
          <label htmlFor="property-name">Property Name</label>
          <input
            id="property-name"
            name="name"
            value={form.name}
            onChange={handleChange}
            maxLength={150}
            required
          />

          <label htmlFor="property-address">Address</label>
          <input
            id="property-address"
            name="address"
            value={form.address}
            onChange={handleChange}
            maxLength={255}
            required
          />

          <div className="form-grid">
            <div>
              <label htmlFor="property-city">City</label>
              <input
                id="property-city"
                name="city"
                value={form.city}
                onChange={handleChange}
                maxLength={100}
                required
              />
            </div>

            <div>
              <label htmlFor="property-type">Property Type</label>
              <select
                id="property-type"
                name="property_type"
                value={form.property_type}
                onChange={handleChange}
              >
                <option value="residential">Residential</option>
                <option value="commercial">Commercial</option>
                <option value="mixed">Mixed Use</option>
              </select>
            </div>
          </div>

          <label htmlFor="property-description">Description</label>
          <textarea
            id="property-description"
            name="description"
            value={form.description}
            onChange={handleChange}
            rows={4}
          />

          <label className="checkbox-label">
            <input
              type="checkbox"
              name="is_active"
              checked={form.is_active}
              onChange={handleChange}
            />
            Active Property
          </label>

          <div className="modal-actions">
            <button
              type="button"
              className="secondary-button"
              onClick={onClose}
              disabled={saving}
            >
              Cancel
            </button>

            <button type="submit" disabled={saving}>
              {saving ? "Saving..." : "Save Property"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

export default PropertyForm;
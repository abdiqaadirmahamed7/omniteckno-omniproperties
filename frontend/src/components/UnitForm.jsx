import { useState } from "react";
import { X } from "lucide-react";
import api from "../api/client";

function UnitForm({ unit, properties, onClose, onSaved }) {
  const [form, setForm] = useState({
    property: unit?.property || "",
    unit_number: unit?.unit_number || "",
    unit_type: unit?.unit_type || "apartment",
    bedrooms: unit?.bedrooms ?? 0,
    bathrooms: unit?.bathrooms ?? 0,
    monthly_rent: unit?.monthly_rent || "",
    status: unit?.status || "available",
    description: unit?.description || "",
  });

  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const handleChange = (e) => {
    const { name, value } = e.target;

    setForm((previous) => ({
      ...previous,
      [name]: value,
    }));
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setSaving(true);
    setError("");

    const payload = {
      ...form,
      property: Number(form.property),
      bedrooms: Number(form.bedrooms),
      bathrooms: Number(form.bathrooms),
    };

    try {
      if (unit) {
        delete payload.property;
        await api.patch(`units/${unit.id}/`, payload);
      } else {
        await api.post("units/", payload);
      }

      onSaved();
    } catch (err) {
      setError(
        err.response?.data
          ? JSON.stringify(err.response.data)
          : "Unable to save unit."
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
        aria-labelledby="unit-form-title"
      >
        <div className="modal-header">
          <h2 id="unit-form-title">
            {unit ? "Edit Unit" : "Add Unit"}
          </h2>

          <button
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
          <label htmlFor="unit-property">Property</label>

          <select
            id="unit-property"
            name="property"
            value={form.property}
            onChange={handleChange}
            disabled={!!unit}
            required
          >
            <option value="">Select a property</option>

            {properties
              .filter((p) => p.is_active || p.id === unit?.property)
              .map((property) => (
                <option key={property.id} value={property.id}>
                  {property.name}
                </option>
              ))}
          </select>

          <div className="form-grid">
            <div>
              <label htmlFor="unit-number">Unit Number</label>
              <input
                id="unit-number"
                name="unit_number"
                value={form.unit_number}
                onChange={handleChange}
                placeholder="A102"
                maxLength={50}
                required
              />
            </div>

            <div>
              <label htmlFor="unit-type">Unit Type</label>
              <select
                id="unit-type"
                name="unit_type"
                value={form.unit_type}
                onChange={handleChange}
              >
                <option value="apartment">Apartment</option>
                <option value="office">Office</option>
                <option value="shop">Shop</option>
                <option value="room">Room</option>
                <option value="house">House</option>
              </select>
            </div>
          </div>

          <div className="form-grid">
            <div>
              <label htmlFor="bedrooms">Bedrooms</label>
              <input
                id="bedrooms"
                type="number"
                name="bedrooms"
                min="0"
                value={form.bedrooms}
                onChange={handleChange}
                required
              />
            </div>

            <div>
              <label htmlFor="bathrooms">Bathrooms</label>
              <input
                id="bathrooms"
                type="number"
                name="bathrooms"
                min="0"
                value={form.bathrooms}
                onChange={handleChange}
                required
              />
            </div>
          </div>

          <div className="form-grid">
            <div>
              <label htmlFor="monthly-rent">Monthly Rent ($)</label>
              <input
                id="monthly-rent"
                type="number"
                name="monthly_rent"
                min="0.01"
                step="0.01"
                value={form.monthly_rent}
                onChange={handleChange}
                required
              />
            </div>

            <div>
              <label htmlFor="unit-status">Status</label>
              <select
                id="unit-status"
                name="status"
                value={form.status}
                onChange={handleChange}
              >
                <option value="available">Available</option>
                <option value="occupied">Occupied</option>
                <option value="maintenance">Maintenance</option>
              </select>
            </div>
          </div>

          <label htmlFor="unit-description">Description</label>
          <textarea
            id="unit-description"
            name="description"
            rows={3}
            value={form.description}
            onChange={handleChange}
          />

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
              {saving ? "Saving..." : "Save Unit"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

export default UnitForm;
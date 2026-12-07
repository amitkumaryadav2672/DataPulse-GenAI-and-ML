import { Monitor, Moon, SlidersHorizontal, Sun } from "lucide-react";

const THEME_OPTIONS = [
  { id: "light", label: "Light", Icon: Sun },
  { id: "dark", label: "Dark", Icon: Moon },
  { id: "system", label: "System", Icon: Monitor },
];

export function PreferencesCard({ prefs, prefNotice, onPreferenceChange }) {
  return (
    <section className="card settings-card" aria-labelledby="preferences-heading">
      <div className="card-header-row">
        <div className="card-heading-group">
          <SlidersHorizontal size={18} className="section-icon" aria-hidden="true" />
          <h3 id="preferences-heading" className="card-title" style={{ margin: 0 }}>
            Preferences
          </h3>
        </div>
      </div>

      <div className="form-group">
        <span className="form-label">Appearance</span>
        <div className="theme-selector" role="group" aria-label="Theme preference">
          {THEME_OPTIONS.map(({ id, label, Icon }) => (
            <button
              key={id}
              type="button"
              className={`theme-option${prefs.theme === id ? " active" : ""}`}
              aria-pressed={prefs.theme === id}
              onClick={() => onPreferenceChange({ theme: id })}
            >
              <Icon size={15} aria-hidden="true" />
              <span>{label}</span>
            </button>
          ))}
        </div>
      </div>

      <div className="form-group">
        <label className="form-label" htmlFor="pref-date-format">
          Date &amp; Time Format
        </label>
        <select
          id="pref-date-format"
          className="form-input"
          value={prefs.dateFormat}
          onChange={(e) => onPreferenceChange({ dateFormat: e.target.value })}
        >
          <option value="medium">Standard (e.g., Dec 7, 2026, 07:38 PM)</option>
          <option value="locale">Browser Locale Default</option>
          <option value="iso">ISO 8601 (YYYY-MM-DD HH:mm UTC)</option>
        </select>
      </div>

      {prefNotice && (
        <p className="field-hint" role="status" style={{ color: "var(--success)" }}>
          {prefNotice}
        </p>
      )}
      <p className="field-hint">
        Display preferences persist in this browser. Notification channels are not enabled on this server.
      </p>
    </section>
  );
}

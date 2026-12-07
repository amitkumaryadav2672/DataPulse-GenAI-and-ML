import { Calendar, Edit3, Mail } from "lucide-react";

export function ProfileOverviewCard({
  user,
  initials,
  formattedCreatedAt,
  onEdit,
  usageSummary = null,
}) {
  return (
    <>
      <section className="card profile-hero" aria-label="Profile overview">
      <div className="profile-hero-main">
        <div className="profile-avatar" aria-hidden="true">
          {initials}
        </div>
        <div className="profile-hero-info">
          <div className="profile-hero-name-row">
            <h3 className="profile-hero-name">{user.full_name}</h3>
            <span
              className={`status-pill ${
                user.is_active ? "status-pill-active" : "status-pill-inactive"
              }`}
            >
              {user.is_active ? "Active" : "Inactive"}
            </span>
          </div>
          <div className="profile-hero-meta">
            <span className="meta-item">
              <Mail size={15} aria-hidden="true" />
              {user.email}
            </span>
            <span className="meta-item">
              <Calendar size={15} aria-hidden="true" />
              Member since {formattedCreatedAt}
            </span>
          </div>
        </div>
      </div>
      <div className="profile-hero-actions">
        <button type="button" className="btn btn-primary" onClick={onEdit}>
          <Edit3 size={16} aria-hidden="true" />
          Edit Profile
        </button>
      </div>
    </section>

      {usageSummary && (
        <section className="stats-grid" aria-label="Workspace usage statistics">
          <div className="stat-card">
            <div className="stat-label">Datasets</div>
            <div className="stat-value">{usageSummary.total_datasets ?? 0}</div>
          </div>
          <div className="stat-card">
            <div className="stat-label">ML Runs</div>
            <div className="stat-value">{usageSummary.total_ml_runs ?? 0}</div>
          </div>
          <div className="stat-card">
            <div className="stat-label">Forecasts</div>
            <div className="stat-value">{usageSummary.total_forecasts ?? 0}</div>
          </div>
          <div className="stat-card">
            <div className="stat-label">Reports</div>
            <div className="stat-value">{usageSummary.total_reports ?? 0}</div>
          </div>
        </section>
      )}
    </>
  );
}

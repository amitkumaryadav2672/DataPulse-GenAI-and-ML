import { Check, Copy, Edit3, Lock, User as UserIcon } from "lucide-react";
import { ErrorBanner, SuccessBanner } from "../common/Feedback";

export function PersonalInfoCard({
  user,
  formattedCreatedAt,
  editingProfile,
  fullNameInput,
  fullNameInputRef,
  profileSaving,
  profileError,
  profileSuccess,
  copiedId,
  onStartEdit,
  onCancelEdit,
  onFullNameChange,
  onSubmit,
  onCopyUserId,
}) {
  return (
    <section className="card settings-card" aria-labelledby="personal-info-heading">
      <div className="card-header-row">
        <div className="card-heading-group">
          <UserIcon size={18} className="section-icon" aria-hidden="true" />
          <h3 id="personal-info-heading" className="card-title" style={{ margin: 0 }}>
            Personal Information
          </h3>
        </div>
        {!editingProfile && (
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={onStartEdit}
          >
            <Edit3 size={14} aria-hidden="true" />
            Edit
          </button>
        )}
      </div>

      <ErrorBanner message={profileError} />
      <SuccessBanner message={profileSuccess} />

      {editingProfile ? (
        <form onSubmit={onSubmit} noValidate>
          <div className="form-group">
            <label className="form-label" htmlFor="profile-full-name">
              Full Name
            </label>
            <input
              id="profile-full-name"
              ref={fullNameInputRef}
              type="text"
              className="form-input"
              value={fullNameInput}
              onChange={(e) => onFullNameChange(e.target.value)}
              minLength={2}
              maxLength={120}
              required
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="profile-email-readonly">
              Email Address
            </label>
            <input
              id="profile-email-readonly"
              type="email"
              className="form-input form-input-readonly"
              value={user.email}
              disabled
              readOnly
            />
            <p className="field-hint">
              Email changes require email verification and are currently locked.
            </p>
          </div>
          <div className="button-row">
            <button
              type="submit"
              className="btn btn-primary"
              disabled={profileSaving}
            >
              {profileSaving ? "Saving..." : "Save Changes"}
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={onCancelEdit}
              disabled={profileSaving}
            >
              Cancel
            </button>
          </div>
        </form>
      ) : (
        <dl className="info-list">
          <div className="info-row">
            <dt>Full Name</dt>
            <dd>{user.full_name}</dd>
          </div>
          <div className="info-row">
            <dt>Email Address</dt>
            <dd className="info-dd-col">
              <span>{user.email}</span>
              <span className="field-hint">
                <Lock size={12} aria-hidden="true" /> Email changes require verification
              </span>
            </dd>
          </div>
          <div className="info-row">
            <dt>User ID</dt>
            <dd className="info-dd-inline">
              <code className="mono-id">{user.id}</code>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={onCopyUserId}
                aria-label="Copy User ID"
              >
                {copiedId ? (
                  <>
                    <Check size={14} aria-hidden="true" /> Copied
                  </>
                ) : (
                  <>
                    <Copy size={14} aria-hidden="true" /> Copy
                  </>
                )}
              </button>
            </dd>
          </div>
          <div className="info-row">
            <dt>Account Created</dt>
            <dd>{formattedCreatedAt}</dd>
          </div>
          <div className="info-row">
            <dt>Account Status</dt>
            <dd>
              <span
                className={`status-pill ${
                  user.is_active ? "status-pill-active" : "status-pill-inactive"
                }`}
              >
                {user.is_active ? "Active" : "Inactive"}
              </span>
            </dd>
          </div>
        </dl>
      )}
    </section>
  );
}

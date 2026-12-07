import { KeyRound, LogOut, ShieldCheck } from "lucide-react";
import { ErrorBanner, SuccessBanner } from "../common/Feedback";

export function SecuritySettingsCard({
  currentPassword,
  newPassword,
  confirmPassword,
  passwordSaving,
  passwordError,
  passwordSuccess,
  onCurrentPasswordChange,
  onNewPasswordChange,
  onConfirmPasswordChange,
  onPasswordSubmit,
  onSignOut,
  onOpenRevokeModal,
}) {
  return (
    <section className="card settings-card" aria-labelledby="security-heading">
      <div className="card-header-row">
        <div className="card-heading-group">
          <ShieldCheck size={18} className="section-icon" aria-hidden="true" />
          <h3 id="security-heading" className="card-title" style={{ margin: 0 }}>
            Security Settings
          </h3>
        </div>
      </div>

      <ErrorBanner message={passwordError} />
      <SuccessBanner message={passwordSuccess} />

      <form onSubmit={onPasswordSubmit} noValidate>
        <div className="form-group">
          <label className="form-label" htmlFor="current-password">
            Current Password
          </label>
          <input
            id="current-password"
            type="password"
            className="form-input"
            autoComplete="current-password"
            value={currentPassword}
            onChange={(e) => onCurrentPasswordChange(e.target.value)}
            required
          />
        </div>
        <div className="form-group">
          <label className="form-label" htmlFor="new-password">
            New Password
          </label>
          <input
            id="new-password"
            type="password"
            className="form-input"
            autoComplete="new-password"
            value={newPassword}
            onChange={(e) => onNewPasswordChange(e.target.value)}
            minLength={8}
            required
          />
          <p className="field-hint">
            Minimum 8 characters with at least one letter and one digit.
          </p>
        </div>
        <div className="form-group">
          <label className="form-label" htmlFor="confirm-password">
            Confirm New Password
          </label>
          <input
            id="confirm-password"
            type="password"
            className="form-input"
            autoComplete="new-password"
            value={confirmPassword}
            onChange={(e) => onConfirmPasswordChange(e.target.value)}
            minLength={8}
            required
          />
        </div>
        <button
          type="submit"
          className="btn btn-primary"
          disabled={passwordSaving}
        >
          <KeyRound size={16} aria-hidden="true" />
          {passwordSaving ? "Updating Password..." : "Update Password"}
        </button>
      </form>

      <hr className="section-divider" />

      <div className="session-block">
        <h4 className="subsection-title">Sessions &amp; Sign Out</h4>
        <p className="field-hint" style={{ marginBottom: 12 }}>
          DataPulse uses stateless Bearer JWT tokens with server-side version revocation.
          Individual device sessions are not listed, and revoking sessions signs out all active browsers and tokens.
        </p>
        <div className="button-row">
          <button type="button" className="btn btn-secondary" onClick={onSignOut}>
            <LogOut size={16} aria-hidden="true" />
            Sign Out
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={onOpenRevokeModal}
          >
            Revoke All Active Sessions
          </button>
        </div>
      </div>
    </section>
  );
}

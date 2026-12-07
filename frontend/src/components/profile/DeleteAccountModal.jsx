import { ErrorBanner } from "../common/Feedback";

export function DeleteAccountModal({
  open,
  confirmText,
  password,
  error,
  deleting,
  onConfirmTextChange,
  onPasswordChange,
  onSubmit,
  onCancel,
}) {
  if (!open) return null;

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="delete-account-modal-title"
    >
      <div className="modal-box">
        <h3 id="delete-account-modal-title" style={{ margin: "0 0 8px" }}>
          Permanently Delete Account
        </h3>
        <p style={{ margin: "0 0 14px", color: "var(--text-muted)", fontSize: "0.9rem" }}>
          This will permanently remove your user record and all owned datasets, cleaned versions,
          trained model artifacts, forecasts, analytics queries, and reports.
        </p>

        <ErrorBanner message={error} />

        <form onSubmit={onSubmit} noValidate>
          <div className="form-group">
            <label className="form-label" htmlFor="delete-confirm-text">
              Type <strong>DELETE</strong> to confirm
            </label>
            <input
              id="delete-confirm-text"
              type="text"
              className="form-input"
              value={confirmText}
              onChange={(e) => onConfirmTextChange(e.target.value)}
              placeholder="DELETE"
              required
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="delete-current-password">
              Current Password
            </label>
            <input
              id="delete-current-password"
              type="password"
              className="form-input"
              autoComplete="current-password"
              value={password}
              onChange={(e) => onPasswordChange(e.target.value)}
              required
            />
          </div>
          <div style={{ display: "flex", justifyContent: "flex-end", gap: 10 }}>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={onCancel}
              disabled={deleting}
            >
              Cancel
            </button>
            <button type="submit" className="btn btn-danger" disabled={deleting}>
              {deleting ? "Deleting..." : "Permanently Delete"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

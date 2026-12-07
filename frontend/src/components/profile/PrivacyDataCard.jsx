import { AlertTriangle, Database, Download, Trash2 } from "lucide-react";
import { ErrorBanner, SuccessBanner } from "../common/Feedback";

export function PrivacyDataCard({
  exporting,
  privacyError,
  privacySuccess,
  onExportAccount,
  onOpenDeleteModal,
}) {
  return (
    <section className="card settings-card" aria-labelledby="privacy-heading">
      <div className="card-header-row">
        <div className="card-heading-group">
          <Database size={18} className="section-icon" aria-hidden="true" />
          <h3 id="privacy-heading" className="card-title" style={{ margin: 0 }}>
            Data &amp; Privacy
          </h3>
        </div>
      </div>

      <ErrorBanner message={privacyError} />
      <SuccessBanner message={privacySuccess} />

      <div className="privacy-block">
        <h4 className="subsection-title">Data Ownership &amp; Retention</h4>
        <p className="field-hint" style={{ marginBottom: 14 }}>
          Uploaded datasets, cleaned dataset versions, trained ML models, forecasts, analytics queries,
          and generated reports are isolated to your account and retained until you delete individual assets or your account.
        </p>
        <button
          type="button"
          className="btn btn-secondary"
          onClick={onExportAccount}
          disabled={exporting}
        >
          <Download size={16} aria-hidden="true" />
          {exporting ? "Exporting PDF..." : "Export Account Data (PDF)"}
        </button>
      </div>

      <hr className="section-divider" />

      <div className="danger-zone">
        <div className="danger-zone-header">
          <AlertTriangle size={17} aria-hidden="true" />
          <h4 className="subsection-title" style={{ margin: 0 }}>
            Delete Account
          </h4>
        </div>
        <p className="field-hint" style={{ margin: "8px 0 14px" }}>
          Permanently deletes your profile along with all datasets, cleaned versions, trained ML artifacts,
          forecasts, NL analytics queries, reports, and stored files. This action cannot be undone.
        </p>
        <button type="button" className="btn btn-danger" onClick={onOpenDeleteModal}>
          <Trash2 size={16} aria-hidden="true" />
          Delete Account
        </button>
      </div>
    </section>
  );
}

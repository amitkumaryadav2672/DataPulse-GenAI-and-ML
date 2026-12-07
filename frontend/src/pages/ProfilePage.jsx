import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiDownload, apiRequest } from "../api/client";
import {
  ConfirmModal,
  EmptyState,
  LoadingSpinner,
} from "../components/common/Feedback";
import { DeleteAccountModal } from "../components/profile/DeleteAccountModal";
import { PersonalInfoCard } from "../components/profile/PersonalInfoCard";
import { PreferencesCard } from "../components/profile/PreferencesCard";
import { PrivacyDataCard } from "../components/profile/PrivacyDataCard";
import { ProfileOverviewCard } from "../components/profile/ProfileOverviewCard";
import { SecuritySettingsCard } from "../components/profile/SecuritySettingsCard";
import { useAuth } from "../context/AuthContext";
import {
  formatUserDate,
  getInitials,
  getPreferences,
  savePreferences,
  validatePasswordStrength,
} from "../utils/preferences";

export function ProfilePage() {
  const { user, loading, logout, applySession, updateUser, clearSession, refreshUser } =
    useAuth();
  const navigate = useNavigate();
  const fullNameInputRef = useRef(null);

  const [editingProfile, setEditingProfile] = useState(false);
  const [fullNameInput, setFullNameInput] = useState("");
  const [profileSaving, setProfileSaving] = useState(false);
  const [profileError, setProfileError] = useState("");
  const [profileSuccess, setProfileSuccess] = useState("");
  const [copiedId, setCopiedId] = useState(false);

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [passwordSaving, setPasswordSaving] = useState(false);
  const [passwordError, setPasswordError] = useState("");
  const [passwordSuccess, setPasswordSuccess] = useState("");

  const [revokeModalOpen, setRevokeModalOpen] = useState(false);
  const [revokingSessions, setRevokingSessions] = useState(false);

  const [prefs, setPrefs] = useState(() => getPreferences());
  const [prefNotice, setPrefNotice] = useState("");

  const [exporting, setExporting] = useState(false);
  const [privacyError, setPrivacyError] = useState("");
  const [privacySuccess, setPrivacySuccess] = useState("");

  const [deleteModalOpen, setDeleteModalOpen] = useState(false);
  const [deletePassword, setDeletePassword] = useState("");
  const [deleteConfirmText, setDeleteConfirmText] = useState("");
  const [deleteError, setDeleteError] = useState("");
  const [deletingAccount, setDeletingAccount] = useState(false);

  useEffect(() => {
    if (user?.full_name) {
      setFullNameInput(user.full_name);
    }
  }, [user?.full_name]);

  const [usageSummary, setUsageSummary] = useState(null);
  useEffect(() => {
    let active = true;
    apiRequest("/evaluations/results")
      .then((res) => {
        if (active) setUsageSummary(res?.summary || null);
      })
      .catch(() => {
        if (active) setUsageSummary(null);
      });
    return () => {
      active = false;
    };
  }, []);

  if (loading) {
    return <LoadingSpinner label="Loading account settings..." />;
  }

  if (!user) {
    return (
      <div className="card">
        <EmptyState
          title="No active account session"
          description="Sign in to view and manage your DataPulse account settings."
          action={
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => navigate("/login")}
            >
              Go to Sign In
            </button>
          }
        />
      </div>
    );
  }

  const startEditingProfile = () => {
    setProfileError("");
    setProfileSuccess("");
    setFullNameInput(user.full_name || "");
    setEditingProfile(true);
    setTimeout(() => {
      fullNameInputRef.current?.focus();
    }, 0);
  };

  const handleCopyUserId = async () => {
    try {
      if (navigator?.clipboard?.writeText) {
        await navigator.clipboard.writeText(user.id);
        setCopiedId(true);
        setTimeout(() => setCopiedId(false), 1800);
      }
    } catch {
      // Clipboard API unavailable in restricted contexts
    }
  };

  const handleProfileSubmit = async (e) => {
    e.preventDefault();
    setProfileError("");
    setProfileSuccess("");

    const trimmed = fullNameInput.trim();
    if (trimmed.length < 2) {
      setProfileError("Full name must be at least 2 characters.");
      return;
    }

    setProfileSaving(true);
    try {
      const updated = await apiRequest("/auth/me", {
        method: "PATCH",
        body: { full_name: trimmed },
      });
      updateUser(updated);
      try {
        await refreshUser();
      } catch {
        // Updated user object already applied to state
      }
      setEditingProfile(false);
      setProfileSuccess("Profile details updated.");
    } catch (err) {
      setProfileError(err.message || "Failed to update profile.");
    } finally {
      setProfileSaving(false);
    }
  };

  const handlePasswordSubmit = async (e) => {
    e.preventDefault();
    setPasswordError("");
    setPasswordSuccess("");

    if (!currentPassword) {
      setPasswordError("Please enter your current password.");
      return;
    }
    const pwError = validatePasswordStrength(newPassword);
    if (pwError) {
      setPasswordError(pwError);
      return;
    }
    if (newPassword !== confirmPassword) {
      setPasswordError("New password and confirmation do not match.");
      return;
    }
    if (currentPassword === newPassword) {
      setPasswordError("New password must be different from your current password.");
      return;
    }

    setPasswordSaving(true);
    try {
      const authData = await apiRequest("/auth/change-password", {
        method: "POST",
        body: {
          current_password: currentPassword,
          new_password: newPassword,
        },
      });
      applySession(authData);
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setPasswordSuccess("Password updated and all previous sessions invalidated.");
    } catch (err) {
      setPasswordError(err.message || "Unable to update password.");
    } finally {
      setPasswordSaving(false);
    }
  };

  const handleSignOut = async () => {
    await logout();
    navigate("/login");
  };

  const handleRevokeAllSessions = async () => {
    setRevokingSessions(true);
    try {
      await logout();
      navigate("/login");
    } finally {
      setRevokingSessions(false);
      setRevokeModalOpen(false);
    }
  };

  const handlePreferenceChange = (patch) => {
    const saved = savePreferences({ ...prefs, ...patch });
    setPrefs(saved);
    setPrefNotice("Preferences saved in this browser.");
  };

  const handleExportAccount = async () => {
    setPrivacyError("");
    setPrivacySuccess("");
    setExporting(true);
    try {
      await apiDownload("/auth/me/export?format=pdf", "datapulse-account-export.pdf");
      setPrivacySuccess("Account data PDF export downloaded.");
    } catch (err) {
      setPrivacyError(err.message || "Failed to export account data.");
    } finally {
      setExporting(false);
    }
  };

  const openDeleteModal = () => {
    setDeletePassword("");
    setDeleteConfirmText("");
    setDeleteError("");
    setDeleteModalOpen(true);
  };

  const handleDeleteAccount = async (e) => {
    e.preventDefault();
    setDeleteError("");

    if (deleteConfirmText.trim() !== "DELETE") {
      setDeleteError("Type DELETE exactly to confirm permanent deletion.");
      return;
    }
    if (!deletePassword) {
      setDeleteError("Enter your current password to verify your identity.");
      return;
    }

    setDeletingAccount(true);
    try {
      await apiRequest("/auth/me", {
        method: "DELETE",
        body: {
          current_password: deletePassword,
          confirmation: "DELETE",
        },
      });
      setDeleteModalOpen(false);
      clearSession();
      navigate("/login", { replace: true });
    } catch (err) {
      setDeleteError(err.message || "Account deletion failed.");
    } finally {
      setDeletingAccount(false);
    }
  };

  const initials = getInitials(user.full_name, user.email);
  const formattedCreatedAt = formatUserDate(user.created_at, prefs.dateFormat);

  return (
    <div className="settings-page">
      <div className="settings-header">
        <div>
          <h2 className="settings-title">Account Settings</h2>
          <p className="settings-subtitle">
            Manage your personal information, security credentials, workspace preferences, and account data.
          </p>
        </div>
      </div>

      <ProfileOverviewCard
        user={user}
        initials={initials}
        formattedCreatedAt={formattedCreatedAt}
        onEdit={startEditingProfile}
        usageSummary={usageSummary}
      />

      <div className="settings-grid">
        <PersonalInfoCard
          user={user}
          formattedCreatedAt={formattedCreatedAt}
          editingProfile={editingProfile}
          fullNameInput={fullNameInput}
          fullNameInputRef={fullNameInputRef}
          profileSaving={profileSaving}
          profileError={profileError}
          profileSuccess={profileSuccess}
          copiedId={copiedId}
          onStartEdit={startEditingProfile}
          onCancelEdit={() => {
            setEditingProfile(false);
            setProfileError("");
            setFullNameInput(user.full_name || "");
          }}
          onFullNameChange={setFullNameInput}
          onSubmit={handleProfileSubmit}
          onCopyUserId={handleCopyUserId}
        />

        <SecuritySettingsCard
          currentPassword={currentPassword}
          newPassword={newPassword}
          confirmPassword={confirmPassword}
          passwordSaving={passwordSaving}
          passwordError={passwordError}
          passwordSuccess={passwordSuccess}
          onCurrentPasswordChange={setCurrentPassword}
          onNewPasswordChange={setNewPassword}
          onConfirmPasswordChange={setConfirmPassword}
          onPasswordSubmit={handlePasswordSubmit}
          onSignOut={handleSignOut}
          onOpenRevokeModal={() => setRevokeModalOpen(true)}
        />

        <PreferencesCard
          prefs={prefs}
          prefNotice={prefNotice}
          onPreferenceChange={handlePreferenceChange}
        />

        <PrivacyDataCard
          exporting={exporting}
          privacyError={privacyError}
          privacySuccess={privacySuccess}
          onExportAccount={handleExportAccount}
          onOpenDeleteModal={openDeleteModal}
        />
      </div>

      <ConfirmModal
        open={revokeModalOpen}
        title="Revoke All Active Sessions"
        message="This increments your server-side token version, invalidating all active JWT sessions across all browsers and devices (including this one)."
        confirmLabel="Revoke All Sessions"
        confirmVariant="btn-primary"
        loading={revokingSessions}
        onConfirm={handleRevokeAllSessions}
        onCancel={() => setRevokeModalOpen(false)}
      />

      <DeleteAccountModal
        open={deleteModalOpen}
        confirmText={deleteConfirmText}
        password={deletePassword}
        error={deleteError}
        deleting={deletingAccount}
        onConfirmTextChange={setDeleteConfirmText}
        onPasswordChange={setDeletePassword}
        onSubmit={handleDeleteAccount}
        onCancel={() => setDeleteModalOpen(false)}
      />
    </div>
  );
}

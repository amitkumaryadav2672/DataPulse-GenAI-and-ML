const PREFERENCES_KEY = "datapulse_preferences";

export const DEFAULT_PREFERENCES = {
  theme: "light",
  dateFormat: "medium",
};

const VALID_THEMES = new Set(["light", "dark", "system"]);
const VALID_DATE_FORMATS = new Set(["medium", "locale", "iso"]);

export function getPreferences() {
  try {
    const raw = localStorage.getItem(PREFERENCES_KEY);
    if (!raw) return { ...DEFAULT_PREFERENCES };
    const parsed = JSON.parse(raw);
    return {
      theme: VALID_THEMES.has(parsed?.theme) ? parsed.theme : DEFAULT_PREFERENCES.theme,
      dateFormat: VALID_DATE_FORMATS.has(parsed?.dateFormat)
        ? parsed.dateFormat
        : DEFAULT_PREFERENCES.dateFormat,
    };
  } catch {
    return { ...DEFAULT_PREFERENCES };
  }
}

export function resolveTheme(theme) {
  if (theme === "dark" || theme === "light") return theme;
  if (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-color-scheme: dark)").matches
  ) {
    return "dark";
  }
  return "light";
}

export function applyThemePreference(theme) {
  if (typeof document === "undefined") return;
  document.documentElement.dataset.theme = resolveTheme(theme);
}

export function savePreferences(nextPrefs) {
  const merged = {
    theme: VALID_THEMES.has(nextPrefs?.theme)
      ? nextPrefs.theme
      : DEFAULT_PREFERENCES.theme,
    dateFormat: VALID_DATE_FORMATS.has(nextPrefs?.dateFormat)
      ? nextPrefs.dateFormat
      : DEFAULT_PREFERENCES.dateFormat,
  };
  localStorage.setItem(PREFERENCES_KEY, JSON.stringify(merged));
  applyThemePreference(merged.theme);
  return merged;
}

export function formatUserDate(isoString, dateFormat = "medium") {
  if (!isoString) return "Unavailable";
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return "Unavailable";

  if (dateFormat === "iso") {
    return date.toISOString().slice(0, 16).replace("T", " ") + " UTC";
  }
  if (dateFormat === "locale") {
    return date.toLocaleString();
  }
  return new Intl.DateTimeFormat(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

export function getInitials(fullName, email = "") {
  const cleaned = (fullName || "").trim();
  if (cleaned) {
    const parts = cleaned.split(/\s+/).filter(Boolean);
    if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
    return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
  }
  return email ? email[0].toUpperCase() : "DP";
}

export function validatePasswordStrength(password) {
  if (
    !password ||
    password.length < 8 ||
    !/[A-Za-z]/.test(password) ||
    !/\d/.test(password)
  ) {
    return "Password must be at least 8 characters and include a letter and a digit.";
  }
  return "";
}

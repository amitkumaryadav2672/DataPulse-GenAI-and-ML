export function normalizeApiBaseUrl(rawUrl) {
  const trimmed = String(rawUrl || "").trim().replace(/\/+$/, "");
  if (!trimmed) {
    return "http://localhost:8000/api/v1";
  }
  return trimmed.endsWith("/api/v1") ? trimmed : `${trimmed}/api/v1`;
}

const API_BASE_URL = normalizeApiBaseUrl(import.meta.env.VITE_API_BASE_URL);

const TOKEN_STORAGE_KEY = "datapulse_access_token";

export function getStoredToken() {
  return localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token) {
  if (token) {
    localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

export class ApiError extends Error {
  constructor(message, status, details = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.details = details;
  }
}

function formatErrorDetail(detail) {
  if (!detail) return "Request failed. Please try again.";
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) => item?.msg || JSON.stringify(item))
      .join(" ");
  }
  return String(detail);
}

async function performFetch(path, init) {
  try {
    return await fetch(`${API_BASE_URL}${path}`, init);
  } catch (err) {
    throw new ApiError(
      `Unable to reach the backend server at ${API_BASE_URL}. Please ensure the API server is running.`,
      0,
      err
    );
  }
}

export async function apiRequest(path, options = {}) {
  const { method = "GET", body, isFormData = false, token } = options;
  const authToken = token ?? getStoredToken();

  const headers = {};
  if (!isFormData && body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  if (authToken) {
    headers["Authorization"] = `Bearer ${authToken}`;
  }

  const response = await performFetch(path, {
    method,
    headers,
    body: isFormData
      ? body
      : body !== undefined
      ? JSON.stringify(body)
      : undefined,
  });

  const contentType = response.headers.get("content-type") || "";
  const isJson = contentType.includes("application/json");
  const data = isJson ? await response.json() : null;

  if (!response.ok) {
    const message = formatErrorDetail(data?.detail) || response.statusText;
    throw new ApiError(message, response.status, data);
  }

  return data;
}

export async function apiDownload(path, filename) {
  const authToken = getStoredToken();
  const headers = {};
  if (authToken) {
    headers["Authorization"] = `Bearer ${authToken}`;
  }

  const response = await performFetch(path, { headers });
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const errJson = await response.json();
      detail = formatErrorDetail(errJson?.detail) || detail;
    } catch {
      // Ignore parse error on non-JSON download failures
    }
    throw new ApiError(detail, response.status);
  }

  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export async function apiFetchText(path) {
  const authToken = getStoredToken();
  const headers = {};
  if (authToken) {
    headers["Authorization"] = `Bearer ${authToken}`;
  }
  const response = await performFetch(path, { headers });
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const errJson = await response.json();
      detail = formatErrorDetail(errJson?.detail) || detail;
    } catch {
      // Ignore parse error
    }
    throw new ApiError(detail, response.status);
  }
  return await response.text();
}

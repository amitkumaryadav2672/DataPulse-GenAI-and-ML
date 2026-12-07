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

function buildUnreachableError(cause = null) {
  return new ApiError(
    `Unable to reach the backend server at ${API_BASE_URL}. If running on Render Free Tier, the server may be waking up or restarting (~30s)—please wait a moment and try again.`,
    0,
    cause
  );
}

async function performFetch(path, init) {
  const method = String(init?.method || "GET").toUpperCase();
  try {
    return await fetch(`${API_BASE_URL}${path}`, init);
  } catch (err) {
    if (method === "GET") {
      await new Promise((resolve) => setTimeout(resolve, 1200));
      try {
        return await fetch(`${API_BASE_URL}${path}`, init);
      } catch (retryErr) {
        throw buildUnreachableError(retryErr);
      }
    }
    throw buildUnreachableError(err);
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

export function apiUpload(path, formData, { onProgress, signal } = {}) {
  const authToken = getStoredToken();

  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    let settled = false;

    const cleanup = () => {
      if (signal && onAbort) {
        signal.removeEventListener("abort", onAbort);
      }
    };

    const fail = (err) => {
      if (settled) return;
      settled = true;
      cleanup();
      reject(err);
    };

    const onAbort = () => {
      xhr.abort();
      const abortErr = new ApiError("Upload cancelled.", 0, { aborted: true });
      abortErr.isAborted = true;
      fail(abortErr);
    };

    if (signal) {
      if (signal.aborted) {
        const abortErr = new ApiError("Upload cancelled.", 0, { aborted: true });
        abortErr.isAborted = true;
        reject(abortErr);
        return;
      }
      signal.addEventListener("abort", onAbort, { once: true });
    }

    xhr.open("POST", `${API_BASE_URL}${path}`);
    if (authToken) {
      xhr.setRequestHeader("Authorization", `Bearer ${authToken}`);
    }

    xhr.upload.onprogress = (event) => {
      if (!onProgress) return;
      const total = event.lengthComputable ? event.total : 0;
      const percent =
        total > 0 ? Math.min(99, Math.round((event.loaded / total) * 100)) : 0;
      onProgress({
        phase: "uploading",
        loaded: event.loaded,
        total,
        percent,
      });
    };

    xhr.upload.onload = () => {
      if (!onProgress) return;
      onProgress({
        phase: "processing",
        loaded: 1,
        total: 1,
        percent: 100,
      });
    };

    xhr.onload = () => {
      if (settled) return;
      settled = true;
      cleanup();
      let data = null;
      try {
        data = xhr.responseText ? JSON.parse(xhr.responseText) : null;
      } catch {
        data = null;
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(data);
      } else {
        const message = formatErrorDetail(data?.detail) || xhr.statusText;
        reject(new ApiError(message, xhr.status, data));
      }
    };

    xhr.onerror = () => {
      fail(buildUnreachableError());
    };

    xhr.onabort = () => {
      const abortErr = new ApiError("Upload cancelled.", 0, { aborted: true });
      abortErr.isAborted = true;
      fail(abortErr);
    };

    xhr.send(formData);
  });
}

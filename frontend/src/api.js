// Every call to the backend goes through this file, so the base URL, JSON handling
// and error messages live in one place.

const BASE_URL = (import.meta.env.VITE_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

// Turn FastAPI's error body into one readable sentence.
// 4xx/5xx from our routes: {"detail": "text"}. Validation errors (422): {"detail": [{msg}, ...]}.
function errorMessage(status, body) {
  const detail = body?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => d.msg).join("; ");
  if (status === 429) return "Too many requests. Please wait a minute.";
  return `Request failed (${status}).`;
}

async function request(path, { method = "GET", body } = {}) {
  // Files go as FormData: the browser sets the multipart Content-Type (with its boundary)
  // itself, so we must NOT set it. Everything else goes as JSON.
  const isForm = body instanceof FormData;
  let response;
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      method,
      headers: body && !isForm ? { "Content-Type": "application/json" } : undefined,
      body: body ? (isForm ? body : JSON.stringify(body)) : undefined,
    });
  } catch {
    // fetch only throws when the server can't be reached at all.
    throw new Error(`Can't reach the API at ${BASE_URL}. Is the backend running?`);
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new Error(errorMessage(response.status, data));
  return data;
}

// For file downloads: same error handling, but the answer is a file (Blob), not JSON.
async function requestFile(path, body) {
  let response;
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error(`Can't reach the API at ${BASE_URL}. Is the backend running?`);
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(errorMessage(response.status, data));
  }
  return response.blob();
}

const user = (userId) => `/users/${encodeURIComponent(userId)}`;

export const api = {
  getPreferences: (userId) => request(`${user(userId)}/preferences`),
  chat: (userId, message) => request(`${user(userId)}/chat`, { method: "POST", body: { message } }),
  saveResume: (userId, markdown) =>
    request(`${user(userId)}/resume`, { method: "PUT", body: { markdown } }),
  importResumePdf: (userId, file) => {
    const form = new FormData();
    form.append("file", file); // field name must match the backend parameter: `file`
    return request(`${user(userId)}/resume/pdf`, { method: "POST", body: form });
  },
  getRecommendations: (userId, refresh = false) =>
    request(`${user(userId)}/recommendations?refresh=${refresh}`),
  // Sends back exactly what the user reviewed; the server re-checks it before building the file.
  downloadDocument: (userId, payload) => requestFile(`${user(userId)}/tailor/document`, payload),
  tailor: (userId, jobUid) =>
    request(`${user(userId)}/tailor`, { method: "POST", body: { job_uid: jobUid } }),
};

export const USER_ID_PATTERN = /^[a-z0-9_-]{1,40}$/; // same rule as the backend

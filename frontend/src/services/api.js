const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

async function request(path, options = {}) {
  const accessToken = globalThis.localStorage?.getItem("tracemind_access_token");
  const response = await fetch(`${API_BASE_URL}/api${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
      ...options.headers,
    },
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    // The API returns {error: {code, message, request_id, details}, detail}.
    const envelope = payload.error;
    const message = envelope?.message || payload.detail || `Request failed (${response.status})`;
    const error = new Error(typeof message === "string" ? message : JSON.stringify(message));
    error.code = envelope?.code;
    error.requestId = envelope?.request_id;
    error.status = response.status;
    throw error;
  }
  return payload;
}

export function saveAccessToken(value) {
  if (value) globalThis.localStorage?.setItem("tracemind_access_token", value);
  else globalThis.localStorage?.removeItem("tracemind_access_token");
}

export const checkHealth = () => request("/health");
export function listIncidents(filters = {}) {
  const params = new URLSearchParams();
  Object.entries(filters).forEach(([key, value]) => { if (value) params.set(key, value); });
  const query = params.toString();
  return request(`/incidents${query ? `?${query}` : ""}`);
}
export const getSimilarIncidents = (id) => request(`/incidents/${id}/similar`);
export const listValidations = (remediationId) => request(`/remediations/${remediationId}/validations`);
export const getIncident = (id) => request(`/incidents/${id}`);
export const getInvestigation = (id) => request(`/investigations/${id}`);
// A fresh Idempotency-Key per click: a retried request returns the same investigation
// instead of starting a second run.
export const runInvestigation = (id) =>
  request(`/incidents/${id}/investigations`, {
    method: "POST",
    headers: { "Idempotency-Key": `ui-${globalThis.crypto?.randomUUID?.() ?? Date.now()}` },
  });
export const runSimulation = (scenario_id, seed = 42) =>
  request("/simulator/runs", {
    method: "POST",
    body: JSON.stringify({ scenario_id, seed, create_incident: scenario_id !== "normal" }),
  });
export const approveRemediation = (id, approver_name) =>
  request(`/remediations/${id}/approve`, {
    method: "POST",
    body: JSON.stringify({ approver_name, confirm: true }),
  });
export const validateRemediation = (id) =>
  request(`/remediations/${id}/validate`, { method: "POST" });
export const updateIncidentStatus = (id, status) =>
  request(`/incidents/${id}/status`, {
    method: "PATCH",
    body: JSON.stringify({ status }),
  });
export const listRunbooks = () => request("/knowledge/runbooks");
export const seedKnowledge = () => request("/knowledge/seed", { method: "POST" });
export const getSummary = () => request("/evaluations/summary");

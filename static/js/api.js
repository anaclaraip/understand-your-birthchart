/* api.js — the only file that talks to the server.
 *
 * Birth data only ever travels in request bodies (POST), never in URLs, so
 * it doesn't end up in browser history, logs or referrers.
 */

async function request(url, options = {}) {
  let response;
  try {
    response = await fetch(url, { credentials: "same-origin", ...options });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new Error("Can't reach the server. Is it running?");
  }
  let data = null;
  try {
    data = await response.json();
  } catch {
    // fall through: a non-JSON error page
  }
  if (!response.ok) {
    const error = new Error((data && data.error) || `Request failed (${response.status})`);
    error.status = response.status;
    error.data = data;
    throw error;
  }
  return data;
}

function send(method, url, body, signal) {
  return request(url, {
    method,
    signal,
    // The custom header is the app's CSRF defence for account changes.
    headers: { "Content-Type": "application/json", "X-Natal-Request": "1" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

export function searchPlaces(query, signal) {
  return request(`/api/places?q=${encodeURIComponent(query)}`, { signal });
}

export function lookupTimezone({ latitude, longitude, date, time, fold }, signal) {
  return send("POST", "/api/timezone", { latitude, longitude, date, time, fold: fold ? "1" : "0" }, signal);
}

export const fetchHouseSystems = () => request("/api/house-systems");
export const fetchRelationshipTypes = () => request("/api/relationship-types");

export const calculateChart = payload => send("POST", "/api/chart", payload);
export const calculateSynastry = (payload, signal) => send("POST", "/api/synastry", payload, signal);
export const calculateTransits = (payload, signal) => send("POST", "/api/transits", payload, signal);
export const calculateTimeline = (payload, signal) => send("POST", "/api/transits/timeline", payload, signal);
export const calculateRelationshipTransits = (payload, signal) => send("POST", "/api/relationship-transits", payload, signal);
export const fetchSky = at => request(`/api/sky${at ? `?at=${encodeURIComponent(at)}` : ""}`);

/* ---------------- account ---------------- */

export const account = {
  me: () => request("/api/account/me"),
  register: (username, password) => send("POST", "/api/account/register", { username, password }),
  login: (username, password) => send("POST", "/api/account/login", { username, password }),
  logout: () => send("POST", "/api/account/logout", {}),
  remove: password => send("DELETE", "/api/account", { password }),
  exportAll: () => request("/api/account/export"),
  charts: (query = "", sort = "recent") =>
    request(`/api/account/charts?${new URLSearchParams({ q: query, sort })}`),
  addChart: chart => send("POST", "/api/account/charts", chart),
  updateChart: (id, chart) => send("PUT", `/api/account/charts/${encodeURIComponent(id)}`, chart),
  deleteChart: id => send("DELETE", `/api/account/charts/${encodeURIComponent(id)}`),
  comparisons: () => request("/api/account/comparisons"),
  addComparison: body => send("POST", "/api/account/comparisons", body),
  updateComparison: (id, body) => send("PUT", `/api/account/comparisons/${encodeURIComponent(id)}`, body),
  deleteComparison: id => send("DELETE", `/api/account/comparisons/${encodeURIComponent(id)}`),
};

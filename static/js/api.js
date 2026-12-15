/* api.js — the only file that talks to the server. */

async function request(url, options = {}) {
  let response;
  try {
    response = await fetch(url, options);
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

export function searchPlaces(query, signal) {
  return request(`/api/places?q=${encodeURIComponent(query)}`, { signal });
}

export function lookupTimezone({ latitude, longitude, date, time, fold }, signal) {
  const params = new URLSearchParams({ latitude, longitude });
  if (date) params.set("date", date);
  if (time) params.set("time", time);
  if (fold) params.set("fold", fold);
  return request(`/api/timezone?${params}`, { signal });
}

export function fetchHouseSystems() {
  return request("/api/house-systems");
}

export function calculateChart(payload) {
  return request("/api/chart", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

/* people.js — every person whose birth data the app knows about right now.
 *
 * Three separate places a person can live, never mixed up:
 *
 *   session  in this page's memory only. Gone when the tab is closed or
 *            reloaded. This is where guests' charts live by default.
 *   device   this browser's localStorage, only if the person chooses
 *            "Save on this device". Lost if browser data is cleared.
 *   account  the server-side library of a signed-in user (max 50).
 *
 * Every person has a key like "session:3", "device:k2j…" or "account:x9…",
 * used by the pickers. personPayload() turns a key into what the server
 * needs: saved account charts are sent by id, so their birth data doesn't
 * have to travel again.
 */

import { account } from "./api.js";

const DEVICE_KEY = "natal:device-library";
const LEGACY_KEY = "natal:last-birth-data";
const listeners = new Set();

const store = {
  session: [],
  device: [],
  account: [],
  user: null,          // { username, chart_count, chart_limit } when signed in
  counter: 0,
};

/* An earlier version saved the last form entry in localStorage without
   asking. Guests' data must not be kept unless they choose to, so it goes. */
try { localStorage.removeItem(LEGACY_KEY); } catch { /* storage blocked */ }

function emit() {
  for (const listener of listeners) listener();
}

export function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/* ---------------- reading ---------------- */

function readDevice() {
  try {
    const raw = JSON.parse(localStorage.getItem(DEVICE_KEY) || "[]");
    return Array.isArray(raw) ? raw : [];
  } catch {
    return [];
  }
}

function writeDevice() {
  try {
    if (store.device.length) {
      localStorage.setItem(DEVICE_KEY, JSON.stringify(store.device.map(({ key, source, ...rest }) => rest)));
    } else {
      localStorage.removeItem(DEVICE_KEY);
    }
  } catch {
    throw new Error("This browser won't let the app store data (private mode?).");
  }
}

function withKeys(items, source) {
  return items.map(item => ({ ...item, source, key: `${source}:${item.id}` }));
}

store.device = withKeys(readDevice(), "device");

export function all() {
  return [...store.account, ...store.device, ...store.session];
}

export function bySource(source) {
  return store[source];
}

export function get(key) {
  return all().find(person => person.key === key) || null;
}

export function user() {
  return store.user;
}

/* What the server needs to calculate this person's chart. */
export function personPayload(key) {
  const person = get(key);
  if (!person) throw new Error("That person is no longer available.");
  if (person.source === "account") return { chart_id: person.id };
  const { key: _key, source: _source, id: _id, created_at: _c, updated_at: _u, ...birth } = person;
  return birth;
}

export function label(person) {
  const where = { session: "this session", device: "this device", account: "account" }[person.source];
  return `${person.name || "Unnamed"}${person.relationship_label ? ` (${person.relationship_label})` : ""} · ${where}`;
}

/* ---------------- adding ---------------- */

function newId() {
  return crypto.getRandomValues(new Uint32Array(2)).join("").slice(0, 12);
}

export function addSession(birth) {
  const person = { ...birth, id: `s${++store.counter}`, created_at: new Date().toISOString() };
  person.name = person.name || "Unnamed";
  const [withKey] = withKeys([person], "session");
  store.session.push(withKey);
  emit();
  return withKey.key;
}

/* Find a session person with identical birth data, to avoid duplicates. */
export function findSame(birth) {
  const same = p => p.date === birth.date && (p.time || null) === (birth.time || null)
    && Math.abs(p.latitude - birth.latitude) < 1e-6 && Math.abs(p.longitude - birth.longitude) < 1e-6
    && (p.name || "") === (birth.name || "");
  return all().find(same) || null;
}

export function saveToDevice(key) {
  const person = get(key);
  const copy = { ...personPayloadSafe(person), id: newId(), created_at: new Date().toISOString() };
  const [withKey] = withKeys([copy], "device");
  store.device.unshift(withKey);
  writeDevice();
  emit();
  return withKey.key;
}

function personPayloadSafe(person) {
  const { key, source, id, ...rest } = person;
  return rest;
}

export async function saveToAccount(key, extra = {}) {
  if (!store.user) throw new Error("Sign in first to save to your account.");
  const person = get(key);
  const saved = await account.addChart({ ...personPayloadSafe(person), ...extra });
  await refreshAccount();
  return `account:${saved.id}`;
}

/* ---------------- editing and removing ---------------- */

export async function update(key, birth) {
  const person = get(key);
  if (!person) return key;
  if (person.source === "account") {
    await account.updateChart(person.id, birth);
    await refreshAccount();
    return key;
  }
  Object.assign(person, birth, { updated_at: new Date().toISOString() });
  if (person.source === "device") writeDevice();
  emit();
  return key;
}

export async function remove(key) {
  const person = get(key);
  if (!person) return;
  if (person.source === "account") {
    await account.deleteChart(person.id);
    await refreshAccount();
    return;
  }
  store[person.source] = store[person.source].filter(p => p.key !== key);
  if (person.source === "device") writeDevice();
  emit();
}

export function clearDevice() {
  store.device = [];
  writeDevice();
  emit();
}

/* ---------------- the account ---------------- */

export async function refreshAccount() {
  try {
    const me = await account.me();
    store.user = me.signed_in ? me : null;
    store.account = store.user ? withKeys((await account.charts("", "recent")).charts, "account") : [];
  } catch {
    store.user = null;
    store.account = [];
  }
  emit();
}

export function signedOut() {
  store.user = null;
  store.account = [];
  emit();
}

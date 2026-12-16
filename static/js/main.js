/* main.js — wires the pieces together and owns the app's state.
 *
 *   form.js      birth data in        → chart JSON
 *   wheel.js     chart JSON           → interactive SVG
 *   panel.js     readings             → explanations
 *   numbers.js   chart JSON           → raw tables
 *   people.js    who the app knows about (session / device / account)
 *   views/*.js   synastry, degrees, transits, relationship transits, library
 *
 * Navigation uses the URL hash (#/synastry…) so Back works, but no birth
 * data ever goes into a URL.
 */

import { calculateChart } from "./api.js";
import { createBirthForm } from "./form.js";
import { initGlossaryTips, plain, setGlossary } from "./glossary.js";
import { renderNumbers } from "./numbers.js";
import { createPanel, node } from "./panel.js";
import * as people from "./people.js";
import { startStarfield } from "./starfield.js";
import { createDegreesView } from "./views/degrees.js";
import { createLibraryView } from "./views/library.js";
import { createRelationshipTransitsView } from "./views/reltransits.js";
import { createSynastryView } from "./views/synastry.js";
import { createTransitsView } from "./views/transits.js";
import { createWheel } from "./wheel.js";

const $ = id => document.getElementById(id);
const narrow = window.matchMedia("(max-width: 960px)");

const state = { chart: null, personKey: null, selected: null, history: [] };

const sky = startStarfield($("sky"));
initGlossaryTips();

const wheel = createWheel($("wheel"), { onSelect: select, onHover: showTip });
const panel = createPanel($("panel"), {
  onSelect: select,
  onBack: () => {
    state.history.pop();
    const previous = state.history.pop();
    previous ? select(previous) : showOverview();
  },
  onOverview: showOverview,
});

/* ---------------- resolving ids to readings ---------------- */

function resolve(id) {
  const { items, pairs } = state.chart.readings;
  if (items[id]) return items[id];
  const pair = pairs[id];
  if (!pair) return null;
  return pair.aspect_id ? items[pair.aspect_id] : pair;
}

/* What should stay lit on the wheel for a given reading. */
function relatedFor(reading) {
  const chart = state.chart;
  const aspectsOf = id => chart.aspects.filter(a => a.from_id === id || a.to_id === id);
  switch (reading.kind) {
    case "point": {
      const aspects = aspectsOf(reading.id);
      return {
        related: [reading.id, ...aspects.flatMap(a => [a.from_id, a.to_id])],
        aspectIds: aspects.map(a => a.id),
      };
    }
    case "aspect":
      return { related: reading.links, aspectIds: [reading.id] };
    case "pair":
      return { related: reading.links, aspectIds: [] };
    case "sign":
    case "house":
      return { related: reading.links.filter(id => !id.startsWith("sign_") && !id.startsWith("house_")), aspectIds: [] };
    default:
      return { related: [], aspectIds: [] };
  }
}

/* ---------------- selection ---------------- */

function select(id) {
  const reading = resolve(id);
  if (!reading) return;
  state.selected = reading.id;
  if (state.history[state.history.length - 1] !== reading.id) state.history.push(reading.id);

  wheel.highlight({ selected: reading.id, ...relatedFor(reading) });
  panel.showReading(reading, { canGoBack: state.history.length > 1 });
  updateDock(reading);
  showTip(null);

  if (narrow.matches) $("panel").scrollIntoView({ behavior: "smooth", block: "start" });
}

function showOverview() {
  state.selected = null;
  state.history = [];
  wheel.highlight({});
  panel.showOverview();
  updateDock(null);
}

/* ---------------- the dock of point buttons under the wheel ---------------- */

function buildDock(chart) {
  const dock = $("dock");
  dock.replaceChildren();
  for (const point of [...chart.bodies, ...chart.angles]) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "chip";
    button.dataset.id = point.id;
    button.setAttribute("aria-pressed", "false");
    const glyph = document.createElement("span");
    glyph.className = "chip-glyph";
    glyph.textContent = point.glyph + "︎";
    button.append(glyph, point.name);
    button.title = `${point.name}: ${point.formatted}`;
    button.addEventListener("click", () => select(point.id));
    dock.append(button);
  }
}

function updateDock(reading) {
  const lit = new Set(reading ? (reading.kind === "point" ? [reading.id] : reading.links) : []);
  $("dock").querySelectorAll(".chip").forEach(button => {
    button.setAttribute("aria-pressed", String(lit.has(button.dataset.id)));
  });
}

/* ---------------- hover tooltip on the wheel ---------------- */

function showTip(hover) {
  const tip = $("wheel-tip");
  if (!hover || !hover.node.dataset.tip) {
    tip.hidden = true;
    return;
  }
  const frame = $("wheel").parentElement.getBoundingClientRect();
  tip.replaceChildren(plain(hover.node.dataset.tip));
  if (hover.node.dataset.tipSub) {
    const sub = document.createElement("small");
    sub.textContent = hover.node.dataset.tipSub;
    tip.append(sub);
  }
  tip.style.left = `${hover.x - frame.left}px`;
  tip.style.top = `${hover.y - frame.top}px`;
  tip.hidden = false;
}

/* ---------------- notes (time-zone warnings, unknown time, polar houses) ---------------- */

function renderNotes(chart) {
  const notes = $("notes");
  notes.replaceChildren(...chart.notes.map(note => {
    const banner = document.createElement("div");
    banner.className = "note-banner";
    banner.append(note.message);
    const close = document.createElement("button");
    close.type = "button";
    close.className = "link-button";
    close.textContent = "Got it";
    close.addEventListener("click", () => banner.remove());
    banner.append(close);
    return banner;
  }));
}

/* ---------------- the natal chart view ---------------- */

function enterUniverse(chart, personKey, { animate = true } = {}) {
  state.chart = chart;
  state.personKey = personKey;
  state.history = [];
  ctx.currentChart = chart;
  ctx.currentPerson = personKey;
  setGlossary(chart.glossary);
  panel.setChart(chart);

  const title = $("chart-title");
  const strong = document.createElement("strong");
  strong.textContent = chart.input.name || chart.input.place || "Your chart";
  const where = chart.input.name && chart.input.place ? `${chart.input.place} · ` : "";
  title.replaceChildren(strong, where + (chart.input.time_known
    ? `${chart.computation.local} · ${chart.computation.utc_offset}`
    : `${chart.input.date} · birth time unknown`));

  renderNotes(chart);
  renderNumbers($("numbers-body"), chart);
  buildDock(chart);
  updateSaveButton();

  const reveal = () => {
    $("intro").hidden = true;
    $("universe").hidden = false;
    document.body.classList.remove("is-leaving");
    document.body.dataset.view = "universe";
    window.scrollTo(0, 0);
    wheel.draw(chart, { animate });
    showOverview();
    $("panel").focus({ preventScroll: true });
  };
  if (!animate) return reveal();
  document.body.classList.add("is-leaving");
  sky.warp();
  const delay = window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 650;
  setTimeout(reveal, delay);
}

function leaveUniverse() {
  $("universe").hidden = true;
  $("intro").hidden = false;
  document.body.dataset.view = "intro";
  window.scrollTo(0, 0);
  $("date").focus();
}

$("new-chart").addEventListener("click", leaveUniverse);
$("open-numbers").addEventListener("click", () => $("numbers").showModal());
$("to-degrees").addEventListener("click", () => navigate("degrees"));
$("to-transits").addEventListener("click", () => openTransits(state.personKey));
$("save-chart").addEventListener("click", openSaveDialog);

document.addEventListener("keydown", event => {
  if (event.key === "Escape" && state.selected && !document.querySelector("dialog[open]") && currentRoute() === "chart") showOverview();
});

createBirthForm($("birth-form"), {
  submitLabel: "Reveal the sky",
  busyLabel: "Calculating the sky…",
  nameLabel: "Name or nickname <span class=\"hint\">optional, used to tell charts apart</span>",
  namePlaceholder: "e.g. Me",
  onSubmit: async payload => {
    const chart = await calculateChart(payload);
    // The person is kept in this page's memory only (a guest's session).
    const named = { ...payload, name: payload.name || "Me" };
    const key = people.findSame(named)?.key || people.addSession(named);
    enterUniverse(chart, key);
  },
});

/* Open any known person's natal chart, from the library or another view. */
async function openChart(key) {
  const person = people.get(key);
  if (!person) return;
  const { key: _k, source: _s, id: _i, ...birth } = person;
  const chart = await calculateChart(birth);
  navigate("chart");
  enterUniverse(chart, key, { animate: false });
}

/* ---------------- saving, always by choice ---------------- */

function updateSaveButton() {
  const person = people.get(state.personKey);
  $("save-chart").textContent = person && person.source !== "session" ? "Saved ✓" : "Save…";
}

function openSaveDialog() {
  const person = people.get(state.personKey);
  const body = $("save-body");
  body.replaceChildren();
  if (!person) return;
  if (person.source !== "session") {
    body.append(node("p", null, `${person.name} is already saved ${person.source === "account" ? "in your account" : "on this device"}.`));
    $("save-dialog").showModal();
    return;
  }
  body.append(node("p", "note", "Right now this chart lives only in this page's memory. Choose where to keep it, or close this to keep it temporary."));
  const nameField = node("div", "field");
  const label = node("label", null, "Name or nickname");
  label.htmlFor = "save-name";
  const input = document.createElement("input");
  input.type = "text";
  input.id = "save-name";
  input.maxLength = 60;
  input.value = person.name || "Me";
  nameField.append(label, input);
  const mine = node("label", "toggle");
  const mineBox = document.createElement("input");
  mineBox.type = "checkbox";
  mineBox.id = "save-is-self";
  mineBox.checked = true;
  mine.append(mineBox, node("span", null, "This is my own chart"));
  const error = node("p", "form-error");
  error.setAttribute("role", "alert");
  const choices = node("div", "save-choices");

  const toDevice = node("button", "link-button", "Save on this device");
  toDevice.type = "button";
  toDevice.addEventListener("click", async () => {
    await people.update(person.key, { name: input.value.trim() || "Unnamed", is_self: mineBox.checked });
    state.personKey = people.saveToDevice(person.key);
    ctx.currentPerson = state.personKey;
    await people.remove(person.key);
    finish("Saved on this device. It stays in this browser until you delete it or clear browser data.");
  });
  const toAccount = node("button", "button button--primary", "Save to my account");
  toAccount.type = "button";
  toAccount.addEventListener("click", async () => {
    if (!people.user()) {
      error.textContent = "You're not signed in. Sign in or create an account under My Saved Charts first.";
      return;
    }
    try {
      await people.update(person.key, { name: input.value.trim() || "Unnamed" });
      state.personKey = await people.saveToAccount(person.key, { is_self: mineBox.checked });
      ctx.currentPerson = state.personKey;
      await people.remove(person.key);
      finish("Saved to your account.");
    } catch (failure) {
      error.textContent = failure.message;
    }
  });
  choices.append(toDevice, toAccount);
  body.append(nameField, mine, choices, error);
  if (!people.user()) {
    const link = node("a", null, "Sign in or create an account");
    link.href = "#/library";
    link.addEventListener("click", () => $("save-dialog").close());
    body.append(node("p", "note", ""), link);
  }
  $("save-dialog").showModal();

  function finish(message) {
    body.replaceChildren(node("p", null, message));
    updateSaveButton();
  }
}
for (const dialog of document.querySelectorAll("dialog")) {
  dialog.querySelector(".dialog-close")?.addEventListener("click", () => dialog.close());
}

/* ---------------- routing between the features ---------------- */

const ctx = {
  pair: null,              // { a, b, type }: the last two people compared
  currentChart: null,
  currentPerson: null,
  navigate,
  openChart,
  openTransits,
  openSynastry,
};

const views = {
  synastry: createSynastryView($("view-synastry"), ctx),
  degrees: createDegreesView($("view-degrees"), ctx),
  transits: createTransitsView($("view-transits"), ctx),
  "relationship-transits": createRelationshipTransitsView($("view-relationship-transits"), ctx),
  library: createLibraryView($("view-library"), ctx),
};

function currentRoute() {
  const route = location.hash.replace(/^#\/?/, "");
  return views[route] ? route : "chart";
}

function navigate(route) {
  if (location.hash !== `#/${route}`) location.hash = `#/${route}`;
  else showRoute();
}

function showRoute() {
  const route = currentRoute();
  document.body.dataset.route = route;
  for (const [name] of Object.entries(views)) $(`view-${name}`).hidden = name !== route;
  const onChart = route === "chart";
  $("intro").hidden = !onChart || Boolean(state.chart && document.body.dataset.view === "universe");
  $("universe").hidden = !onChart || !state.chart || document.body.dataset.view !== "universe";
  if (onChart && !state.chart) $("intro").hidden = false;
  document.querySelectorAll("#site-nav [data-route]").forEach(link => {
    if (link.dataset.route === route) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  views[route]?.show();
  window.scrollTo(0, 0);
}

function openTransits(key) {
  navigate("transits");
  if (key) views.transits.openFor(key);
}

function openSynastry({ a, b, type, run = false }) {
  ctx.pair = { a, b, type: type || ctx.pair?.type || "general" };
  navigate("synastry");
  if (run) views.synastry.openComparison(ctx.pair);
  else views.synastry.setPair(ctx.pair);
}

window.addEventListener("hashchange", showRoute);

function renderUser() {
  const user = people.user();
  $("site-user").textContent = user ? `Signed in: ${user.username}` : "Guest";
  updateSaveButton();
}
people.subscribe(renderUser);
people.refreshAccount();
showRoute();

// Small hook for automated browser tests.
window.__natal = { state, select, showOverview, ctx, views, people };

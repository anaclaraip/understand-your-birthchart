/* main.js — wires the pieces together and owns the app's state.
 *
 *   form.js      birth data in        → chart JSON
 *   wheel.js     chart JSON           → interactive SVG
 *   panel.js     readings             → explanations
 *   numbers.js   chart JSON           → raw tables
 *
 * State is deliberately tiny: the chart, what's selected, and a history
 * stack so "Back" works the way people expect.
 */

import { initForm } from "./form.js";
import { initGlossaryTips, plain, setGlossary } from "./glossary.js";
import { renderNumbers } from "./numbers.js";
import { createPanel } from "./panel.js";
import { startStarfield } from "./starfield.js";
import { createWheel } from "./wheel.js";

const $ = id => document.getElementById(id);
const narrow = window.matchMedia("(max-width: 960px)");

const state = { chart: null, selected: null, history: [] };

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
  // Pairs light both planets; signs and houses light their own segment.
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
    glyph.textContent = point.glyph + "\uFE0E";
    button.append(glyph, point.name);
    button.title = `${point.name} in ${point.sign}`;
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

/* ---------------- switching between the form and the universe ---------------- */

function enterUniverse(chart) {
  state.chart = chart;
  state.history = [];
  setGlossary(chart.glossary);
  panel.setChart(chart);

  const title = $("chart-title");
  const strong = document.createElement("strong");
  strong.textContent = chart.input.place || "Your chart";
  title.replaceChildren(strong,
    chart.input.time_known ? `${chart.computation.local} · ${chart.computation.utc_offset}` : `${chart.input.date} · birth time unknown`);

  renderNotes(chart);
  renderNumbers($("numbers-body"), chart);
  buildDock(chart);

  document.body.classList.add("is-leaving");
  sky.warp();
  const delay = window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 650;
  setTimeout(() => {
    $("intro").hidden = true;
    $("universe").hidden = false;
    document.body.classList.remove("is-leaving");
    document.body.dataset.view = "universe";
    window.scrollTo(0, 0);
    wheel.draw(chart, { animate: true });
    showOverview();
    $("panel").focus({ preventScroll: true });
  }, delay);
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

document.addEventListener("keydown", event => {
  if (event.key === "Escape" && state.selected && !$("numbers").open) showOverview();
});

initForm({ onChart: enterUniverse });

// Small hook for automated browser tests.
window.__natal = { state, select, showOverview };

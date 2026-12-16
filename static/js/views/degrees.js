/* views/degrees.js — every point of one chart, degree by degree.
 *
 * Each column is one technique, labelled with its tradition. Clicking a
 * row opens that point's full reading with the "exact degree" step open, so
 * the degree layer is always read together with sign and house. */

import { calculateChart } from "../api.js";
import { plain, setGlossary } from "../glossary.js";
import { node } from "../panel.js";
import * as people from "../people.js";
import { busy, createPicker, createReadingPanel, textBlock } from "../ui.js";

const ORDINAL = ["", "1st", "2nd", "3rd"];

export function createDegreesView(root, ctx) {
  root.innerHTML = `
    <header class="view-head">
      <p class="eyebrow">Degree analysis</p>
      <h1 class="display">Beyond signs and houses</h1>
      <p class="lede">Every placement down to the arcsecond, with the degree-based techniques that apply to it.
        Each technique comes from a different tradition, and none replaces the sign and house.</p>
    </header>
    <form class="card setup" id="dg-setup" novalidate>
      <div class="setup-people" id="dg-pickers"></div>
      <p class="form-error" id="dg-error" role="alert"></p>
      <button type="submit" class="button button--primary" id="dg-go">Analyse degrees</button>
    </form>
    <div class="results" id="dg-results" hidden>
      <div class="stage-layout stage-layout--lists">
        <section class="card degree-table-card">
          <h2 id="dg-title"></h2>
          <div class="table-scroll"><table class="data-table degree-table" id="dg-table"></table></div>
          <details class="conventions" id="dg-conventions"><summary>Which conventions are used</summary></details>
        </section>
        <aside class="panel" id="dg-panel" tabindex="-1" aria-live="polite"></aside>
      </div>
    </div>`;

  const $ = id => root.querySelector(`#${id}`);
  const picker = createPicker($("dg-pickers"), { label: "Whose chart?", id: "dg-person" });
  const panel = createReadingPanel($("dg-panel"));
  let chart = null;

  $("dg-setup").addEventListener("submit", async event => {
    event.preventDefault();
    const key = picker.get();
    $("dg-error").textContent = "";
    if (!key) {
      $("dg-error").textContent = "Choose whose chart to analyse.";
      return;
    }
    const done = busy($("dg-go"), "Calculating…");
    try {
      const payload = people.personPayload(key);
      // Saved account charts are sent by id; /api/chart takes birth data, so
      // use the copy the library already holds.
      const birth = payload.chart_id ? people.get(key) : payload;
      render(await calculateChart(birth), people.get(key)?.name);
    } catch (failure) {
      $("dg-error").textContent = failure.message;
    } finally {
      done();
    }
  });

  function render(data, name) {
    chart = data;
    setGlossary(chart.glossary);
    $("dg-results").hidden = false;
    $("dg-title").textContent = `${name || chart.input.name || "This chart"}: degree by degree`;
    const table = $("dg-table");
    table.replaceChildren();
    const head = node("tr");
    for (const title of ["Point", "Exact position", "House", "Degree theory", "Critical", "29° / 0°", "Phase", "Decan", "Sabian degree"]) {
      head.append(node("th", null, title));
    }
    table.append(head);
    for (const point of [...chart.bodies, ...chart.angles]) {
      const d = point.degrees;
      const row = node("tr", "degree-row");
      row.tabIndex = 0;
      row.dataset.id = point.id;
      const flags = [d.anaretic ? "anaretic" : "", d.initial ? "initial" : ""].filter(Boolean).join(", ");
      row.append(
        node("td", null, `${point.glyph}︎ ${point.name}${point.retrograde && point.kind === "planet" ? " ℞" : ""}`),
        node("td", "mono", point.formatted_precise),
        node("td", null, point.house && point.kind !== "angle" ? String(point.house) : "—"),
        node("td", null, `${d.degree_theory.degree}° → ${d.degree_theory.sign}${d.degree_theory.same_as_placement ? " (same sign)" : ""}`),
        node("td", d.critical.is_critical ? "flag" : null, d.critical.is_critical ? "critical" : "—"),
        node("td", flags ? "flag" : null, flags || "—"),
        node("td", null, d.phase),
        node("td", null, `${ORDINAL[d.decan.number]} · ${d.decan.triplicity_sign} / ${d.decan.face_ruler}`),
        node("td", null, d.sabian.label),
      );
      const openRow = () => open(point.id);
      row.addEventListener("click", openRow);
      row.addEventListener("keydown", event => { if (event.key === "Enter") openRow(); });
      table.append(row);
    }
    const conventions = $("dg-conventions");
    conventions.replaceChildren(node("summary", null, "Which conventions are used"));
    const names = { degree_theory: "Degree theory", critical: "Critical degrees", anaretic: "Anaretic degree",
                    initial: "Initial degree", phase: "Early / middle / late", decan: "Decans", sabian: "Sabian symbols" };
    for (const [key, text] of Object.entries(chart.degree_conventions)) {
      const p = node("p");
      p.append(node("strong", null, `${names[key] || key}: `), text);
      conventions.append(p);
    }
    panel.showHome(() => {
      $("dg-panel").replaceChildren(node("p", "reading-kicker", "Degree analysis"),
        node("h2", "reading-title", "Choose a placement"),
        textBlock(null, [
          "Click any row to read that placement in full: what the planet represents, its sign and house, then the exact degree, then how the layers combine.",
          "Degree theory is a modern method, critical degrees and decans are traditional, and Sabian symbols are a twentieth-century system. Each is labelled when it appears.",
          "The Sabian degree is calculated for every point. The symbol texts themselves aren't included yet (see the note in each reading).",
        ]));
    });
    $("dg-results").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function open(id) {
    const reading = chart.readings.items[id];
    root.querySelectorAll(".degree-row").forEach(r => r.classList.toggle("is-selected", r.dataset.id === id));
    const point = [...chart.bodies, ...chart.angles].find(p => p.id === id);
    panel.show(reading, { kicker: plain(reading.group || "Placement"), glyph: point?.glyph, openKey: "degree" });
    $("dg-panel").scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  return {
    show() {
      if (ctx.currentChart && !chart) {
        if (ctx.currentPerson) picker.set(ctx.currentPerson);
        render(ctx.currentChart, ctx.currentChart.input.name);
      }
    },
    showChart(data, key) {
      if (key) picker.set(key);
      render(data, data.input.name);
    },
  };
}

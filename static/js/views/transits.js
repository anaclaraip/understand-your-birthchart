/* views/transits.js — the sky now (or on any date) against one natal chart,
 * with a timeline of transits over a chosen range. */

import { calculateTimeline, calculateTransits } from "../api.js";
import { createBiWheel } from "../biwheel.js";
import { plain, richText, setGlossary } from "../glossary.js";
import { chip, node } from "../panel.js";
import * as people from "../people.js";
import { busy, createPicker, createReadingPanel, formatWhen, localInputValue, showTip, textBlock, toUtcIso } from "../ui.js";

const TONE = { Conjunction: "blend", Opposition: "tension", Square: "tension", Trine: "harmony", Sextile: "harmony", Quincunx: "tension" };
const DAY = 86400000;

export function createTransitsView(root, ctx) {
  root.innerHTML = `
    <header class="view-head">
      <p class="eyebrow">Current transits</p>
      <h1 class="display">The sky now, against a birth chart</h1>
      <p class="lede">Where the planets are at this moment (or any date you pick), and how they meet a natal chart.
        Transits suggest themes to reflect on. They don't predict events.</p>
    </header>
    <form class="card setup" id="tr-setup" novalidate>
      <div class="setup-people" id="tr-pickers"></div>
      <div class="field-row">
        <div class="field">
          <label for="tr-when">Date and time <span class="hint">your local time</span></label>
          <input type="datetime-local" id="tr-when">
        </div>
        <div class="field field--end">
          <button type="button" class="link-button" id="tr-now">Now</button>
        </div>
      </div>
      <p class="form-error" id="tr-error" role="alert"></p>
      <button type="submit" class="button button--primary" id="tr-go">Show transits</button>
    </form>
    <div class="results" id="tr-results" hidden>
      <p class="results-when" id="tr-at"></p>
      <div class="stage-layout">
        <section class="stage" aria-label="Transit wheel">
          <div class="wheel-frame">
            <svg id="tr-wheel" class="chart-wheel" viewBox="-40 -40 1080 1080" role="group" aria-label="Natal chart with transiting planets"></svg>
            <div class="wheel-tip" id="tr-tip" hidden></div>
          </div>
          <ul class="legend">
            <li><i class="swatch swatch--owner-a"></i>Natal (inner ring)</li>
            <li><i class="swatch swatch--owner-b"></i>Transiting (outer ring)</li>
          </ul>
        </section>
        <aside class="panel" id="tr-panel" tabindex="-1" aria-live="polite"></aside>
      </div>
      <section class="card timeline-card" aria-label="Transit timeline">
        <div class="timeline-head">
          <h2>Timeline</h2>
          <div class="timeline-controls">
            <label class="field"><span>From</span><input type="date" id="tl-start"></label>
            <label class="field"><span>Length</span>
              <select id="tl-span"><option value="3">3 months</option><option value="6">6 months</option>
              <option value="12" selected>12 months</option><option value="24">24 months</option></select></label>
            <label class="toggle"><input type="checkbox" id="tl-fast"><span>Include Sun, Mercury, Venus, Mars</span></label>
            <button type="button" class="link-button" id="tl-go">Update timeline</button>
          </div>
        </div>
        <p class="note">Bars show when a transit is within orb (its broader period of influence). Diamonds mark the exact
          hits; several diamonds on one transit come from retrograde motion. The gold line is the date shown above.</p>
        <div id="tl-body" class="timeline" aria-live="polite"></div>
        <details class="timeline-events"><summary>Stations, sign ingresses and house ingresses in this range</summary>
          <ul id="tl-events" class="event-list"></ul></details>
      </section>
    </div>`;

  const $ = id => root.querySelector(`#${id}`);
  const picker = createPicker($("tr-pickers"), { label: "Whose chart?", id: "tr-person" });
  const wheel = createBiWheel($("tr-wheel"), {
    onSelect: id => open(id),
    onHover: hover => showTip($("tr-tip"), $("tr-wheel").parentElement, hover),
  });
  const panel = createReadingPanel($("tr-panel"));
  let result = null, timeline = null, personKey = null, tab = "transits";

  $("tr-when").value = localInputValue(new Date());
  $("tr-now").addEventListener("click", () => {
    $("tr-when").value = localInputValue(new Date());
    if (result) run();
  });
  $("tr-setup").addEventListener("submit", event => { event.preventDefault(); run(); });
  $("tl-go").addEventListener("click", loadTimeline);
  $("tl-fast").addEventListener("change", renderTimeline);

  async function run() {
    const error = $("tr-error");
    error.textContent = "";
    personKey = picker.get();
    if (!personKey) {
      error.textContent = "Choose whose chart to use (or add someone new).";
      return;
    }
    const at = toUtcIso($("tr-when").value);
    const done = busy($("tr-go"), "Calculating the sky…");
    try {
      result = await calculateTransits({ person: people.personPayload(personKey), at });
      setGlossary(result.glossary);
      $("tr-results").hidden = false;
      const name = people.get(personKey)?.name || "this chart";
      $("tr-at").textContent = `Sky at ${formatWhen(result.at)} (your time) · against ${name}'s birth chart`;
      drawWheel();
      tab = "transits";
      panel.showHome(home);
      const start = new Date(new Date(result.at.replace("Z", ":00Z")).getTime() - 30 * DAY);
      $("tl-start").value = start.toISOString().slice(0, 10);
      await loadTimeline();
    } catch (failure) {
      error.textContent = failure.message;
    } finally {
      done();
    }
  }

  function drawWheel() {
    const inter = result.transits.filter(t => t.body !== "moon" || t.orb_exact < 1).map(t => ({
      id: t.id, innerId: t.natal_id, outerId: t.body, innerKey: `n.${t.natal_id}`, outerKey: `t.${t.body}`,
      aspect: t.aspect, orbText: t.orb_formatted, label: `Transiting ${t.body_name} ${t.aspect.toLowerCase()} natal ${t.natal_name}`,
    }));
    wheel.draw({
      inner: result.natal, outer: { bodies: result.sky, angles: [] }, interAspects: inter,
      labels: { inner: "Natal", outer: "Transiting", innerPrefix: "n", outerPrefix: "t" },
    });
  }

  /* ---------------- readings ---------------- */

  function open(id) {
    if (id.startsWith("n.")) {
      const pointId = id.slice(2);
      const reading = result.natal.readings.items[pointId];
      if (!reading) return;
      const hits = result.transits.filter(t => t.natal_id === pointId);
      wheel.highlight({ selected: id, related: [id, ...hits.map(t => `t.${t.body}`)], aspectIds: hits.map(t => t.id) });
      panel.show(reading, { kicker: "Natal placement", extra: [transitChips(`Transits to it now`, hits)] });
      return;
    }
    if (id.startsWith("t.")) {
      const body = result.sky.find(b => `t.${b.id}` === id);
      if (!body) return;
      const hits = result.transits.filter(t => t.body === body.id);
      wheel.highlight({ selected: id, related: [id, ...hits.map(t => `n.${t.natal_id}`)], aspectIds: hits.map(t => t.id) });
      panel.show(skyReading(body, hits), { kicker: "Transiting planet", glyph: body.glyph, extra: [transitChips("Its transits to the natal chart", hits)] });
      return;
    }
    const reading = result.readings[id] || timeline?.readings[id];
    if (!reading) return;
    const transit = result.transits.find(t => t.id === id);
    if (transit) wheel.highlight({ selected: id, related: [`n.${transit.natal_id}`, `t.${transit.body}`], aspectIds: [id] });
    panel.show(reading, { kicker: id.startsWith("timeline:") ? "Transit over time" : "Transit" });
    if (window.matchMedia("(max-width: 960px)").matches || id.startsWith("timeline:")) {
      $("tr-panel").scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }

  /* Facts about a moving planet: position, motion, next ingress and station. */
  function skyReading(body, hits) {
    const facts = [`Transiting ${body.name} is at ${body.formatted_precise}, ${body.retrograde ? "retrograde" : "direct"}.`];
    if (body.next_ingress) facts.push(`Next [[ingress]]: into ${body.next_ingress.sign} on ${formatWhen(body.next_ingress.when, false)}`
      + (body.next_ingress.retrograde ? " (moving backwards)." : "."));
    if (body.next_station) facts.push(`Next [[station]]: turns ${body.next_station.direction} on ${formatWhen(body.next_station.when, false)} at ${body.next_station.position}.`);
    facts.push(hits.length ? `It forms ${hits.length} transit${hits.length === 1 ? "" : "s"} to the natal chart right now.`
                           : "It forms no transits to the natal chart within orb right now.");
    return { id: `t.${body.id}`, title: `Transiting ${body.name}`, subtitle: body.formatted + (body.retrograde ? " · retrograde" : ""),
             summary: null, sections: [{ key: "facts", label: "Where it is", paragraphs: facts }] };
  }

  function transitChips(title, list) {
    const block = node("section", "panel-block");
    block.append(node("h3", null, title));
    if (!list.length) block.append(node("p", "note", "None within orb."));
    const chips = node("div", "chips");
    for (const t of list) {
      chips.append(chip({ glyph: t.body_glyph, label: `${t.body_name} ${t.glyph} ${t.natal_name}`, extra: t.orb_formatted,
                          tone: TONE[t.aspect], aspected: true, onClick: () => open(t.id) }));
    }
    block.append(chips);
    return block;
  }

  /* ---------------- panel home ---------------- */

  function home() {
    wheel.highlight({});
    const container = $("tr-panel");
    container.replaceChildren(node("p", "reading-kicker", "Transits"),
                              node("h2", "reading-title", `${people.get(personKey)?.name || "Chart"} · transits`));
    const intro = richText(result.intro);
    intro.className = "reading-summary";
    container.append(intro);
    const tabs = node("div", "tabs");
    tabs.setAttribute("role", "tablist");
    for (const [key, title] of [["transits", "Transits"], ["sky", "Sky"], ["houses", "Houses"]]) {
      const button = node("button", "tab", title);
      button.type = "button";
      button.setAttribute("role", "tab");
      button.setAttribute("aria-selected", String(tab === key));
      button.addEventListener("click", () => { tab = key; home(); });
      tabs.append(button);
    }
    container.append(tabs);
    if (tab === "transits") container.append(...transitsTab());
    if (tab === "sky") container.append(skyTab());
    if (tab === "houses") container.append(textBlock(null, result.house_lines));
    container.append(node("p", "disclaimer", result.framing));
  }

  function transitsTab() {
    const groups = [
      ["Slow planets: longer, more significant periods", result.transits.filter(t => t.slow)],
      ["Faster planets: days to weeks", result.transits.filter(t => !t.slow && t.body !== "moon")],
      ["The Moon: hours", result.transits.filter(t => t.body === "moon")],
    ];
    const blocks = [];
    for (const [title, list] of groups) {
      if (!list.length) continue;
      const section = node("section", "panel-block");
      section.append(node("h3", null, title));
      const ul = node("ul", "contact-list");
      for (const t of list) {
        const li = node("li");
        const button = node("button", `contact contact--${TONE[t.aspect]}`);
        button.type = "button";
        button.dataset.id = t.id;
        const span = t.window && t.window.start && t.window.end
          ? `${formatWhen(t.window.start, false)} – ${formatWhen(t.window.end, false)}` : "long-lasting";
        button.append(node("span", "contact-name", `${t.body_glyph}︎ ${t.body_name} ${t.glyph} natal ${t.natal_name}`),
                      node("span", "contact-meta", `orb ${t.orb_formatted} · ${t.phase}${t.retrograde ? " · ℞" : ""} · ${span}`));
        button.addEventListener("click", () => open(t.id));
        li.append(button);
        ul.append(li);
      }
      section.append(ul);
      blocks.push(section);
    }
    if (!blocks.length) blocks.push(node("p", "note", "No transits within orb at this moment."));
    return blocks;
  }

  function skyTab() {
    const wrap = node("div", "table-scroll");
    const table = node("table", "data-table");
    const head = node("tr");
    for (const h of ["", "Position", "Motion", "Next sign change", "Next station"]) head.append(node("th", null, h));
    table.append(head);
    for (const b of result.sky) {
      const row = node("tr");
      row.append(node("td", "chip-glyph", b.glyph + "︎"), node("td", null, b.formatted),
                 node("td", null, b.retrograde ? "retrograde ℞" : "direct"),
                 node("td", null, b.next_ingress ? `${b.next_ingress.sign}, ${formatWhen(b.next_ingress.when, false)}` : "—"),
                 node("td", null, b.next_station ? `${b.next_station.direction}, ${formatWhen(b.next_station.when, false)}` : "—"));
      row.title = b.name;
      table.append(row);
    }
    wrap.append(table);
    return wrap;
  }

  /* ---------------- the timeline ---------------- */

  async function loadTimeline() {
    if (!personKey) return;
    const startValue = $("tl-start").value;
    if (!startValue) return;
    const start = new Date(`${startValue}T00:00:00Z`);
    const end = new Date(start.getTime() + Number($("tl-span").value) * 30.44 * DAY);
    $("tl-body").replaceChildren(node("p", "note", "Calculating the timeline…"));
    try {
      timeline = await calculateTimeline({
        person: people.personPayload(personKey),
        start: start.toISOString().slice(0, 16) + "Z", end: end.toISOString().slice(0, 16) + "Z",
      });
      renderTimeline();
    } catch (failure) {
      $("tl-body").replaceChildren(node("p", "form-error", failure.message));
    }
  }

  function renderTimeline() {
    if (!timeline) return;
    const body = $("tl-body");
    const start = new Date(timeline.start.replace("Z", ":00Z")).getTime();
    const end = new Date(timeline.end.replace("Z", ":00Z")).getTime();
    const position = iso => Math.min(100, Math.max(0, (new Date(iso.replace("Z", ":00Z")).getTime() - start) / (end - start) * 100));
    const showFast = $("tl-fast").checked;
    const rows = timeline.transits.filter(t => showFast || t.slow);
    body.replaceChildren();

    const axis = node("div", "timeline-axis");
    const months = new Date(start);
    months.setUTCDate(1);
    months.setUTCMonth(months.getUTCMonth() + 1);
    // Label every month when there's room; on a narrow screen every 2nd/3rd/…
    // so the labels (about 50px each) never run into one another.
    const monthCount = Math.max(1, (end - start) / (30.44 * 86400000));
    const trackWidth = Math.max(120, body.clientWidth - 150);
    const every = Math.max(1, Math.ceil(monthCount * 52 / trackWidth));
    let index = 0;
    while (months.getTime() < end) {
      if (index++ % every === 0) {
        const tick = node("span", "timeline-tick", months.toLocaleDateString(undefined, { month: "short", year: "2-digit", timeZone: "UTC" }));
        tick.style.left = `${(months.getTime() - start) / (end - start) * 100}%`;
        axis.append(tick);
      }
      months.setUTCMonth(months.getUTCMonth() + 1);
    }
    body.append(axis);

    if (!rows.length) body.append(node("p", "note", "No transits in this range with the current filter."));
    const now = result ? position(result.at) : null;
    for (const t of rows) {
      const row = node("button", `timeline-row tone--${TONE[t.aspect]}`);
      row.type = "button";
      row.dataset.id = `timeline:${t.id}`;
      row.setAttribute("aria-label", `${t.body_name} ${t.aspect} natal ${t.natal_name}, ${formatWhen(t.start, false)} to ${formatWhen(t.end, false)}`
        + (t.exact_count ? `, exact ${t.exact_count} time${t.exact_count === 1 ? "" : "s"}` : ""));
      row.append(node("span", "timeline-label", `${t.body_glyph}︎ ${t.glyph} ${t.natal_name}`));
      const track = node("span", "timeline-track");
      for (const pass of t.passes) {
        const bar = node("span", "timeline-bar");
        const left = position(pass.start), right = position(pass.end);
        bar.style.left = `${left}%`;
        bar.style.width = `${Math.max(right - left, 0.4)}%`;
        bar.title = `In orb ${formatWhen(pass.start, false)} – ${formatWhen(pass.end, false)}`;
        track.append(bar);
        for (const hit of pass.exact) {
          const mark = node("span", `timeline-exact${hit.retrograde ? " timeline-exact--retro" : ""}`);
          mark.style.left = `${position(hit.when)}%`;
          mark.title = `Exact ${formatWhen(hit.when)}${hit.retrograde ? " (retrograde)" : ""}`;
          track.append(mark);
        }
      }
      if (now !== null) {
        const today = node("span", "timeline-now");
        today.style.left = `${now}%`;
        track.append(today);
      }
      row.append(track);
      row.addEventListener("click", () => open(`timeline:${t.id}`));
      body.append(row);
    }

    const events = $("tl-events");
    events.replaceChildren(...timeline.events.map(e => {
      const text = e.kind === "station" ? `${e.body_name} turns ${e.direction} at ${e.position}`
        : e.kind === "ingress" ? `${e.body_name} enters ${e.sign}${e.retrograde ? " (retrograde)" : ""}`
        : `${e.body_name} enters your natal ${e.house}${["th", "st", "nd", "rd"][e.house % 10 > 3 || [11, 12, 13].includes(e.house) ? 0 : e.house % 10]} house`;
      return node("li", null, `${formatWhen(e.when, false)} · ${text}`);
    }));
  }

  return {
    show() {
      if (ctx.currentPerson && !picker.get()) picker.set(ctx.currentPerson);
    },
    async openFor(key) {
      picker.set(key);
      await run();
    },
    state: () => ({ result, timeline }),
  };
}

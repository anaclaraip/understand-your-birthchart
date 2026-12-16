/* views/synastry.js — compare two people.
 *
 * The calculation is requested once per pair of people. Changing the
 * relationship type afterwards asks only for new words (readings_only):
 * the wheel, aspects, orbs and overlays on screen are left exactly as they
 * were, because they don't depend on the type.
 */

import { account, calculateSynastry, fetchRelationshipTypes } from "../api.js";
import { createBiWheel } from "../biwheel.js";
import { plain, richText, setGlossary } from "../glossary.js";
import { chip, node } from "../panel.js";
import * as people from "../people.js";
import { busy, createPicker, createReadingPanel, showTip, textBlock } from "../ui.js";

const TONE_CLASS = { harmony: "harmony", tension: "tension", blend: "blend", polarity: "tension" };
const TONE_OF = {
  Conjunction: "blend", Opposition: "polarity", Trine: "harmony", Sextile: "harmony", Square: "tension",
  Quincunx: "tension", Semisextile: "harmony", Semisquare: "tension", Sesquiquadrate: "tension",
};

export function createSynastryView(root, ctx) {
  root.innerHTML = `
    <header class="view-head">
      <p class="eyebrow">Synastry</p>
      <h1 class="display">Two charts, side by side</h1>
      <p class="lede">Pick two people. Each chart is calculated on its own, then every planet of one is compared
        with every planet of the other. Choose what kind of relationship you want to explore: it changes the
        language, never the calculations.</p>
    </header>
    <form class="card setup" id="syn-setup" novalidate>
      <div class="setup-people" id="syn-pickers"></div>
      <button type="button" class="link-button" id="syn-swap" title="Swap who is inner and outer">⇄ Swap</button>
      <fieldset class="type-picker" id="syn-types"><legend>Relationship type</legend></fieldset>
      <label class="toggle"><input type="checkbox" id="syn-minor"><span>Include minor aspects (quincunx, semisextile, semisquare, sesquiquadrate)</span></label>
      <p class="form-error" id="syn-error" role="alert"></p>
      <button type="submit" class="button button--primary" id="syn-go">Compare charts</button>
    </form>
    <div class="results" id="syn-results" hidden>
      <div class="stage-layout">
        <section class="stage" aria-label="Synastry wheel">
          <div class="wheel-frame">
            <svg id="syn-wheel" class="chart-wheel" viewBox="-40 -40 1080 1080" role="group" aria-label="Synastry double wheel"></svg>
            <div class="wheel-tip" id="syn-tip" hidden></div>
          </div>
          <ul class="legend" id="syn-legend"></ul>
          <div class="wheel-toggles">
            <label class="toggle"><input type="checkbox" id="syn-natal"><span id="syn-natal-label">Show inner chart's own aspects</span></label>
            <label class="toggle"><input type="checkbox" id="syn-generational"><span>Show generational contacts (outer planet to outer planet)</span></label>
          </div>
        </section>
        <aside class="panel" id="syn-panel" tabindex="-1" aria-live="polite"></aside>
      </div>
    </div>`;

  const $ = id => root.querySelector(`#${id}`);
  const pickerA = createPicker($("syn-pickers"), { label: "Person A (inner wheel)", id: "syn-a" });
  const pickerB = createPicker($("syn-pickers"), { label: "Person B (outer wheel)", id: "syn-b" });
  const wheel = createBiWheel($("syn-wheel"), {
    onSelect: id => open(id),
    onHover: hover => showTip($("syn-tip"), $("syn-wheel").parentElement, hover),
  });
  const panel = createReadingPanel($("syn-panel"));

  let types = [];
  let rtype = "general";
  let result = null;       // the full response
  let request = null;      // the people that produced it
  let tab = "overview";
  let openId = null;       // the reading on screen, kept across type changes

  fetchRelationshipTypes().then(list => {
    types = list;
    const box = $("syn-types");
    for (const type of list) {
      const label = node("label", "pill");
      const input = document.createElement("input");
      input.type = "radio";
      input.name = "syn-type";
      input.value = type.key;
      input.checked = type.key === rtype;
      input.addEventListener("change", () => changeType(type.key));
      label.append(input, node("span", null, type.label));
      box.append(label);
    }
  });

  $("syn-swap").addEventListener("click", () => {
    const a = pickerA.get(), b = pickerB.get();
    pickerA.set(b);
    pickerB.set(a);
  });

  $("syn-setup").addEventListener("submit", event => {
    event.preventDefault();
    compare();
  });
  $("syn-natal").addEventListener("change", drawWheel);
  $("syn-generational").addEventListener("change", drawWheel);

  async function compare() {
    const error = $("syn-error");
    error.textContent = "";
    const a = pickerA.get(), b = pickerB.get();
    if (!a || !b) {
      error.textContent = "Choose two people (or add someone new from the list).";
      return;
    }
    if (a === b) {
      error.textContent = "Choose two different people.";
      return;
    }
    const done = busy($("syn-go"), "Calculating both charts…");
    try {
      const body = {
        a: people.personPayload(a), b: people.personPayload(b), relationship_type: rtype,
        include_minor_aspects: $("syn-minor").checked,
      };
      result = await calculateSynastry(body);
      request = { a, b, include_minor_aspects: body.include_minor_aspects };
      ctx.pair = { a, b, type: rtype };
      setGlossary(result.glossary);
      $("syn-results").hidden = false;
      $("syn-natal-label").textContent = `Show ${result.names.a}'s own aspects`;
      renderLegend();
      drawWheel();
      tab = "overview";
      panel.showHome(home);
      $("syn-results").scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (failure) {
      error.textContent = failure.message;
    } finally {
      done();
    }
  }

  /* Only the words change; everything calculated stays as it is. */
  async function changeType(key) {
    rtype = key;
    if (ctx.pair) ctx.pair.type = key;
    if (!result || !request) return;
    try {
      const { readings } = await calculateSynastry({
        a: people.personPayload(request.a), b: people.personPayload(request.b), relationship_type: key,
        include_minor_aspects: request.include_minor_aspects, readings_only: true,
      });
      result.readings = readings;
      // Same reading, new words: stay where the person was.
      if (openId && readings.items[openId]) {
        const keep = openId;
        panel.clearHistory();
        open(keep);
      } else {
        panel.showHome(home);
      }
    } catch (failure) {
      $("syn-error").textContent = failure.message;
    }
  }

  function renderLegend() {
    const legend = $("syn-legend");
    legend.replaceChildren(
      legendItem("owner-a", `${result.names.a}: inner ring`),
      legendItem("owner-b", `${result.names.b}: outer ring`),
      legendItem("harmony", "flowing contact"), legendItem("tension", "friction"), legendItem("blend", "conjunction"),
    );
  }

  function legendItem(kind, text) {
    const item = node("li");
    const swatch = node("i", `swatch swatch--${kind}`);
    item.append(swatch, text);
    return item;
  }

  function drawWheel() {
    if (!result) return;
    const showGenerational = $("syn-generational").checked;
    const inter = result.synastry.aspects
      .filter(a => showGenerational || !a.generational)
      .map(a => ({
        id: a.id, innerId: a.a_id, outerId: a.b_id, innerKey: `a.${a.a_id}`, outerKey: `b.${a.b_id}`,
        aspect: a.aspect, orbText: a.orb_formatted, uncertain: a.certainty === "uncertain",
        label: `${result.names.a}'s ${a.from} ${a.aspect.toLowerCase()} ${result.names.b}'s ${a.to}`,
      }));
    wheel.draw({
      inner: result.a, outer: result.b, interAspects: inter,
      innerAspects: result.a.aspects, showInnerAspects: $("syn-natal").checked,
      labels: { inner: result.names.a, outer: result.names.b, innerPrefix: "a", outerPrefix: "b",
                innerNoTime: `${result.names.a}'s birth time unknown:` },
    });
  }

  /* ---------------- opening readings ---------------- */

  function open(id) {
    const reading = result.readings.items[id];
    if (!reading) return;
    openId = id;
    const extra = [];
    let related = [], aspectIds = [];
    if (reading.kind === "synastry_aspect") {
      related = reading.links;
      aspectIds = [id];
      extra.push(linkChips("The two placements", reading.links));
    } else if (reading.kind === "overlay") {
      related = reading.links;
      extra.push(linkChips("The planet", reading.links));
    } else if (reading.kind === "point") {
      const aspects = reading.links.filter(l => l.includes("~"));
      aspectIds = aspects;
      related = [id, ...aspects.flatMap(a => a.split("~"))];
      extra.push(linkChips("Its contacts and overlay", reading.links));
    }
    wheel.highlight({ selected: id, related, aspectIds });
    const owner = id.startsWith("a.") ? "a" : id.startsWith("b.") ? "b" : null;
    const kicker = reading.kind === "synastry_aspect" ? "Inter-chart aspect"
      : reading.kind === "overlay" ? "House overlay"
      : owner ? `${result.names[owner]}'s placement` : "";
    const point = owner ? [...result[owner].bodies, ...result[owner].angles].find(p => `${owner}.${p.id}` === id) : null;
    panel.show(reading, { kicker, glyph: point?.glyph, extra });
    if (window.matchMedia("(max-width: 960px)").matches) $("syn-panel").scrollIntoView({ behavior: "smooth" });
  }

  function linkChips(title, ids) {
    const block = node("section", "panel-block");
    block.append(node("h3", null, title));
    const chips = node("div", "chips");
    for (const linkId of ids) {
      const target = result.readings.items[linkId];
      if (!target) continue;
      chips.append(chip({ label: plain(target.title), onClick: () => open(linkId) }));
    }
    block.append(chips);
    return block;
  }

  /* ---------------- the home of the panel: tabs ---------------- */

  function home() {
    openId = null;
    wheel.highlight({});
    const container = $("syn-panel");
    const readings = result.readings;
    container.replaceChildren();
    container.append(node("p", "reading-kicker", readings.relationship_label));
    container.append(node("h2", "reading-title", `${result.names.a} & ${result.names.b}`));
    const summary = richText(readings.overview.type_intro, "p");
    summary.className = "reading-summary";
    container.append(summary);

    const tabs = node("div", "tabs");
    tabs.setAttribute("role", "tablist");
    for (const [key, title] of [["overview", "Overview"], ["aspects", "Aspects"], ["overlays", "House overlays"], ["degrees", "Degrees"]]) {
      const button = node("button", "tab", title);
      button.type = "button";
      button.setAttribute("role", "tab");
      button.setAttribute("aria-selected", String(tab === key));
      button.dataset.tab = key;
      button.addEventListener("click", () => { tab = key; home(); });
      tabs.append(button);
    }
    container.append(tabs);

    const body = node("div", "tab-body");
    if (tab === "overview") body.append(...overviewTab());
    if (tab === "aspects") body.append(...aspectsTab());
    if (tab === "overlays") body.append(...overlaysTab());
    if (tab === "degrees") body.append(...degreesTab());
    container.append(body);
    container.append(actions());
    container.append(node("p", "disclaimer", plain(readings.overview.framing)));
  }

  function overviewTab() {
    const overview = result.readings.overview;
    const blocks = [];
    for (const limitation of overview.limitations) {
      const banner = node("p", "note-banner", limitation);
      blocks.push(banner);
    }
    for (const category of overview.categories) {
      const details = node("details", `category${category.emphasised ? " category--emphasised" : ""}`);
      if (category.emphasised) details.open = true;
      const summary = node("summary", null, category.label);
      if (category.emphasised) summary.append(node("span", "badge", "emphasised"));
      details.append(summary);
      for (const paragraph of category.paragraphs) details.append(richText(paragraph));
      if (category.aspect_ids.length) {
        const chips = node("div", "chips");
        for (const id of category.aspect_ids.slice(0, 6)) {
          const aspect = result.synastry.aspects.find(a => a.id === id);
          chips.append(chip({
            label: `${aspect.from} ${aspect.glyph} ${aspect.to}`, extra: aspect.orb_formatted,
            tone: TONE_CLASS[TONE_OF[aspect.aspect]], aspected: true, onClick: () => open(id),
          }));
        }
        details.append(chips);
      }
      blocks.push(details);
    }
    if (overview.generational_count) {
      blocks.push(node("p", "note", `${overview.generational_count} generational contacts (outer planet to outer planet) `
        + "are left out of this overview: people born a few years apart share them."));
    }
    blocks.push(textBlock("About synastry", [overview.intro]));
    return blocks;
  }

  function aspectsTab() {
    const blocks = [node("p", "note", "Every contact between the two charts within the synastry orbs, tightest first. "
      + `${result.names.a}'s planet is named first.`)];
    const list = node("ul", "contact-list");
    for (const aspect of result.synastry.aspects) {
      const item = node("li");
      const button = node("button", `contact contact--${TONE_CLASS[TONE_OF[aspect.aspect]]}`);
      button.type = "button";
      button.dataset.id = aspect.id;
      button.append(
        node("span", "contact-name", `${result.names.a}'s ${aspect.from} ${aspect.glyph} ${result.names.b}'s ${aspect.to}`),
        node("span", "contact-meta", `${aspect.aspect} · ${aspect.a_position} / ${aspect.b_position} · orb ${aspect.orb_formatted}`
          + (aspect.generational ? " · generational" : "") + (aspect.certainty === "uncertain" ? " · uncertain" : "")),
      );
      button.addEventListener("click", () => open(aspect.id));
      item.append(button);
      list.append(item);
    }
    blocks.push(list);
    return blocks;
  }

  function overlaysTab() {
    const blocks = [richText(result.readings.overlay_explain)];
    for (const [key, giver, receiver] of [["a_in_b", "a", "b"], ["b_in_a", "b", "a"]]) {
      const section = node("section", "panel-block");
      section.append(node("h3", null, `${result.names[giver]}'s planets in ${result.names[receiver]}'s houses`));
      const overlay = result.synastry.overlays[key];
      if (!overlay.available) {
        section.append(richText(result.readings.overlays_unavailable[key]));
      } else {
        const list = node("ul", "contact-list");
        for (const item of overlay.items) {
          const li = node("li");
          const button = node("button", "contact");
          button.type = "button";
          button.dataset.id = item.id;
          button.append(node("span", "contact-name", `${item.name} → house ${item.house}`),
                        node("span", "contact-meta", item.position + (item.uncertain ? " · uncertain" : "")));
          button.addEventListener("click", () => open(item.id));
          li.append(button);
          list.append(li);
        }
        section.append(list);
      }
      blocks.push(section);
    }
    return blocks;
  }

  function degreesTab() {
    const degrees = result.readings.degrees;
    const blocks = [];
    const near = node("section", "panel-block");
    near.append(node("h3", null, "Exact and near-exact contacts (within 1°)"));
    if (!degrees.near_exact.length) near.append(node("p", "note", "None within 1°."));
    for (const item of degrees.near_exact) {
      const button = node("button", "contact");
      button.type = "button";
      button.append(node("span", "contact-name", item.text));
      button.addEventListener("click", () => open(item.aspect_id));
      near.append(button);
    }
    blocks.push(near);

    const shared = node("section", "panel-block");
    shared.append(node("h3", null, "Same degree number in both charts"));
    shared.append(node("p", "note", "Matching degree numbers are only a real connection when the two points also "
      + "form an aspect. Otherwise they matter only under degree theory, and are labelled as such."));
    if (!degrees.shared_degree.length) shared.append(node("p", "note", "No shared degree numbers between the main points."));
    for (const item of degrees.shared_degree) {
      const card = node("div", `degree-card${item.is_aspect ? " degree-card--aspect" : ""}`);
      card.append(node("strong", null, item.title), node("span", "badge", item.is_aspect ? "also an aspect" : "degree theory only"));
      card.append(richText(item.text));
      if (item.aspect_id) {
        const link = node("button", "link-button", "Open the aspect");
        link.type = "button";
        link.addEventListener("click", () => open(item.aspect_id));
        card.append(link);
      }
      shared.append(card);
    }
    blocks.push(shared);

    const emphasised = node("section", "panel-block");
    emphasised.append(node("h3", null, "Contacts on emphasised degrees"));
    if (!degrees.emphasised_degree.length) emphasised.append(node("p", "note", "No near-exact contact falls on a critical, anaretic or initial degree."));
    for (const item of degrees.emphasised_degree) {
      const button = node("button", "contact");
      button.type = "button";
      button.append(node("span", "contact-name", plain(item.text)));
      button.addEventListener("click", () => open(item.aspect_id));
      emphasised.append(button);
    }
    blocks.push(emphasised);
    return blocks;
  }

  function actions() {
    const bar = node("div", "panel-actions");
    const transitsButton = node("button", "link-button", "Relationship transits for these two →");
    transitsButton.type = "button";
    transitsButton.addEventListener("click", () => ctx.navigate("relationship-transits"));
    bar.append(transitsButton);

    const a = people.get(request.a), b = people.get(request.b);
    const save = node("button", "link-button", "Save this comparison");
    save.type = "button";
    const status = node("span", "note");
    save.addEventListener("click", async () => {
      if (!people.user()) {
        status.textContent = "Sign in under My Saved Charts to save comparisons.";
        return;
      }
      if (a?.source !== "account" || b?.source !== "account") {
        status.textContent = "Save both people to your account first (My Saved Charts), then save the comparison.";
        return;
      }
      try {
        const typeLabel = types.find(t => t.key === rtype)?.label || rtype;
        await account.addComparison({ chart_a: a.id, chart_b: b.id, relationship_type: rtype,
                                      label: `${a.name} + ${b.name} (${typeLabel})` });
        status.textContent = "Saved. Find it under My Saved Charts.";
        ctx.comparisonsChanged?.();
      } catch (failure) {
        status.textContent = failure.message;
      }
    });
    bar.append(save, status);
    return bar;
  }

  /* ---------------- entry points from other views ---------------- */

  function setPair({ a, b, type }) {
    if (a) pickerA.set(a);
    if (b) pickerB.set(b);
    if (type) {
      rtype = type;
      const radio = root.querySelector(`input[name="syn-type"][value="${type}"]`);
      if (radio) radio.checked = true;
    }
  }

  return {
    show() {
      if (ctx.pair && !result) setPair(ctx.pair);
    },
    openComparison({ a, b, type }) {
      setPair({ a, b, type });
      return compare();
    },
    setPair,
    // For tests and debugging: the latest response and the type on screen.
    state: () => ({ result, rtype, request }),
  };
}

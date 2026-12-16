/* views/reltransits.js — the current sky against two charts and their synastry.
 *
 * Every item says what it touches: one person's chart, a contact between
 * the two charts (one end or both), or the same planet touching both charts
 * without a contact between those points. */

import { calculateRelationshipTransits } from "../api.js";
import { richText, setGlossary } from "../glossary.js";
import { node } from "../panel.js";
import * as people from "../people.js";
import { busy, createPicker, createReadingPanel, formatWhen, localInputValue, toUtcIso } from "../ui.js";

const SCOPE = { synastry: "a contact between your charts", both: "both charts", one: "one chart" };

export function createRelationshipTransitsView(root, ctx) {
  root.innerHTML = `
    <header class="view-head">
      <p class="eyebrow">Relationship transits</p>
      <h1 class="display">The sky around a connection</h1>
      <p class="lede">How the current sky meets two charts, and whether it touches the contacts between them.
        A way to reflect on the climate around a relationship, not to predict what happens in it.</p>
    </header>
    <form class="card setup" id="rt-setup" novalidate>
      <div class="setup-people" id="rt-pickers"></div>
      <div class="field">
        <label for="rt-when">Date and time <span class="hint">your local time</span></label>
        <input type="datetime-local" id="rt-when">
      </div>
      <p class="form-error" id="rt-error" role="alert"></p>
      <button type="submit" class="button button--primary" id="rt-go">Show relationship transits</button>
    </form>
    <div class="results" id="rt-results" hidden>
      <p class="results-when" id="rt-at"></p>
      <div class="stage-layout stage-layout--lists">
        <section class="rt-lists" id="rt-lists" aria-label="Relationship transits"></section>
        <aside class="panel" id="rt-panel" tabindex="-1" aria-live="polite"></aside>
      </div>
    </div>`;

  const $ = id => root.querySelector(`#${id}`);
  const pickerA = createPicker($("rt-pickers"), { label: "Person A", id: "rt-a" });
  const pickerB = createPicker($("rt-pickers"), { label: "Person B", id: "rt-b" });
  const panel = createReadingPanel($("rt-panel"));
  let result = null;

  $("rt-when").value = localInputValue(new Date());
  $("rt-setup").addEventListener("submit", event => { event.preventDefault(); run(); });

  async function run() {
    const error = $("rt-error");
    error.textContent = "";
    const a = pickerA.get(), b = pickerB.get();
    if (!a || !b || a === b) {
      error.textContent = "Choose two different people.";
      return;
    }
    const done = busy($("rt-go"), "Calculating…");
    try {
      result = await calculateRelationshipTransits({
        a: people.personPayload(a), b: people.personPayload(b), at: toUtcIso($("rt-when").value),
      });
      ctx.pair = { ...(ctx.pair || {}), a, b };
      setGlossary(result.glossary);
      $("rt-results").hidden = false;
      $("rt-at").textContent = `Sky at ${formatWhen(result.at)} (your time) · ${result.names.a} and ${result.names.b}`;
      renderLists();
      panel.showHome(home);
    } catch (failure) {
      error.textContent = failure.message;
    } finally {
      done();
    }
  }

  function reading(id) {
    const [owner] = id.split(":");
    return result[owner]?.readings[id];
  }

  function open(id) {
    const item = reading(id);
    if (!item) return;
    const owner = id.split(":")[0];
    panel.show(item, { kicker: `Transit to ${result.names[owner]}'s chart` });
    $("rt-panel").scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  function transitButton(id, extraBadge) {
    const item = reading(id);
    const button = node("button", "contact");
    button.type = "button";
    button.dataset.id = id;
    button.append(node("span", "contact-name", item.title));
    const meta = node("span", "contact-meta", item.subtitle);
    if (extraBadge) meta.append(" ", node("span", "badge", extraBadge));
    button.append(meta);
    button.addEventListener("click", () => open(id));
    return button;
  }

  function renderLists() {
    const lists = $("rt-lists");
    const rel = result.relationship;
    lists.replaceChildren();

    const themes = node("section", "card rt-section");
    themes.append(node("h2", null, "Possible shared themes"));
    themes.append(richText(rel.intro));
    if (!rel.themes.length) themes.append(node("p", "note", "No slow or personal-planet themes stand out right now."));
    for (const theme of rel.themes) {
      const card = node("div", `theme-card theme-card--${theme.scope}`);
      card.append(node("strong", null, theme.label), node("span", "badge", SCOPE[theme.scope]));
      card.append(node("p", null, theme.text));
      card.append(node("p", "note", `Comes from: ${theme.where.join("; ")}.`));
      themes.append(card);
    }
    lists.append(themes);

    const synastry = node("section", "card rt-section");
    synastry.append(node("h2", null, "Transits touching a contact between your charts"));
    if (!rel.synastry.length) synastry.append(node("p", "note", "None of the current transits touch a synastry contact."));
    for (const item of rel.synastry) {
      const card = node("div", `activation${item.both_ends ? " activation--both" : ""}`);
      card.append(node("strong", null, item.title),
                  node("span", "badge", item.both_ends ? "both ends activated" : "one end activated"));
      card.append(richText(item.text));
      const buttons = node("div", "contact-list");
      for (const id of item.transit_ids) buttons.append(transitButton(id));
      card.append(buttons);
      synastry.append(card);
    }
    lists.append(synastry);

    if (rel.shared.length) {
      const shared = node("section", "card rt-section");
      shared.append(node("h2", null, "Same planet, both charts (no contact between those points)"));
      for (const item of rel.shared) {
        const card = node("div", "activation");
        card.append(richText(item.text));
        const buttons = node("div", "contact-list");
        for (const id of item.transit_ids) buttons.append(transitButton(id));
        card.append(buttons);
        shared.append(card);
      }
      lists.append(shared);
    }

    for (const owner of ["a", "b"]) {
      const section = node("details", "card rt-section");
      section.append(node("summary", null, `Transits to ${result.names[owner]}'s chart only (${rel.individual[owner].length})`));
      section.append(node("p", "note", `Personal themes for ${result.names[owner]}. Marked when the same transit also touches a synastry contact.`));
      const list = node("div", "contact-list");
      for (const item of rel.individual[owner]) {
        list.append(transitButton(item.transit_id, item.in_synastry ? "also in synastry" : null));
      }
      section.append(list);
      lists.append(section);
    }
  }

  function home() {
    const container = $("rt-panel");
    container.replaceChildren(node("p", "reading-kicker", "How to read this"));
    container.append(node("h2", "reading-title", "Three kinds of activation"));
    container.append(richText(`One chart: a transit to ${result.names.a}'s or ${result.names.b}'s chart only. A personal theme that may be felt in the relationship.`));
    container.append(richText("A contact between your charts: the transit touches a planet that is part of a synastry contact. When the same moving planet touches both ends, it's the most direct relationship activation."));
    container.append(richText("Same planet, both charts: a shared backdrop, without a link between those two points."));
    container.append(node("p", "disclaimer", result.relationship.framing));
  }

  return {
    show() {
      if (ctx.pair && !pickerA.get() && !pickerB.get()) {
        pickerA.set(ctx.pair.a);
        pickerB.set(ctx.pair.b);
      }
    },
    state: () => ({ result }),
  };
}

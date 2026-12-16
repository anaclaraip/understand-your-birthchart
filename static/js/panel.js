/* panel.js — the contextual reading panel.
 *
 * It renders any reading the server sends (a planet, sign, house, aspect or
 * planet pair) with one component: a title, a one-line summary, then the
 * sections as steps that open one at a time, so nobody faces a wall of text.
 * It never writes interpretation itself; every sentence comes from the
 * readings in the chart response.
 */

import { plain, richText } from "./glossary.js";

const LETTERS = "ABCDEFGH";
const KIND_LABEL = { sign: "Zodiac sign", house: "House", aspect: "Aspect", pair: "Planet pair" };
const TONE = { Conjunction: "blend", Trine: "harmony", Sextile: "harmony", Square: "tension", Opposition: "tension" };
const MIRRORS = new Set(["south_node", "descendant", "imum_coeli"]);

export function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined && text !== null) element.textContent = text;
  return element;
}

export function chip({ glyph, label, extra, onClick, pressed, tone, aspected }) {
  const button = node("button", "chip");
  button.type = "button";
  if (aspected) button.classList.add("chip--aspected");
  if (tone) button.classList.add(`chip--${tone}`);
  if (pressed !== undefined) button.setAttribute("aria-pressed", String(pressed));
  if (glyph) button.append(node("span", "chip-glyph", glyph + "\uFE0E"));
  button.append(label);
  if (extra) button.append(node("span", "chip-aspect", extra));
  button.addEventListener("click", onClick);
  return button;
}

/* The sections, as steps A, B, C... Only the first is open to begin with. */
export function steps(sections, { openFirst = true, openKey = null } = {}) {
  const wrapper = node("div", "steps");
  const items = sections.map((section, index) => {
    const details = node("details", "step");
    if (openKey ? section.key === openKey : (openFirst && index === 0)) details.open = true;
    const summary = node("summary");
    summary.append(node("span", "step-letter", LETTERS[index]), plain(section.label));
    const body = node("div", "step-body");
    for (const paragraph of section.paragraphs) body.append(richText(paragraph));
    details.append(summary, body);
    return details;
  });
  items.forEach((details, index) => {
    const next = items[index + 1];
    if (!next) return;
    const button = node("button", "link-button step-next", `Next: ${plain(sections[index + 1].label)} →`);
    button.type = "button";
    button.addEventListener("click", () => {
      details.open = false;
      next.open = true;
      next.querySelector("summary").focus();
      next.scrollIntoView({ block: "nearest", behavior: "smooth" });
    });
    details.querySelector(".step-body").append(button);
  });
  wrapper.append(...items);
  return wrapper;
}

export function header(reading, kicker, glyph) {
  const fragment = document.createDocumentFragment();
  fragment.append(node("p", "reading-kicker", kicker));
  const title = node("h2", "reading-title");
  if (glyph) title.append(node("span", "glyph", glyph + "\uFE0E"));
  title.append(reading.title);
  fragment.append(title);
  if (reading.subtitle) fragment.append(node("p", "reading-subtitle", reading.subtitle));
  if (reading.summary) {
    const summary = richText(reading.summary, "p");
    summary.className = "reading-summary";
    fragment.append(summary);
  }
  return fragment;
}


export function createPanel(container, { onSelect, onBack, onOverview }) {
  let chart = null;

  const pointsById = () => Object.fromEntries([...chart.bodies, ...chart.angles].map(p => [p.id, p]));

  function navigation(canGoBack) {
    const nav = node("div", "panel-nav");
    const back = node("button", "link-button", "← Back");
    back.type = "button";
    back.disabled = !canGoBack;
    back.style.visibility = canGoBack ? "visible" : "hidden";
    back.addEventListener("click", onBack);
    const overview = node("button", "link-button", "Chart overview");
    overview.type = "button";
    overview.addEventListener("click", onOverview);
    nav.append(back, overview);
    return nav;
  }

  /* "How does this planet relate to…": one chip per other point. */
  function relationships(pointId) {
    const points = pointsById();
    const block = node("section", "panel-block");
    block.append(node("h3", null, `How ${points[pointId].name} relates to…`));
    block.append(node("p", "note", "Pick any other point. Highlighted ones form an aspect; the rest show their distance and why it isn't one."));
    const chips = node("div", "chips");
    for (const other of [...chart.bodies, ...chart.angles]) {
      if (other.id === pointId || MIRRORS.has(other.id)) continue;
      const key = [pointId, other.id].sort().join("__");
      const pair = chart.readings.pairs[key];
      if (!pair) continue;
      const aspect = pair.aspect_id ? chart.aspects.find(a => a.id === pair.aspect_id) : null;
      chips.append(chip({
        glyph: other.glyph,
        label: other.name,
        extra: aspect ? `${aspect.glyph} ${aspect.orb}°` : null,
        tone: aspect ? TONE[aspect.aspect] : null,
        aspected: Boolean(aspect),
        onClick: () => onSelect(key),
      }));
    }
    block.append(chips);
    return block;
  }

  function linkedChips(title, ids) {
    const items = chart.readings.items;
    const points = pointsById();
    const unique = [...new Set(ids)].filter(id => items[id] || points[id]);
    if (!unique.length) return null;
    const block = node("section", "panel-block");
    block.append(node("h3", null, title));
    const chips = node("div", "chips");
    for (const id of unique) {
      const point = points[id];
      const reading = items[id];
      chips.append(chip({
        glyph: point ? point.glyph : null,
        label: point ? point.name : plain(reading.title),
        onClick: () => onSelect(id),
      }));
    }
    block.append(chips);
    return block;
  }

  function showReading(reading, { canGoBack, openKey = null }) {
    const points = pointsById();
    const point = points[reading.id];
    const kicker = reading.kind === "point" ? reading.group : KIND_LABEL[reading.kind];
    container.replaceChildren(navigation(canGoBack));
    container.append(header(reading, kicker, point ? point.glyph : null));
    container.append(steps(reading.sections, { openKey }));

    if (reading.kind === "point") {
      const placement = reading.links.filter(id => id.startsWith("sign_") || id.startsWith("house_"));
      const block = linkedChips("Explore its sign and house", placement);
      if (block) container.append(block);
      if (!MIRRORS.has(reading.id)) container.append(relationships(reading.id));
    } else if (reading.kind === "aspect" || reading.kind === "pair") {
      const block = linkedChips("The two points", reading.links);
      if (block) container.append(block);
    } else {
      const block = linkedChips(reading.kind === "sign" ? "Connected points and houses" : "Connected points", reading.links);
      if (block) container.append(block);
    }
    container.append(node("p", "disclaimer",
      "Astrology is a symbolic framework for reflection, not a scientific personality test or a prediction. Take what resonates."));
    container.scrollTop = 0;
  }

  /* The landing view: where to start and how to explore. */
  function showOverview() {
    const items = chart.readings.items;
    const points = pointsById();
    container.replaceChildren();
    container.append(node("p", "reading-kicker", "Your chart"));
    container.append(node("h2", "reading-title", "Welcome to your sky"));
    const when = chart.input.time_known
      ? `${chart.computation.local} (${chart.computation.utc_offset})`
      : `${chart.input.date}, time unknown`;
    container.append(node("p", "reading-summary",
      `This wheel is the sky as seen from ${chart.input.place || "your birthplace"} on ${when}. Start with the three placements most people know.`));

    const big = node("div", "big-three");
    for (const [id, role] of [["sun", "Who you are becoming"], ["moon", "What you need to feel okay"], ["ascendant", "How you meet the world"]]) {
      const card = node("button", "big-card");
      card.type = "button";
      const point = points[id];
      card.append(node("span", "glyph", point ? point.glyph + "\uFE0E" : "AC"));
      const title = node("strong", null, point ? `${point.name} in ${point.sign}` : "Rising sign: needs a birth time");
      card.append(title, node("span", null, role));
      if (point) card.addEventListener("click", () => onSelect(id));
      else card.disabled = true;
      big.append(card);
    }
    const bigBlock = node("section", "panel-block");
    const bigTitle = node("h3");
    bigTitle.append(richText("Your [[Big Three]]", "span"));
    bigBlock.append(bigTitle, big);
    container.append(bigBlock);

    const how = node("section", "panel-block");
    how.append(node("h3", null, "How to explore"));
    const list = node("ul", "howto");
    const tips = [
      ["☉", "Planets", "click any coloured disc to learn what it means, where it is, and how it connects."],
      ["♈", "Signs", "the outer ring. Each sign is a style: how a planet expresses itself."],
      chart.input.time_known
        ? ["4", "Houses", "the numbered sections. Each is an area of life: home, work, love…"]
        : ["4", "Houses", "need a birth time, so they're hidden in this chart."],
      ["—", "Lines", "aspects between planets: teal flows easily, coral creates friction, gold blends."],
    ];
    for (const [icon, title, text] of tips) {
      const item = node("li");
      item.append(node("span", "chip-glyph", icon + "\uFE0E"));
      const span = node("span");
      span.append(node("b", null, title), ` ${text}`);
      item.append(span);
      list.append(item);
    }
    how.append(list);
    container.append(how);

    const tight = chart.aspects.filter(a => a.weight === "major").slice(0, 3);
    if (tight.length) {
      const block = node("section", "panel-block");
      block.append(node("h3", null, "Your strongest connections"));
      const chips = node("div", "chips");
      for (const aspect of tight) {
        chips.append(chip({
          label: `${aspect.from} ${aspect.glyph} ${aspect.to}`,
          extra: `${aspect.orb}°`,
          tone: TONE[aspect.aspect],
          aspected: true,
          onClick: () => onSelect(aspect.id),
        }));
      }
      block.append(chips);
      container.append(block);
    }

    const balance = node("section", "panel-block");
    const balanceTitle = node("h3");
    balanceTitle.append(richText("Balance of [[element]]s", "span"));
    balance.append(balanceTitle);
    const rows = node("div", "balance");
    const colours = { Fire: "var(--fire)", Earth: "var(--earth)", Air: "var(--air)", Water: "var(--water)" };
    for (const [name, count] of Object.entries(chart.balance.elements)) {
      const row = node("div", "balance-row");
      const label = richText(`[[${name}]]`, "span");
      const track = node("span", "balance-track");
      const fill = node("span", "balance-fill");
      fill.style.width = `${(count / chart.balance.total) * 100}%`;
      fill.style.setProperty("--el", colours[name]);
      track.append(fill);
      row.append(label, track, node("span", null, String(count)));
      rows.append(row);
    }
    balance.append(rows);
    balance.append(richText(chart.readings.overview.balance, "p"));
    balance.lastChild.className = "note";
    container.append(balance);

    container.append(node("p", "disclaimer",
      "Astrology is a symbolic framework for reflection, not a scientific personality test or a prediction. The positions are real astronomy; the meanings are tradition."));
    container.scrollTop = 0;
  }

  return {
    setChart(data) { chart = data; },
    showReading,
    showOverview,
  };
}

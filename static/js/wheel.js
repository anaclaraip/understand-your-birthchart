/* wheel.js — draws the chart wheel as SVG and reports clicks.
 *
 * Every mark on the wheel comes from the calculated chart: signs, house
 * cusps, angles, planet positions and aspect lines. The only liberty taken
 * is spacing glyphs apart when planets are within a few degrees, and a thin
 * marker line always points back to each one's true position.
 *
 * This file knows geometry and nothing about astrology's meanings.
 */

export const SVG_NS = "http://www.w3.org/2000/svg";
export const C = 500;   // centre of the 1000×1000 viewBox
const R = {
  outer: 490, signIn: 420, signGlyph: 455, tick: 412, tickLong: 403,
  houseOut: 400, houseNumber: 382, houseIn: 364,
  planet: 322, planetDegree: 284, aspect: 262,
};
export const SIGNS = ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra",
               "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"];
export const SIGN_GLYPHS = ["♈", "♉", "♊", "♋", "♌", "♍", "♎", "♏", "♐", "♑", "♒", "♓"];
export const ELEMENTS = ["fire", "earth", "air", "water"];

// Each body gets its own colour so it's recognisable at a glance.
export const BODY_COLOURS = {
  sun: ["#ffe08a", "#e9a93a"], moon: ["#f4f6fa", "#aeb6c6"], mercury: ["#d6deea", "#8f9db4"],
  venus: ["#ffd3dc", "#d98aa0"], mars: ["#ff9a7f", "#c9452f"], jupiter: ["#ffcf98", "#cf8a3f"],
  saturn: ["#eadbb0", "#a99258"], uranus: ["#b4f1f5", "#4fb2c0"], neptune: ["#a9bcff", "#4d68d8"],
  pluto: ["#d2bcf5", "#7c5bb4"], chiron: ["#b5ead2", "#4f9e7f"],
  north_node: ["#e6e9f1", "#9aa3b8"], south_node: ["#b9bfcd", "#6d7487"],
};
export const ASPECT_TONE = {
  Conjunction: "blend", Trine: "harmony", Sextile: "harmony", Square: "tension", Opposition: "tension",
  Quincunx: "tension", Semisextile: "harmony", Semisquare: "tension", Sesquiquadrate: "tension",
};

const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

export function el(tag, attributes = {}, text = null) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  if (text !== null) node.textContent = text;
  return node;
}

export const norm = degrees => ((degrees % 360) + 360) % 360;

/*
 * Chart wheels put the Ascendant at 9 o'clock with the zodiac running
 * anticlockwise, which places the houses in their traditional order.
 */
export function pointAt(longitude, radius, ascendant) {
  const radians = ((180 + norm(longitude - ascendant)) * Math.PI) / 180;
  return { x: C + radius * Math.cos(radians), y: C - radius * Math.sin(radians) };
}

/* A ring segment between two longitudes and two radii. */
export function arcPath(start, end, inner, outer, ascendant) {
  const span = norm(end - start) || 360;
  const large = span > 180 ? 1 : 0;
  const a = pointAt(start, outer, ascendant), b = pointAt(start + span, outer, ascendant);
  const c = pointAt(start + span, inner, ascendant), d = pointAt(start, inner, ascendant);
  // Increasing longitude runs anticlockwise on screen: sweep-flag 0 outward, 1 back.
  return `M${a.x} ${a.y} A${outer} ${outer} 0 ${large} 0 ${b.x} ${b.y}`
    + ` L${c.x} ${c.y} A${inner} ${inner} 0 ${large} 1 ${d.x} ${d.y} Z`;
}

export function line(from, to, className) {
  return el("line", { x1: from.x, y1: from.y, x2: to.x, y2: to.y, class: className });
}

export function makeInteractive(node, id, label) {
  node.dataset.id = id;
  node.setAttribute("tabindex", "0");
  node.setAttribute("role", "button");
  node.setAttribute("aria-label", label);
}

/*
 * Spread glyphs that would overlap. Walk round the wheel from the Ascendant
 * and push each glyph forward until it has breathing room; nothing moves
 * more than it has to.
 */
export function displayPositions(points, ascendant, minimumGap = 8.5) {
  const ordered = [...points].sort((a, b) => norm(a.longitude - ascendant) - norm(b.longitude - ascendant));
  const display = new Map();
  let previous = null;
  for (const point of ordered) {
    let offset = norm(point.longitude - ascendant);
    if (previous !== null && offset - previous < minimumGap) offset = previous + minimumGap;
    display.set(point.id, norm(offset + ascendant));
    previous = offset;
  }
  return display;
}

export function createWheel(svg, { onSelect, onHover }) {
  let chart = null;
  let ascendant = 0;

  function draw(data, { animate = true } = {}) {
    chart = data;
    svg.replaceChildren();
    svg.classList.remove("is-focused");
    svg.classList.toggle("reveal", animate && !reduceMotion.matches);

    const timeKnown = chart.input.time_known;
    const asc = chart.angles.find(a => a.id === "ascendant");
    ascendant = asc ? asc.longitude : 0;

    const defs = el("defs");
    for (const [id, [light, dark]] of Object.entries(BODY_COLOURS)) {
      const gradient = el("radialGradient", { id: `body-${id}`, cx: "35%", cy: "30%", r: "75%" });
      gradient.append(el("stop", { offset: "0%", "stop-color": light }), el("stop", { offset: "100%", "stop-color": dark }));
      defs.append(gradient);
    }
    const glow = el("filter", { id: "soft-glow", x: "-50%", y: "-50%", width: "200%", height: "200%" });
    glow.append(el("feGaussianBlur", { stdDeviation: "6" }));
    defs.append(glow);
    svg.append(defs);

    const zodiac = el("g", { class: "layer-zodiac" });
    const houses = el("g", { class: "layer-houses" });
    const aspects = el("g", { class: "layer-aspects" });
    const planets = el("g", { class: "layer-planets" });
    svg.append(zodiac, houses, aspects, planets);

    /* --- zodiac ring: twelve clickable signs --- */
    SIGNS.forEach((sign, index) => {
      const group = el("g", { class: "sign-segment" });
      makeInteractive(group, `sign_${sign}`, `${sign}. Explore this sign.`);
      const element = ELEMENTS[index % 4];
      group.append(el("path", { d: arcPath(index * 30, index * 30 + 30, R.signIn, R.outer, ascendant), class: `el-${element}` }));
      const middle = pointAt(index * 30 + 15, R.signGlyph, ascendant);
      group.append(el("text", { x: middle.x, y: middle.y, class: `sign-glyph el-${element}` }, SIGN_GLYPHS[index] + "\uFE0E"));
      group.dataset.tip = sign;
      group.dataset.tipSub = `${element[0].toUpperCase()}${element.slice(1)} sign · click to explore`;
      zodiac.append(group);
      zodiac.append(line(pointAt(index * 30, R.outer, ascendant), pointAt(index * 30, R.signIn, ascendant), "sign-divider"));
    });
    for (const radius of [R.outer, R.signIn]) {
      zodiac.append(el("circle", { cx: C, cy: C, r: radius, class: "ring" }));
    }
    for (let degree = 0; degree < 360; degree += 1) {
      if (degree % 5) continue;
      zodiac.append(line(pointAt(degree, R.signIn, ascendant),
        pointAt(degree, degree % 10 === 0 ? R.tickLong : R.tick, ascendant),
        degree % 10 === 0 ? "tick tick--decade" : "tick"));
    }

    /* --- houses: clickable wedges, only when the birth time is known --- */
    if (timeKnown) {
      chart.houses.forEach((house, index) => {
        const next = chart.houses[(index + 1) % 12].longitude;
        const group = el("g", { class: "house-segment" });
        makeInteractive(group, house.id, `House ${house.number}. Explore this house.`);
        group.append(el("path", { d: arcPath(house.longitude, next, R.aspect, R.houseOut, ascendant) }));
        const middle = pointAt(house.longitude + norm(next - house.longitude) / 2, R.houseNumber, ascendant);
        group.append(el("text", { x: middle.x, y: middle.y, class: "house-number" }, String(house.number)));
        group.dataset.tip = `House ${house.number}`;
        group.dataset.tipSub = "click to explore";
        houses.append(group);
        houses.append(line(pointAt(house.longitude, R.houseOut, ascendant), pointAt(house.longitude, R.aspect, ascendant), "house-cusp"));
      });
      houses.append(el("circle", { cx: C, cy: C, r: R.houseOut, class: "ring ring--faint" }));
      houses.append(el("circle", { cx: C, cy: C, r: R.houseIn, class: "ring ring--faint" }));
    } else {
      const note = el("text", { x: C, y: C - 8, class: "center-note" }, "Birth time unknown:");
      const note2 = el("text", { x: C, y: C + 14, class: "center-note" }, "houses and angles hidden");
      houses.append(note, note2);
    }
    houses.append(el("circle", { cx: C, cy: C, r: R.aspect, class: "ring" }));

    /* --- aspect lines --- */
    const positions = Object.fromEntries([...chart.bodies, ...chart.angles].map(p => [p.id, p]));
    chart.aspects.forEach((aspect, order) => {
      const a = positions[aspect.from_id], b = positions[aspect.to_id];
      const from = pointAt(a.longitude, R.aspect, ascendant), to = pointAt(b.longitude, R.aspect, ascendant);
      const tone = ASPECT_TONE[aspect.aspect] || "blend";
      const group = el("g", {
        class: `aspect aspect--${tone}${aspect.certainty === "uncertain" ? " aspect--uncertain" : ""}`,
        tabindex: "-1",
      });
      makeInteractive(group, aspect.id, `${aspect.from} ${aspect.aspect} ${aspect.to}, orb ${aspect.orb} degrees`);
      group.setAttribute("tabindex", "-1");   // reachable from the panel instead; keeps tabbing manageable
      group.dataset.ends = `${aspect.from_id} ${aspect.to_id}`;
      group.dataset.tip = `${aspect.from} ${aspect.glyph} ${aspect.to}`;
      group.dataset.tipSub = `${aspect.aspect} · orb ${aspect.orb}° · click to explore`;
      if (aspect.aspect === "Conjunction" && Math.hypot(from.x - to.x, from.y - to.y) < 6) {
        // Exact conjunctions would be an invisible dot: draw a short arc instead.
        const visible = el("circle", { cx: from.x, cy: from.y, r: 7, class: "aspect-line" });
        group.append(el("circle", { cx: from.x, cy: from.y, r: 12, class: "aspect-hit" }), visible);
      } else {
        const visible = line(from, to, "aspect-line");
        const length = Math.hypot(from.x - to.x, from.y - to.y);
        visible.style.setProperty("--len", length.toFixed(1));
        visible.style.setProperty("--delay", `${(1.6 + order * 0.04).toFixed(2)}s`);
        group.append(line(from, to, "aspect-hit"), visible);
      }
      aspects.append(group);
    });

    /* --- angles (AC, MC, DC, IC) as labelled axes --- */
    for (const angle of chart.angles) {
      planets.append(line(pointAt(angle.longitude, R.outer + 2, ascendant), pointAt(angle.longitude, R.aspect, ascendant), "angle-line"));
    }

    /* --- planets and points --- */
    const display = displayPositions(chart.bodies, ascendant);
    const angleDisplay = new Map(chart.angles.map(a => [a.id, a.longitude]));
    const allPoints = [...chart.bodies, ...chart.angles];

    allPoints.forEach((point, order) => {
      const isAngle = point.kind === "angle";
      const shown = isAngle ? angleDisplay.get(point.id) : display.get(point.id);
      const radius = isAngle ? R.outer + 22 : R.planet;
      const centre = pointAt(shown, radius, ascendant);
      const group = el("g", { class: `planet${isAngle ? " planet--angle" : ""}` });
      makeInteractive(group, point.id,
        `${point.name} in ${point.sign}, ${point.formatted}${point.house && !isAngle ? `, house ${point.house}` : ""}. Explore.`);
      group.dataset.tip = `${point.name} in ${point.sign}${point.sign_uncertain ? " (or " + point.possible_signs.filter(s => s !== point.sign).join("/") + ")" : ""}`;
      group.dataset.tipSub = `${point.formatted}${point.house && !isAngle ? ` · house ${point.house}` : ""}${point.retrograde && point.kind === "planet" ? " · retrograde" : ""} · click to explore`;
      group.style.setProperty("--from-x", `${(C - centre.x).toFixed(1)}px`);
      group.style.setProperty("--from-y", `${(C - centre.y).toFixed(1)}px`);
      group.style.setProperty("--delay", `${(0.9 + order * 0.06).toFixed(2)}s`);
      group.style.transformBox = "fill-box";
      group.style.transformOrigin = "center";

      if (isAngle) {
        group.append(el("circle", { cx: centre.x, cy: centre.y, r: 19, class: "planet-halo" }));
        group.append(el("circle", { cx: centre.x, cy: centre.y, r: 16, fill: "rgba(10,15,29,.85)", stroke: "rgba(236,232,220,.5)" }));
        group.append(el("text", { x: centre.x, y: centre.y, class: "angle-label" }, point.glyph));
      } else {
        const big = point.id === "sun" || point.id === "moon";
        const size = big ? 23 : point.kind === "node" ? 15 : 19;
        const truePoint = pointAt(point.longitude, R.aspect, ascendant);
        group.append(line(truePoint, pointAt(shown, R.planet - size - 4, ascendant), "planet-marker"));
        group.append(el("circle", { cx: truePoint.x, cy: truePoint.y, r: 2.4, class: "planet-dot" }));
        if (big) {
          group.append(el("circle", { cx: centre.x, cy: centre.y, r: size + 6, fill: BODY_COLOURS[point.id][1], opacity: ".35", filter: "url(#soft-glow)" }));
        }
        group.append(el("circle", { cx: centre.x, cy: centre.y, r: size + 5, class: "planet-halo" }));
        group.append(el("circle", { cx: centre.x, cy: centre.y, r: size, fill: `url(#body-${point.id})`, class: "planet-body" }));
        group.append(el("text", { x: centre.x, y: centre.y + 1, class: "planet-glyph", "font-size": size * 1.15 }, point.glyph + "\uFE0E"));
        const degreePoint = pointAt(shown, R.planetDegree, ascendant);
        group.append(el("text", { x: degreePoint.x, y: degreePoint.y, class: "planet-degree" },
          `${point.degree}°${point.retrograde && point.kind === "planet" ? "℞" : ""}`));
      }
      planets.append(group);
    });

    if (svg.classList.contains("reveal")) {
      setTimeout(() => svg.classList.remove("reveal"), 4500);
    }
  }

  /* Highlight a selection: the ids that should stay lit. */
  function highlight({ selected = null, related = [], aspectIds = [] } = {}) {
    const keep = new Set(related);
    const lit = new Set(aspectIds);
    const focusing = Boolean(selected);
    svg.classList.toggle("is-focused", focusing && (keep.size > 0 || lit.size > 0));
    svg.querySelectorAll("[data-id]").forEach(node => {
      const id = node.dataset.id;
      node.classList.toggle("is-selected", id === selected);
      if (node.classList.contains("planet")) node.classList.toggle("is-related", keep.has(id));
      if (node.classList.contains("aspect")) node.classList.toggle("is-related", lit.has(id));
    });
  }

  /* --- events: one set of listeners for the whole wheel --- */
  const target = event => event.target instanceof Element ? event.target.closest("[data-id]") : null;

  svg.addEventListener("click", event => {
    const node = target(event);
    if (node) onSelect(node.dataset.id);
  });
  svg.addEventListener("keydown", event => {
    const node = target(event);
    if (node && (event.key === "Enter" || event.key === " ")) {
      event.preventDefault();
      onSelect(node.dataset.id);
    }
  });
  svg.addEventListener("pointermove", event => {
    const node = target(event);
    onHover(node ? { node, x: event.clientX, y: event.clientY } : null);
  });
  svg.addEventListener("pointerleave", () => onHover(null));
  svg.addEventListener("focusin", event => {
    const node = target(event);
    if (!node) return;
    const box = node.getBoundingClientRect();
    onHover({ node, x: box.left + box.width / 2, y: box.top });
  });
  svg.addEventListener("focusout", () => onHover(null));

  return { draw, highlight };
}

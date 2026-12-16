/* biwheel.js — two sets of positions on one wheel.
 *
 * Used for synastry (inner: person A, outer: person B) and for transits
 * (inner: the natal chart, outer: the sky at the chosen moment). The
 * houses are always the inner chart's. Lines are drawn only for the aspects
 * it is given, and inter-chart lines look different from the inner chart's
 * own aspects (which are hidden unless asked for).
 *
 * Every planet is placed at its calculated longitude with the same
 * projection as the single wheel (wheel.js); only glyphs are nudged apart
 * when crowded, with a marker line back to the true position.
 */

import {
  ASPECT_TONE, BODY_COLOURS, C, ELEMENTS, SIGNS, SIGN_GLYPHS, arcPath, displayPositions, el, line,
  makeInteractive, norm, pointAt,
} from "./wheel.js";

const R = {
  outer: 490, signIn: 432, signGlyph: 461,
  outerPlanet: 398, outerDegree: 366, outerBand: 345,
  houseOut: 345, houseNumber: 331, houseIn: 318,
  innerPlanet: 286, innerDegree: 252, aspect: 228,
};

export function createBiWheel(svg, { onSelect, onHover }) {
  let current = null;
  // Gradient ids must be unique in the whole document: two bi-wheels exist,
  // and url(#id) would otherwise resolve into the other (possibly hidden) one.
  const ns = `${svg.id || "bw"}-body`;

  function draw({ inner, outer, interAspects, innerAspects = [], showInnerAspects = false, labels = {} }) {
    current = { inner, outer };
    svg.replaceChildren();
    svg.classList.remove("is-focused");
    const innerAsc = inner.angles.find(a => a.id === "ascendant");
    const ascendant = innerAsc ? innerAsc.longitude : 0;

    const defs = el("defs");
    for (const [id, [light, dark]] of Object.entries(BODY_COLOURS)) {
      const gradient = el("radialGradient", { id: `${ns}-${id}`, cx: "35%", cy: "30%", r: "75%" });
      gradient.append(el("stop", { offset: "0%", "stop-color": light }), el("stop", { offset: "100%", "stop-color": dark }));
      defs.append(gradient);
    }
    svg.append(defs);

    const zodiac = el("g", { class: "layer-zodiac" });
    const houses = el("g", { class: "layer-houses" });
    const aspects = el("g", { class: "layer-aspects" });
    const planets = el("g", { class: "layer-planets" });
    svg.append(zodiac, houses, aspects, planets);

    /* zodiac */
    SIGNS.forEach((sign, index) => {
      const element = ELEMENTS[index % 4];
      const group = el("g", { class: "sign-segment sign-segment--static" });
      group.append(el("path", { d: arcPath(index * 30, index * 30 + 30, R.signIn, R.outer, ascendant), class: `el-${element}` }));
      const middle = pointAt(index * 30 + 15, R.signGlyph, ascendant);
      group.append(el("text", { x: middle.x, y: middle.y, class: `sign-glyph el-${element}` }, SIGN_GLYPHS[index] + "︎"));
      group.dataset.tip = sign;
      group.dataset.tipSub = `${element[0].toUpperCase()}${element.slice(1)} sign`;
      zodiac.append(group);
      zodiac.append(line(pointAt(index * 30, R.outer, ascendant), pointAt(index * 30, R.signIn, ascendant), "sign-divider"));
    });
    for (const radius of [R.outer, R.signIn, R.outerBand]) {
      zodiac.append(el("circle", { cx: C, cy: C, r: radius, class: "ring" }));
    }
    for (let degree = 0; degree < 360; degree += 5) {
      zodiac.append(line(pointAt(degree, R.signIn, ascendant), pointAt(degree, degree % 10 === 0 ? R.signIn - 9 : R.signIn - 5, ascendant),
        degree % 10 === 0 ? "tick tick--decade" : "tick"));
    }

    /* inner chart's houses */
    if (inner.input.time_known && inner.houses.length) {
      inner.houses.forEach((house, index) => {
        const next = inner.houses[(index + 1) % 12].longitude;
        const middle = pointAt(house.longitude + norm(next - house.longitude) / 2, R.houseNumber, ascendant);
        houses.append(el("text", { x: middle.x, y: middle.y, class: "house-number" }, String(house.number)));
        houses.append(line(pointAt(house.longitude, R.outerBand, ascendant), pointAt(house.longitude, R.aspect, ascendant), "house-cusp"));
      });
      houses.append(el("circle", { cx: C, cy: C, r: R.houseIn, class: "ring ring--faint" }));
      for (const angle of inner.angles) {
        houses.append(line(pointAt(angle.longitude, R.outerBand, ascendant), pointAt(angle.longitude, R.aspect, ascendant), "angle-line"));
      }
    } else {
      houses.append(el("text", { x: C, y: C - 8, class: "center-note" }, labels.innerNoTime || "Birth time unknown:"));
      houses.append(el("text", { x: C, y: C + 14, class: "center-note" }, "inner houses hidden"));
    }
    houses.append(el("circle", { cx: C, cy: C, r: R.aspect, class: "ring" }));

    /* aspect lines: the inner chart's own (optional, faint) then inter-chart */
    const innerById = Object.fromEntries([...inner.bodies, ...inner.angles].map(p => [p.id, p]));
    const outerById = Object.fromEntries([...outer.bodies, ...(outer.angles || [])].map(p => [p.id, p]));
    if (showInnerAspects) {
      for (const aspect of innerAspects) {
        const a = innerById[aspect.from_id], b = innerById[aspect.to_id];
        if (!a || !b) continue;
        const group = el("g", { class: `aspect aspect--natal aspect--${ASPECT_TONE[aspect.aspect] || "blend"}` });
        group.append(line(pointAt(a.longitude, R.aspect, ascendant), pointAt(b.longitude, R.aspect, ascendant), "aspect-line"));
        aspects.append(group);
      }
    }
    for (const aspect of interAspects) {
      const a = innerById[aspect.innerId], b = outerById[aspect.outerId];
      if (!a || !b) continue;
      const from = pointAt(a.longitude, R.aspect, ascendant), to = pointAt(b.longitude, R.aspect, ascendant);
      const tone = ASPECT_TONE[aspect.aspect] || "blend";
      const group = el("g", { class: `aspect aspect--inter aspect--${tone}${aspect.uncertain ? " aspect--uncertain" : ""}` });
      makeInteractive(group, aspect.id, aspect.label);
      group.setAttribute("tabindex", "-1");
      group.dataset.ends = `${aspect.innerKey} ${aspect.outerKey}`;
      group.dataset.tip = aspect.label;
      group.dataset.tipSub = `${aspect.aspect} · orb ${aspect.orbText} · click to explore`;
      if (Math.hypot(from.x - to.x, from.y - to.y) < 6) {
        group.append(el("circle", { cx: from.x, cy: from.y, r: 12, class: "aspect-hit" }),
                     el("circle", { cx: from.x, cy: from.y, r: 7, class: "aspect-line" }));
      } else {
        group.append(line(from, to, "aspect-hit"), line(from, to, "aspect-line"));
      }
      aspects.append(group);
    }

    /* planets: inner ring then outer ring */
    function ring(points, owner, planetRadius, degreeRadius, ownerLabel) {
      const bodies = points.filter(p => p.kind !== "angle");
      const display = displayPositions(bodies, ascendant, 9.5);
      const markerTo = owner === "outer" ? R.outerBand : R.aspect;
      for (const point of points) {
        const isAngle = point.kind === "angle";
        if (isAngle && owner === "inner") continue;  // drawn as axes above
        const shown = isAngle ? point.longitude : display.get(point.id);
        const key = `${owner === "inner" ? labels.innerPrefix : labels.outerPrefix}.${point.id}`;
        const centre = pointAt(shown, planetRadius, ascendant);
        const group = el("g", { class: `planet planet--${owner}${isAngle ? " planet--angle" : ""}` });
        makeInteractive(group, key, `${ownerLabel}: ${point.name} at ${point.formatted}. Explore.`);
        group.dataset.tip = `${ownerLabel}: ${point.name}`;
        group.dataset.tipSub = `${point.formatted}${point.house && !isAngle && owner === "inner" ? ` · house ${point.house}` : ""}`
          + `${point.retrograde && point.kind === "planet" ? " · retrograde" : ""} · click to explore`;
        const size = isAngle ? 13 : point.id === "sun" || point.id === "moon" ? 18 : point.kind === "node" ? 12 : 15;
        const truePoint = pointAt(point.longitude, markerTo, ascendant);
        group.append(line(truePoint, pointAt(shown, planetRadius + (owner === "outer" ? -size - 3 : -size - 3), ascendant), "planet-marker"));
        group.append(el("circle", { cx: truePoint.x, cy: truePoint.y, r: 2.2, class: "planet-dot" }));
        group.append(el("circle", { cx: centre.x, cy: centre.y, r: size + 5, class: "planet-halo" }));
        if (isAngle) {
          group.append(el("circle", { cx: centre.x, cy: centre.y, r: size, class: "planet-body owner-ring" }));
          group.append(el("text", { x: centre.x, y: centre.y, class: "angle-label angle-label--small" }, point.glyph));
        } else {
          group.append(el("circle", { cx: centre.x, cy: centre.y, r: size, fill: `url(#${ns}-${point.id})`, class: "planet-body owner-ring" }));
          group.append(el("text", { x: centre.x, y: centre.y + 1, class: "planet-glyph", "font-size": size * 1.15 }, point.glyph + "︎"));
          const degreePoint = pointAt(shown, degreeRadius, ascendant);
          group.append(el("text", { x: degreePoint.x, y: degreePoint.y, class: "planet-degree" },
            `${point.degree}°${point.retrograde && point.kind === "planet" ? "℞" : ""}`));
        }
        planets.append(group);
      }
    }
    ring([...inner.bodies, ...inner.angles], "inner", R.innerPlanet, R.innerDegree, labels.inner || "Inner");
    ring([...outer.bodies, ...(outer.angles || [])], "outer", R.outerPlanet, R.outerDegree, labels.outer || "Outer");
  }

  function highlight({ selected = null, related = [], aspectIds = [] } = {}) {
    const keep = new Set(related);
    const lit = new Set(aspectIds);
    svg.classList.toggle("is-focused", Boolean(selected) && (keep.size > 0 || lit.size > 0));
    svg.querySelectorAll("[data-id]").forEach(node => {
      const id = node.dataset.id;
      node.classList.toggle("is-selected", id === selected);
      if (node.classList.contains("planet")) node.classList.toggle("is-related", keep.has(id));
      if (node.classList.contains("aspect")) node.classList.toggle("is-related", lit.has(id));
    });
  }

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
    const node = event.target instanceof Element ? event.target.closest("[data-tip]") : null;
    onHover?.(node ? { node, x: event.clientX, y: event.clientY } : null);
  });
  svg.addEventListener("pointerleave", () => onHover?.(null));

  return { draw, highlight, current: () => current };
}

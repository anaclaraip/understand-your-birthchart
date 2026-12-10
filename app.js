/* ==========================================================================
   app.js

   Three jobs:
     1. collect the form values and POST them to /api/chart
     2. fill the data tables from the JSON that comes back
     3. draw the chart wheel as SVG, and make it interactive

   Nothing here calculates astrology. If you ever find yourself doing maths
   in this file beyond geometry, it belongs in chart.py instead.
   ========================================================================== */

// A handful of presets so you can try the thing without hunting coordinates.
const PRESETS = [
  { label: "Heilbronn, DE",  lat: 49.1427, lon: 9.2109,   tz: "Europe/Berlin" },
  { label: "Lisbon, PT",     lat: 38.7223, lon: -9.1393,  tz: "Europe/Lisbon" },
  { label: "Dublin, IE",     lat: 53.3498, lon: -6.2603,  tz: "Europe/Dublin" },
  { label: "São Paulo, BR",  lat: -23.5505, lon: -46.6333, tz: "America/Sao_Paulo" },
  { label: "Munich, DE",     lat: 48.1351, lon: 11.5820,  tz: "Europe/Berlin" },
  { label: "London, UK",     lat: 51.5074, lon: -0.1278,  tz: "Europe/London" },
  { label: "New York, US",   lat: 40.7128, lon: -74.0060, tz: "America/New_York" },
  { label: "Tokyo, JP",      lat: 35.6762, lon: 139.6503, tz: "Asia/Tokyo" },
];

// Geometry of the plate. All radii are in viewBox units, and the viewBox is
// 800x800, so the centre is (400, 400).
const CENTRE = 400;
const R = {
  outer:      392,
  signInner:  348,
  signGlyph:  370,
  tickShort:  340,
  tickLong:   332,
  planet:     303,
  planetDeg:  277,
  houseRing:  248,
  houseLabel: 264,
};

const SVG_NS = "http://www.w3.org/2000/svg";

let currentChart = null;

/* --------------------------------------------------------------------------
   Geometry
   -------------------------------------------------------------------------- */

/*
 * Convert a zodiac longitude into a point on the plate.
 *
 * Chart wheels are not drawn like maths diagrams. The Ascendant sits at the
 * left edge (9 o'clock) and longitude increases anticlockwise from there,
 * which puts the houses in their traditional order. The formula below does
 * exactly that: 180 + offset in standard maths degrees, with the y-axis
 * flipped because SVG counts y downwards.
 */
function pointAt(longitude, radius, ascendant) {
  const offset = (((longitude - ascendant) % 360) + 360) % 360;
  const radians = ((180 + offset) * Math.PI) / 180;
  return {
    x: CENTRE + radius * Math.cos(radians),
    y: CENTRE - radius * Math.sin(radians),
  };
}

/* A tiny helper so building SVG elements does not drown the drawing code. */
function svg(tag, attributes = {}, textContent = null) {
  const element = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attributes)) {
    element.setAttribute(key, value);
  }
  if (textContent !== null) element.textContent = textContent;
  return element;
}

function line(from, to, className) {
  return svg("line", { x1: from.x, y1: from.y, x2: to.x, y2: to.y, class: className });
}

/* --------------------------------------------------------------------------
   Drawing the wheel
   -------------------------------------------------------------------------- */

function drawWheel(chart) {
  const wheel = document.getElementById("wheel");
  wheel.replaceChildren();          // clear whatever was drawn before
  wheel.classList.remove("is-focused");

  const ascendant = chart.angles.find(a => a.name === "Ascendant").longitude;

  // Layers, drawn back to front. Grouping them means the aspect lines can
  // never end up painted over the planet glyphs.
  const structure = svg("g");
  const aspectLayer = svg("g");
  const planetLayer = svg("g");
  wheel.append(structure, aspectLayer, planetLayer);

  // --- rings ---
  for (const radius of [R.outer, R.signInner, R.houseRing]) {
    structure.append(svg("circle", {
      cx: CENTRE, cy: CENTRE, r: radius,
      class: radius === R.signInner ? "ring ring--faint" : "ring",
    }));
  }

  // --- degree ticks: one per degree, longer every ten ---
  for (let degree = 0; degree < 360; degree += 1) {
    const isDecade = degree % 10 === 0;
    const inner = isDecade ? R.tickLong : R.tickShort;
    structure.append(line(
      pointAt(degree, R.signInner, ascendant),
      pointAt(degree, inner, ascendant),
      isDecade ? "tick tick--decade" : "tick"
    ));
  }

  // --- the twelve signs ---
  const SIGN_GLYPHS = ["♈","♉","♊","♋","♌","♍","♎","♏","♐","♑","♒","♓"];
  for (let index = 0; index < 12; index += 1) {
    const boundary = index * 30;
    structure.append(line(
      pointAt(boundary, R.outer, ascendant),
      pointAt(boundary, R.signInner, ascendant),
      "sign-divider"
    ));

    // The glyph goes in the middle of its 30° slice.
    const middle = pointAt(boundary + 15, R.signGlyph, ascendant);
    structure.append(svg("text", {
      x: middle.x, y: middle.y + 9, class: "sign-glyph",
    }, SIGN_GLYPHS[index]));
  }

  // --- house cusps ---
  chart.houses.forEach((house, index) => {
    structure.append(line(
      pointAt(house.longitude, R.signInner, ascendant),
      pointAt(house.longitude, R.houseRing, ascendant),
      "house-cusp"
    ));

    // The number sits halfway between this cusp and the next one, which is
    // why we cannot just place it every 30°: houses are usually unequal.
    const next = chart.houses[(index + 1) % 12].longitude;
    const span = (((next - house.longitude) % 360) + 360) % 360;
    const middle = pointAt(house.longitude + span / 2, R.houseLabel, ascendant);
    structure.append(svg("text", {
      x: middle.x, y: middle.y + 4, class: "house-number",
    }, house.number));
  });

  // --- the four angles, drawn heavier because they carry the most weight ---
  const ANGLE_ABBREVIATIONS = {
    "Ascendant": "AC", "Descendant": "DC", "Midheaven": "MC", "Imum Coeli": "IC",
  };
  for (const angle of chart.angles) {
    structure.append(line(
      pointAt(angle.longitude, R.outer, ascendant),
      pointAt(angle.longitude, R.houseRing, ascendant),
      "angle-line"
    ));
    const label = pointAt(angle.longitude, R.outer - 14, ascendant);
    structure.append(svg("text", {
      x: label.x, y: label.y,
      class: "angle-label",
      "text-anchor": label.x < CENTRE ? "start" : "end",
    }, ANGLE_ABBREVIATIONS[angle.name]));
  }

  // --- aspect lines, drawn across the inner circle ---
  chart.aspects.forEach((aspect, index) => {
    const from = chart.bodies.find(b => b.name === aspect.from);
    const to = chart.bodies.find(b => b.name === aspect.to);

    const element = line(
      pointAt(from.longitude, R.houseRing, ascendant),
      pointAt(to.longitude, R.houseRing, ascendant),
      `aspect-line ${aspect.weight === "minor" ? "aspect-line--minor" : ""}`
    );
    element.dataset.index = index;
    aspectLayer.append(element);
  });

  // --- planets ---
  drawPlanets(planetLayer, chart, ascendant);
  attachHoverBehaviour(wheel, chart);
}

/*
 * Planets often sit within a degree or two of each other, and their glyphs
 * would overlap into an unreadable smudge. So we draw each glyph at a
 * *display* longitude that has been nudged apart, and draw a short marker
 * line back to its true position on the ring. Nothing is falsified — the
 * true degree is still printed under the glyph.
 */
function drawPlanets(layer, chart, ascendant) {
  const MINIMUM_SEPARATION = 7;   // degrees of visual breathing room

  const ordered = [...chart.bodies].sort((a, b) => {
    const aOffset = (((a.longitude - ascendant) % 360) + 360) % 360;
    const bOffset = (((b.longitude - ascendant) % 360) + 360) % 360;
    return aOffset - bOffset;
  });

  let previousDisplay = null;
  for (const body of ordered) {
    let display = body.longitude;
    if (previousDisplay !== null) {
      const gap = (((display - previousDisplay) % 360) + 360) % 360;
      if (gap < MINIMUM_SEPARATION) display = previousDisplay + MINIMUM_SEPARATION;
    }
    body._display = display % 360;
    previousDisplay = body._display;
  }

  for (const body of chart.bodies) {
    const group = svg("g", {
      class: `planet ${body.retrograde ? "planet--retrograde" : ""}`,
      tabindex: "0",
      role: "img",
      "aria-label": `${body.name} at ${body.formatted}, house ${body.house}`,
    });
    group.dataset.name = body.name;

    // marker from the true degree on the ring out to the glyph
    group.append(line(
      pointAt(body.longitude, R.houseRing, ascendant),
      pointAt(body._display, R.planet - 16, ascendant),
      "planet-marker"
    ));

    const glyphPoint = pointAt(body._display, R.planet, ascendant);
    group.append(svg("text", {
      x: glyphPoint.x, y: glyphPoint.y + 8, class: "planet-glyph",
    }, body.glyph));

    const degreePoint = pointAt(body._display, R.planetDeg, ascendant);
    group.append(svg("text", {
      x: degreePoint.x, y: degreePoint.y + 3, class: "planet-degree",
    }, `${body.degree}°${body.retrograde ? " ℞" : ""}`));

    layer.append(group);
  }
}

/*
 * The signature interaction: focusing a planet dims the plate and lights
 * only the aspects that planet makes, with the exact orbs printed below.
 * This is the difference between a decorative wheel and a readable one.
 */
function attachHoverBehaviour(wheel, chart) {
  const readout = document.getElementById("readout");
  const defaultText = "Hover a planet to trace its aspects.";

  function focusBody(name) {
    wheel.classList.add("is-focused");

    const related = chart.aspects
      .map((aspect, index) => ({ ...aspect, index }))
      .filter(aspect => aspect.from === name || aspect.to === name);

    const partners = new Set([name]);
    for (const aspect of related) {
      partners.add(aspect.from);
      partners.add(aspect.to);
    }

    wheel.querySelectorAll(".planet").forEach(planet => {
      planet.classList.toggle("is-active", partners.has(planet.dataset.name));
    });

    const litIndexes = new Set(related.map(a => a.index));
    wheel.querySelectorAll(".aspect-line").forEach(element => {
      element.classList.toggle("is-lit", litIndexes.has(Number(element.dataset.index)));
    });

    const body = chart.bodies.find(b => b.name === name);
    const header = `${body.name} · ${body.formatted} · house ${body.house}`
      + (body.retrograde ? " · retrograde" : "")
      + (body.dignities.length ? ` · ${body.dignities.join(", ")}` : "");

    const lines = related
      .sort((a, b) => a.orb - b.orb)
      .map(a => {
        const other = a.from === name ? a.to : a.from;
        return `${a.glyph} ${a.aspect} ${other} — orb ${a.orb}° (${a.phase})`;
      });

    readout.textContent = lines.length
      ? `${header}\n${lines.join("  ·  ")}`
      : `${header}\nNo aspects within orb — an unaspected body.`;
  }

  function clearFocus() {
    wheel.classList.remove("is-focused");
    wheel.querySelectorAll(".is-active").forEach(el => el.classList.remove("is-active"));
    wheel.querySelectorAll(".is-lit").forEach(el => el.classList.remove("is-lit"));
    readout.textContent = defaultText;
  }

  wheel.querySelectorAll(".planet").forEach(planet => {
    planet.addEventListener("mouseenter", () => focusBody(planet.dataset.name));
    planet.addEventListener("focus", () => focusBody(planet.dataset.name));
    planet.addEventListener("mouseleave", clearFocus);
    planet.addEventListener("blur", clearFocus);
  });

  readout.textContent = defaultText;
}

/* --------------------------------------------------------------------------
   Filling the tables
   -------------------------------------------------------------------------- */

function renderTables(chart) {
  document.getElementById("computation").textContent =
    `${chart.computation.utc}  ·  JD ${chart.computation.julian_day}\n`
    + `${chart.input.house_system} houses  ·  ${chart.computation.ephemeris}`;

  const bodiesBody = document.querySelector("#bodies-table tbody");
  bodiesBody.replaceChildren(...chart.bodies.map(body => {
    const row = document.createElement("tr");
    row.innerHTML = `
      <td>${body.glyph} ${body.name}</td>
      <td>${body.formatted}</td>
      <td>${body.house}</td>
      <td class="${body.retrograde ? "retrograde" : "dim"}">
        ${body.retrograde ? "℞ retro" : "direct"}
      </td>
      <td class="dignity">${body.dignities.join(", ") || "<span class='dim'>—</span>"}</td>`;
    return row;
  }));

  const housesBody = document.querySelector("#houses-table tbody");
  const cusps = [
    ...chart.angles.map(a => ({ label: a.name, formatted: a.formatted })),
    ...chart.houses.map(h => ({ label: `House ${h.number}`, formatted: h.formatted })),
  ];
  housesBody.replaceChildren(...cusps.map(cusp => {
    const row = document.createElement("tr");
    row.innerHTML = `<td>${cusp.label}</td><td>${cusp.formatted}</td>`;
    return row;
  }));

  document.getElementById("aspect-count").textContent = `(${chart.aspects.length})`;

  const aspectsBody = document.querySelector("#aspects-table tbody");
  aspectsBody.replaceChildren(...chart.aspects.map(aspect => {
    const row = document.createElement("tr");
    row.innerHTML = `
      <td>${aspect.from} – ${aspect.to}</td>
      <td>${aspect.glyph} ${aspect.aspect}</td>
      <td>${aspect.orb}°</td>
      <td class="dim">${aspect.phase}</td>
      <td><span class="strength-bar"
                style="--fill:${Math.round(aspect.strength * 100)}%"></span></td>`;
    return row;
  }));

  renderBalance(chart.balance);
}

function renderBalance(balance) {
  const container = document.getElementById("balance");
  container.replaceChildren();

  for (const group of [balance.elements, balance.modalities]) {
    for (const [name, count] of Object.entries(group)) {
      const row = document.createElement("div");
      row.className = "balance-row";
      row.innerHTML = `
        <span>${name}</span>
        <span class="balance-track">
          <span class="balance-fill"
                style="width:${(count / balance.total) * 100}%"></span>
        </span>
        <span>${count}</span>`;
      container.append(row);
    }
  }
}

/* --------------------------------------------------------------------------
   Wiring it together
   -------------------------------------------------------------------------- */

async function calculate() {
  const button = document.getElementById("calculate");
  const status = document.getElementById("status");

  button.disabled = true;
  status.removeAttribute("data-state");
  status.textContent = "Calculating…";

  const payload = {
    date: document.getElementById("date").value,
    time: document.getElementById("time").value,
    timezone: document.getElementById("timezone").value.trim(),
    latitude: document.getElementById("latitude").value,
    longitude: document.getElementById("longitude").value,
    house_system: document.getElementById("house-system").value,
    include_minor_aspects: document.getElementById("minor-aspects").checked,
  };

  try {
    const response = await fetch("/api/chart", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    const data = await response.json();

    // A 400 still returns valid JSON, so check the status before using it.
    if (!response.ok) throw new Error(data.error || "Request failed");

    currentChart = data;
    drawWheel(data);
    renderTables(data);
    status.textContent = `Done — ${data.aspects.length} aspects within orb.`;
  } catch (error) {
    status.dataset.state = "error";
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

async function loadHouseSystems() {
  const select = document.getElementById("house-system");
  try {
    const response = await fetch("/api/house-systems");
    const systems = await response.json();
    select.replaceChildren(...systems.map(system => {
      const option = document.createElement("option");
      option.value = system.key;
      option.textContent = system.name;
      return option;
    }));
  } catch {
    select.innerHTML = '<option value="placidus">Placidus</option>';
  }
}

function loadPresets() {
  const select = document.getElementById("preset");
  for (const [index, preset] of PRESETS.entries()) {
    const option = document.createElement("option");
    option.value = index;
    option.textContent = preset.label;
    select.append(option);
  }

  select.addEventListener("change", event => {
    const preset = PRESETS[event.target.value];
    if (!preset) return;
    document.getElementById("latitude").value = preset.lat;
    document.getElementById("longitude").value = preset.lon;
    document.getElementById("timezone").value = preset.tz;
  });
}

document.addEventListener("DOMContentLoaded", async () => {
  loadPresets();
  await loadHouseSystems();
  document.getElementById("calculate").addEventListener("click", calculate);
  calculate();   // draw something on first load rather than an empty plate
});

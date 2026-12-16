/* numbers.js — "The numbers": every raw figure behind the chart, for anyone
 * who wants to check the working. Carried over from the original calculator. */

function cell(tag, text) {
  const element = document.createElement(tag);
  element.textContent = text;
  return element;
}

function table(headings, rows) {
  const wrapper = document.createElement("div");
  wrapper.className = "table-scroll";
  const element = document.createElement("table");
  element.className = "data-table";
  const head = document.createElement("thead");
  const headRow = document.createElement("tr");
  headRow.append(...headings.map(h => cell("th", h)));
  head.append(headRow);
  const body = document.createElement("tbody");
  for (const row of rows) {
    const tr = document.createElement("tr");
    tr.append(...row.map(value => cell("td", value ?? "—")));
    body.append(tr);
  }
  element.append(head, body);
  wrapper.append(element);
  return wrapper;
}

export function renderNumbers(container, chart) {
  const c = chart.computation;
  const heading = text => cell("h3", text);
  const computation = cell("p", [
    `Local time   ${chart.input.time_known ? c.local : `${chart.input.date} (unknown; noon used)`}`,
    `Time zone    ${chart.input.timezone} · ${c.utc_offset}${c.daylight_saving ? " (daylight saving)" : ""}`,
    `UTC          ${c.utc}`,
    `Julian Day   ${c.julian_day}`,
    `Location     ${chart.input.latitude}°, ${chart.input.longitude}°`,
    `Houses       ${chart.input.house_system || "not calculated (no birth time)"}`,
    `Ephemeris    ${c.ephemeris}`,
  ].join("\n"));
  computation.className = "computation";

  container.replaceChildren(heading("Computation"), computation);

  if (chart.notes.length) {
    container.append(heading("Notes"));
    for (const note of chart.notes) container.append(cell("p", note.message));
  }

  container.append(heading("Positions"), table(
    ["Body", "Position", "Longitude", "House", "Speed °/day", "Motion", "Dignity"],
    chart.bodies.map(b => [
      `${b.glyph} ${b.name}`,
      b.formatted_precise + (b.sign_uncertain ? ` (day range ${b.day_range.join(" → ")})` : ""),
      `${b.longitude.toFixed(4)}°`,
      b.house ?? "—",
      b.speed.toFixed(4),
      b.retrograde ? "retrograde" : "direct",
      b.dignities.join(", ") || "—",
    ]),
  ));

  if (chart.angles.length) {
    container.append(heading("Angles and house cusps"), table(
      ["Point", "Position", "Longitude"],
      [
        ...chart.angles.map(a => [a.name, a.formatted_precise, `${a.longitude.toFixed(4)}°`]),
        ...chart.houses.map(h => [`House ${h.number}`, h.formatted_precise, `${h.longitude.toFixed(4)}°`]),
      ],
    ));
  }

  container.append(heading(`Aspects (${chart.aspects.length})`), table(
    ["Pair", "Aspect", "Exact", "Actual", "Orb", "Allowed", "Phase", "Certainty"],
    chart.aspects.map(a => [
      `${a.from} – ${a.to}`, `${a.glyph} ${a.aspect}`, `${a.exact_angle}°`, `${a.actual_angle}°`,
      `${a.orb_formatted} (${a.orb}°)`, `${a.allowed_orb}°`, a.phase ?? "—", a.certainty,
    ]),
  ));
}

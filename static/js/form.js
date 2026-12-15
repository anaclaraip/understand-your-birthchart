/* form.js — collecting birth data.
 *
 * The place field is an accessible combobox: it waits for a pause in typing,
 * asks our server (never a third party directly), and lists matches with
 * region and country so same-named cities can be told apart. Once a place is
 * chosen, the form shows which clock was in force there on that date, so
 * the user can see the historical time zone before anything is calculated.
 */

import { calculateChart, fetchHouseSystems, lookupTimezone, searchPlaces } from "./api.js";

const STORAGE_KEY = "natal:last-birth-data";
const $ = id => document.getElementById(id);

function formatCoordinates(latitude, longitude) {
  const lat = `${Math.abs(latitude).toFixed(2)}° ${latitude >= 0 ? "N" : "S"}`;
  const lon = `${Math.abs(longitude).toFixed(2)}° ${longitude >= 0 ? "E" : "W"}`;
  return `${lat}, ${lon}`;
}

function formatDate(isoDate) {
  const [y, m, d] = isoDate.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString(undefined, {
    day: "numeric", month: "long", year: "numeric", timeZone: "UTC",
  });
}

export function initForm({ onChart }) {
  const form = $("birth-form");
  const date = $("date"), time = $("time"), unknown = $("time-unknown");
  const placeInput = $("place"), list = $("place-list"), placeStatus = $("place-status");
  const confirm = $("place-confirm"), foldChoice = $("fold-choice");
  const latitude = $("latitude"), longitude = $("longitude"), houseSystem = $("house-system");
  const errorBox = $("form-error"), submit = $("reveal"), advanced = $("advanced");

  let place = null;          // { label, latitude, longitude, timezone }
  let options = [];
  let activeIndex = -1;
  let searchTimer = null, searchController = null, zoneController = null;

  /* ---------------- house systems ---------------- */
  fetchHouseSystems().then(systems => {
    houseSystem.replaceChildren(...systems.map(system => new Option(system.name, system.key)));
    restore();
  }).catch(() => {
    houseSystem.replaceChildren(new Option("Placidus", "placidus"));
    restore();
  });

  /* ---------------- birth time unknown ---------------- */
  function syncUnknown() {
    time.disabled = unknown.checked;
    $("time-unknown-note").hidden = !unknown.checked;
    if (unknown.checked) time.removeAttribute("aria-invalid");
    updateConfirmation();
  }
  unknown.addEventListener("change", syncUnknown);

  /* ---------------- combobox ---------------- */
  function closeList() {
    list.hidden = true;
    placeInput.setAttribute("aria-expanded", "false");
    placeInput.removeAttribute("aria-activedescendant");
    activeIndex = -1;
  }

  function renderOptions() {
    list.replaceChildren(...options.map((option, index) => {
      const item = document.createElement("li");
      item.id = `place-option-${index}`;
      item.setAttribute("role", "option");
      item.setAttribute("aria-selected", String(index === activeIndex));
      const name = document.createElement("span");
      name.className = "place-name";
      name.textContent = option.name;
      const meta = document.createElement("span");
      meta.className = "place-meta";
      meta.textContent = [option.region, option.country].filter(Boolean).join(", ")
        + `  ·  ${formatCoordinates(option.latitude, option.longitude)}`;
      item.append(name, meta);
      // mousedown, not click, so the input doesn't lose focus first
      item.addEventListener("mousedown", event => { event.preventDefault(); choose(index); });
      return item;
    }));
    list.hidden = options.length === 0;
    placeInput.setAttribute("aria-expanded", String(options.length > 0));
    if (activeIndex >= 0) {
      placeInput.setAttribute("aria-activedescendant", `place-option-${activeIndex}`);
      list.children[activeIndex]?.scrollIntoView({ block: "nearest" });
    }
  }

  function choose(index) {
    const option = options[index];
    if (!option) return;
    place = {
      label: option.label,
      latitude: option.latitude,
      longitude: option.longitude,
      timezone: option.timezone,
    };
    placeInput.value = option.label;
    placeInput.removeAttribute("aria-invalid");
    latitude.value = "";
    longitude.value = "";
    placeStatus.textContent = "";
    closeList();
    updateConfirmation();
  }

  async function runSearch(query) {
    searchController?.abort();
    searchController = new AbortController();
    placeStatus.textContent = "Searching…";
    try {
      const { results } = await searchPlaces(query, searchController.signal);
      options = results;
      activeIndex = results.length ? 0 : -1;
      placeStatus.textContent = results.length
        ? ""
        : "No places found. Try the city's name in English, or add the country after a comma.";
      renderOptions();
    } catch (error) {
      if (error.name === "AbortError") return;
      options = [];
      renderOptions();
      if (error.status === 503) {
        placeStatus.textContent = "City search is unavailable right now. You can enter coordinates under Advanced instead.";
        advanced.open = true;
      } else {
        placeStatus.textContent = error.message;
      }
    }
  }

  placeInput.addEventListener("input", () => {
    place = null;
    confirm.hidden = true;
    foldChoice.hidden = true;
    clearTimeout(searchTimer);
    const query = placeInput.value.trim();
    if (query.length < 2) {
      options = [];
      renderOptions();
      placeStatus.textContent = "";
      return;
    }
    searchTimer = setTimeout(() => runSearch(query), 280);
  });

  placeInput.addEventListener("keydown", event => {
    if (list.hidden && event.key === "ArrowDown" && options.length) {
      activeIndex = 0;
      renderOptions();
      event.preventDefault();
      return;
    }
    if (list.hidden) return;
    if (event.key === "ArrowDown") {
      activeIndex = (activeIndex + 1) % options.length;
      renderOptions();
      event.preventDefault();
    } else if (event.key === "ArrowUp") {
      activeIndex = (activeIndex - 1 + options.length) % options.length;
      renderOptions();
      event.preventDefault();
    } else if (event.key === "Enter") {
      if (activeIndex >= 0) {
        choose(activeIndex);
        event.preventDefault();
      }
    } else if (event.key === "Escape") {
      closeList();
    }
  });

  placeInput.addEventListener("blur", () => setTimeout(closeList, 120));

  /* ---------------- manual coordinates ---------------- */
  function manualCoordinates() {
    if (latitude.value === "" || longitude.value === "") return null;
    const lat = Number(latitude.value), lon = Number(longitude.value);
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) return null;
    return { lat, lon };
  }

  for (const input of [latitude, longitude]) {
    input.addEventListener("input", () => {
      if (manualCoordinates()) {
        place = null;
        placeInput.value = "";
        placeStatus.textContent = "";
      }
      updateConfirmation();
    });
  }

  function currentLocation() {
    const manual = manualCoordinates();
    if (manual) {
      return { label: `${formatCoordinates(manual.lat, manual.lon)}`, latitude: manual.lat, longitude: manual.lon, manual: true };
    }
    return place;
  }

  function currentFold() {
    return foldChoice.hidden ? 0 : Number(form.querySelector("input[name=fold]:checked")?.value || 0);
  }

  /* ---------------- confirmation of the clock in use ---------------- */
  async function updateConfirmation() {
    const location = currentLocation();
    if (!location) {
      confirm.hidden = true;
      foldChoice.hidden = true;
      return;
    }
    zoneController?.abort();
    zoneController = new AbortController();
    const query = {
      latitude: location.latitude,
      longitude: location.longitude,
      date: date.value || "",
      time: unknown.checked ? "12:00" : (time.value || "12:00"),
      fold: currentFold(),
    };
    try {
      const zone = await lookupTimezone(query, zoneController.signal);
      location.timezone = zone.timezone;
      const parts = [];
      const strong = document.createElement("strong");
      strong.textContent = location.label;
      parts.push(strong, ` · ${formatCoordinates(location.latitude, location.longitude)} · ${zone.timezone}`);
      if (zone.utc_offset && date.value) {
        parts.push(` · ${zone.utc_offset} on ${formatDate(date.value)}`
          + (zone.daylight_saving ? " (daylight saving time)" : " (standard time)"));
      }
      confirm.replaceChildren(...parts);

      const showFold = !unknown.checked && zone.time_status === "ambiguous";
      foldChoice.hidden = !showFold;
      if (!unknown.checked && zone.time_status === "nonexistent" && time.value) {
        const warn = document.createElement("span");
        warn.className = "warn";
        warn.textContent = `${time.value} didn't exist on that date here: the clocks jumped forward an hour. `
          + "Please double-check the birth record. If you continue, it's read as the time before the change.";
        confirm.append(warn);
      }
      confirm.hidden = false;
    } catch (error) {
      if (error.name !== "AbortError") {
        confirm.textContent = error.message;
        confirm.hidden = false;
      }
    }
  }

  date.addEventListener("change", updateConfirmation);
  time.addEventListener("change", updateConfirmation);

  /* ---------------- remember the last chart (this browser only) ---------------- */
  function save(payload) {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(payload)); } catch { /* private mode */ }
  }

  function restore() {
    let saved = null;
    try { saved = JSON.parse(localStorage.getItem(STORAGE_KEY)); } catch { /* ignore */ }
    if (!saved) return;
    date.value = saved.date || "";
    time.value = saved.time || "";
    unknown.checked = saved.time_known === false;
    if (saved.house_system) houseSystem.value = saved.house_system;
    if (saved.manual) {
      latitude.value = saved.latitude;
      longitude.value = saved.longitude;
    } else if (saved.place) {
      place = { label: saved.place, latitude: saved.latitude, longitude: saved.longitude, timezone: saved.timezone };
      placeInput.value = saved.place;
    }
    syncUnknown();
  }

  /* ---------------- submit ---------------- */
  function fail(message, field) {
    errorBox.textContent = message;
    if (field) {
      field.setAttribute("aria-invalid", "true");
      field.focus();
    }
  }

  form.addEventListener("submit", async event => {
    event.preventDefault();
    errorBox.textContent = "";
    for (const field of [date, time, placeInput]) field.removeAttribute("aria-invalid");

    if (!date.value) return fail("Please enter your date of birth.", date);
    if (!unknown.checked && !time.value) {
      return fail("Please enter your birth time, or tick “I don't know my birth time”.", time);
    }
    const location = currentLocation();
    if (!location) {
      return fail(placeInput.value.trim()
        ? "Please choose your birthplace from the suggestions list."
        : "Please enter your place of birth.", placeInput);
    }

    const payload = {
      date: date.value,
      time: unknown.checked ? null : time.value,
      time_known: !unknown.checked,
      latitude: location.latitude,
      longitude: location.longitude,
      timezone: location.timezone,
      house_system: houseSystem.value || "placidus",
      fold: currentFold(),
      place: location.label,
    };

    submit.disabled = true;
    submit.firstElementChild.textContent = "Calculating your sky…";
    try {
      const chart = await calculateChart(payload);
      save({ ...payload, manual: Boolean(location.manual) });
      onChart(chart);
    } catch (error) {
      fail(error.message);
    } finally {
      submit.disabled = false;
      submit.firstElementChild.textContent = "Reveal my sky";
    }
  });
}

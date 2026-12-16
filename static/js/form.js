/* form.js — collecting one person's birth data.
 *
 * createBirthForm() can be placed on the page more than once (the main form,
 * the "add a person" dialog, the edit dialog), so every element id carries a
 * prefix. The main form uses no prefix, so its ids are #date, #time, #place…
 *
 * The place field is an accessible combobox: it waits for a pause in typing,
 * asks our server (never a third party directly), and lists matches with
 * region and country so same-named cities can be told apart. Once a place is
 * chosen, the form shows which clock was in force there on that date, so
 * the historical time zone is visible before anything is calculated.
 *
 * Nothing typed here is stored anywhere unless the person chooses to save.
 */

import { fetchHouseSystems, lookupTimezone, searchPlaces } from "./api.js";

let houseSystemsPromise = null;
function houseSystems() {
  houseSystemsPromise ??= fetchHouseSystems().catch(() => [{ key: "placidus", name: "Placidus" }]);
  return houseSystemsPromise;
}

export function formatCoordinates(latitude, longitude) {
  const lat = `${Math.abs(latitude).toFixed(2)}° ${latitude >= 0 ? "N" : "S"}`;
  const lon = `${Math.abs(longitude).toFixed(2)}° ${longitude >= 0 ? "E" : "W"}`;
  return `${lat}, ${lon}`;
}

export function formatDate(isoDate) {
  const [y, m, d] = isoDate.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString(undefined, {
    day: "numeric", month: "long", year: "numeric", timeZone: "UTC",
  });
}

function markup(p, { submitLabel, nameLabel, namePlaceholder, showName }) {
  return `
    ${showName ? `
    <div class="field">
      <label for="${p}name">${nameLabel}</label>
      <input type="text" id="${p}name" maxlength="60" autocomplete="off" placeholder="${namePlaceholder}">
    </div>` : ""}
    <div class="field-row">
      <div class="field">
        <label for="${p}date">Date of birth</label>
        <input type="date" id="${p}date" required min="1800-01-01" max="2100-12-31">
      </div>
      <div class="field">
        <label for="${p}time">Time of birth <span class="hint">local clock time</span></label>
        <input type="time" id="${p}time" required>
      </div>
    </div>
    <div class="toggles">
      <label class="toggle"><input type="checkbox" id="${p}time-unknown"><span>I don't know the birth time</span></label>
      <label class="toggle"><input type="checkbox" id="${p}time-approx"><span>The time is approximate</span></label>
    </div>
    <p id="${p}time-unknown-note" class="note" hidden>
      That's fine. Planets will still be shown in their signs. Without a time, the Ascendant
      and the houses can't be calculated, and if the Moon changed sign that day both options are shown.
    </p>
    <div class="field combobox">
      <label for="${p}place">Place of birth</label>
      <input type="text" id="${p}place" autocomplete="off" spellcheck="false"
             placeholder="Start typing a city…"
             role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="${p}place-list">
      <ul id="${p}place-list" class="listbox" role="listbox" hidden></ul>
      <p id="${p}place-status" class="note" aria-live="polite"></p>
    </div>
    <div id="${p}place-confirm" class="confirm" hidden aria-live="polite"></div>
    <fieldset id="${p}fold-choice" class="fold" hidden>
      <legend>This clock time happened twice that night (the clocks went back). Which one?</legend>
      <label><input type="radio" name="${p}fold" value="0" checked> The first one, before the change</label>
      <label><input type="radio" name="${p}fold" value="1"> The second one, after the change</label>
    </fieldset>
    <details class="advanced" id="${p}advanced">
      <summary>Advanced: coordinates and house system</summary>
      <div class="field-row">
        <div class="field">
          <label for="${p}latitude">Latitude <span class="hint">north +, south −</span></label>
          <input type="number" id="${p}latitude" step="0.0001" min="-90" max="90" inputmode="decimal">
        </div>
        <div class="field">
          <label for="${p}longitude">Longitude <span class="hint">east +, west −</span></label>
          <input type="number" id="${p}longitude" step="0.0001" min="-180" max="180" inputmode="decimal">
        </div>
      </div>
      <p class="note">Typing coordinates replaces the place search. The time zone is still found for you.</p>
      <div class="field">
        <label for="${p}house-system">House system</label>
        <select id="${p}house-system"></select>
        <p class="note">Placidus is the modern default; Whole Sign is the oldest. They can place a planet in different houses.</p>
      </div>
    </details>
    <p id="${p}form-error" class="form-error" role="alert"></p>
    <button type="submit" id="${p}reveal" class="button button--primary"><span>${submitLabel}</span></button>`;
}

/*
 * onSubmit(payload) may be async; while it runs the button shows busyLabel.
 * The payload is exactly what the server's birth-data parser accepts, plus
 * name, place, country and time_accuracy.
 */
export function createBirthForm(form, {
  prefix = "", submitLabel = "Calculate", busyLabel = "Calculating…", onSubmit,
  showName = true, nameLabel = "Name or nickname", namePlaceholder = "e.g. Me, Alex, Mum", requireName = false,
}) {
  form.classList.add("form");
  form.noValidate = true;
  form.innerHTML = markup(prefix, { submitLabel, nameLabel, namePlaceholder, showName });
  const $ = id => form.querySelector(`#${prefix}${id}`);

  const nameInput = showName ? $("name") : null;
  const date = $("date"), time = $("time"), unknown = $("time-unknown"), approx = $("time-approx");
  const placeInput = $("place"), list = $("place-list"), placeStatus = $("place-status");
  const confirm = $("place-confirm"), foldChoice = $("fold-choice");
  const latitude = $("latitude"), longitude = $("longitude"), houseSystem = $("house-system");
  const errorBox = $("form-error"), submit = $("reveal"), advanced = $("advanced");

  let place = null;          // { label, country, latitude, longitude, timezone }
  let options = [];
  let activeIndex = -1;
  let searchTimer = null, searchController = null, zoneController = null;
  let pendingHouseSystem = null;

  houseSystems().then(systems => {
    houseSystem.replaceChildren(...systems.map(system => new Option(system.name, system.key)));
    if (pendingHouseSystem) houseSystem.value = pendingHouseSystem;
  });

  /* ---------------- birth time unknown / approximate ---------------- */
  function syncUnknown() {
    time.disabled = unknown.checked;
    approx.disabled = unknown.checked;
    if (unknown.checked) approx.checked = false;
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
      item.id = `${prefix}place-option-${index}`;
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
      placeInput.setAttribute("aria-activedescendant", `${prefix}place-option-${activeIndex}`);
      list.children[activeIndex]?.scrollIntoView({ block: "nearest" });
    }
  }

  function choose(index) {
    const option = options[index];
    if (!option) return;
    place = {
      label: option.label, country: option.country || "",
      latitude: option.latitude, longitude: option.longitude, timezone: option.timezone,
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
      event.stopPropagation();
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
      return { label: formatCoordinates(manual.lat, manual.lon), country: "", latitude: manual.lat, longitude: manual.lon, manual: true };
    }
    return place;
  }

  function currentFold() {
    return foldChoice.hidden ? 0 : Number(form.querySelector(`input[name="${prefix}fold"]:checked`)?.value || 0);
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

  /* ---------------- filling in (editing a saved chart) ---------------- */
  function fill(birth) {
    if (nameInput) nameInput.value = birth.name || "";
    date.value = birth.date || "";
    time.value = birth.time || "";
    unknown.checked = birth.time_known === false;
    approx.checked = birth.time_accuracy === "approximate";
    pendingHouseSystem = birth.house_system || "placidus";
    houseSystem.value = pendingHouseSystem;
    const manual = !birth.place;
    if (manual && birth.latitude !== undefined) {
      latitude.value = birth.latitude;
      longitude.value = birth.longitude;
      place = null;
      placeInput.value = "";
    } else {
      latitude.value = "";
      longitude.value = "";
      place = { label: birth.place, country: birth.country || "", latitude: birth.latitude,
                longitude: birth.longitude, timezone: birth.timezone };
      placeInput.value = birth.place || "";
    }
    errorBox.textContent = "";
    syncUnknown();
    if (birth.fold === 1) {
      const second = form.querySelector(`input[name="${prefix}fold"][value="1"]`);
      if (second) second.checked = true;
    }
  }

  function reset() {
    form.reset();
    place = null;
    confirm.hidden = true;
    foldChoice.hidden = true;
    errorBox.textContent = "";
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
    for (const field of [date, time, placeInput, nameInput].filter(Boolean)) field.removeAttribute("aria-invalid");

    const name = nameInput ? nameInput.value.trim() : "";
    if (requireName && !name) return fail("Please give this person a name or nickname.", nameInput);
    if (!date.value) return fail("Please enter the date of birth.", date);
    if (!unknown.checked && !time.value) {
      return fail("Please enter the birth time, or tick “I don't know the birth time”.", time);
    }
    const location = currentLocation();
    if (!location) {
      return fail(placeInput.value.trim()
        ? "Please choose the birthplace from the suggestions list."
        : "Please enter the place of birth.", placeInput);
    }

    const payload = {
      name,
      date: date.value,
      time: unknown.checked ? null : time.value,
      time_known: !unknown.checked,
      time_accuracy: unknown.checked ? "unknown" : approx.checked ? "approximate" : "exact",
      latitude: location.latitude,
      longitude: location.longitude,
      timezone: location.timezone,
      house_system: houseSystem.value || "placidus",
      fold: currentFold(),
      place: location.label,
      country: location.country || "",
    };

    const label = submit.firstElementChild.textContent;
    submit.disabled = true;
    submit.firstElementChild.textContent = busyLabel;
    try {
      await onSubmit(payload);
    } catch (error) {
      fail(error.message);
    } finally {
      submit.disabled = false;
      submit.firstElementChild.textContent = label;
    }
  });

  syncUnknown();
  return { fill, reset, focus: () => (nameInput || date).focus() };
}

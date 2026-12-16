/* ui.js — small pieces shared by the feature views:
 *
 *   createPicker     choose a person from any library, or add someone new
 *   askForPerson     the "add / edit a person" dialog, built on the birth form
 *   createReadingPanel  shows any reading with Back, using panel.js's steps
 *   showTip          the hover tooltip used by both wheels
 */

import { createBirthForm } from "./form.js";
import { plain, richText } from "./glossary.js";
import { header, node, steps } from "./panel.js";
import * as people from "./people.js";

const ADD = "__add__";

/* ---------------- the person dialog ---------------- */

let dialog = null, form = null, resolveDialog = null, editingKey = null;

function ensureDialog() {
  if (dialog) return;
  dialog = document.getElementById("person-dialog");
  const host = dialog.querySelector("form.person-form");
  form = createBirthForm(host, {
    prefix: "pd-", submitLabel: "Use this person", busyLabel: "Saving…", requireName: true,
    namePlaceholder: "e.g. Alex, Maria, Mum",
    onSubmit: async birth => {
      let key;
      if (editingKey) {
        key = await people.update(editingKey, birth);
      } else {
        key = people.findSame(birth)?.key || people.addSession(birth);
      }
      const done = resolveDialog;
      resolveDialog = null;
      dialog.close();
      done?.(key);
    },
  });
  dialog.querySelector(".dialog-close").addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => {
    resolveDialog?.(null);
    resolveDialog = null;
  });
}

/* Opens the dialog; resolves with the new (or edited) person's key, or null. */
export function askForPerson({ title = "Add a person", editKey = null } = {}) {
  ensureDialog();
  editingKey = editKey;
  dialog.querySelector(".dialog-title").textContent = title;
  dialog.querySelector(".dialog-note").textContent = editKey
    ? "Changes are saved where this chart is stored."
    : "Kept for this session only. You can save people to this device or your account from My Saved Charts.";
  form.reset();
  if (editKey) {
    const person = people.get(editKey);
    form.fill(person);
  }
  dialog.showModal();
  form.focus();
  return new Promise(resolve => { resolveDialog = resolve; });
}

/* ---------------- the picker ---------------- */

export function createPicker(container, { label, id, onChange }) {
  const wrap = node("div", "field picker");
  const labelNode = node("label", null, label);
  labelNode.htmlFor = id;
  const select = document.createElement("select");
  select.id = id;
  wrap.append(labelNode, select);
  container.append(wrap);
  let value = "";

  function render() {
    const groups = [
      ["account", "Saved in your account"],
      ["device", "Saved on this device"],
      ["session", "This session only"],
    ];
    const options = [new Option("Choose a person…", "")];
    for (const [source, title] of groups) {
      const list = people.bySource(source);
      if (!list.length) continue;
      const group = document.createElement("optgroup");
      group.label = title;
      for (const person of list) {
        const text = `${person.is_self ? "★ " : ""}${person.name || "Unnamed"}`
          + (person.relationship_label ? ` (${person.relationship_label})` : "")
          + ` · ${person.date}`;
        group.append(new Option(text, person.key));
      }
      options.push(group);
    }
    options.push(new Option("+ Add someone new…", ADD));
    select.replaceChildren(...options);
    select.value = people.get(value) ? value : "";
    if (!people.get(value)) value = "";
  }

  select.addEventListener("change", async () => {
    if (select.value === ADD) {
      select.value = value;
      const key = await askForPerson({ title: label.replace(/:$/, "") });
      if (key) set(key);
      return;
    }
    value = select.value;
    onChange?.(value);
  });

  function set(key) {
    value = key || "";
    render();
    onChange?.(value);
  }

  people.subscribe(render);
  render();
  return { get: () => value, set, element: select };
}

/* ---------------- a generic reading panel ---------------- */

export function createReadingPanel(container) {
  const history = [];
  let home = null;

  function nav(onBack) {
    const bar = node("div", "panel-nav");
    const back = node("button", "link-button", "← Back");
    back.type = "button";
    back.addEventListener("click", onBack);
    const overview = node("button", "link-button", "Overview");
    overview.type = "button";
    overview.addEventListener("click", () => { history.length = 0; home?.(); });
    bar.append(back, overview);
    return bar;
  }

  function show(reading, { kicker = "", glyph = null, extra = [], openKey = null, push = true } = {}) {
    if (push && history[history.length - 1]?.reading.id !== reading.id) history.push({ reading, options: { kicker, glyph, extra, openKey } });
    container.replaceChildren(nav(() => {
      history.pop();
      const previous = history[history.length - 1];
      if (previous) show(previous.reading, { ...previous.options, push: false });
      else home?.();
    }));
    container.append(header(reading, kicker, glyph), steps(reading.sections, { openKey }));
    for (const block of extra) if (block) container.append(block);
    container.append(node("p", "disclaimer",
      "Astrology is a symbolic framework for reflection, not a science or a prediction. Take what resonates."));
    container.scrollTop = 0;
  }

  function showHome(render) {
    home = render;
    history.length = 0;
    render();
  }

  return { show, showHome, clearHistory: () => { history.length = 0; } };
}

/* A titled block of text paragraphs, with [[glossary]] terms. */
export function textBlock(title, paragraphs, className = "panel-block") {
  const block = node("section", className);
  if (title) block.append(node("h3", null, title));
  for (const paragraph of paragraphs) block.append(richText(paragraph));
  return block;
}

/* ---------------- hover tips on the wheels ---------------- */

export function showTip(tip, frameNode, hover) {
  if (!hover || !hover.node.dataset.tip) {
    tip.hidden = true;
    return;
  }
  const frame = frameNode.getBoundingClientRect();
  tip.replaceChildren(plain(hover.node.dataset.tip));
  if (hover.node.dataset.tipSub) {
    const sub = document.createElement("small");
    sub.textContent = hover.node.dataset.tipSub;
    tip.append(sub);
  }
  tip.style.left = `${hover.x - frame.left}px`;
  tip.style.top = `${hover.y - frame.top}px`;
  tip.hidden = false;
}

/* <input type="datetime-local"> value for a Date, in the browser's own zone. */
export function localInputValue(date) {
  const pad = n => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

/* datetime-local value (browser's zone) -> ISO UTC string for the server. */
export function toUtcIso(localValue) {
  if (!localValue) return null;
  const moment = new Date(localValue);
  return Number.isNaN(moment.getTime()) ? null : moment.toISOString().slice(0, 16) + "Z";
}

export function formatWhen(iso, withTime = true) {
  const moment = new Date(iso.replace("Z", ":00Z"));
  return moment.toLocaleString(undefined, withTime
    ? { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }
    : { day: "numeric", month: "short", year: "numeric" });
}

export function busy(button, text) {
  const original = button.textContent;
  button.disabled = true;
  button.textContent = text;
  return () => { button.disabled = false; button.textContent = original; };
}

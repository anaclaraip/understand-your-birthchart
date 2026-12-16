/* views/library.js — My Saved Charts: the people the app knows about, where
 * each one is stored, and the account that holds the saved library. */

import { account } from "../api.js";
import { node } from "../panel.js";
import * as people from "../people.js";
import { askForPerson, busy } from "../ui.js";

const SOURCE_LABEL = { account: "Account", device: "This device", session: "This session" };

export function createLibraryView(root, ctx) {
  root.innerHTML = `
    <header class="view-head">
      <p class="eyebrow">My saved charts</p>
      <h1 class="display">Your people, in one place</h1>
      <p class="lede">Save birth details once, then reuse them for charts, synastry and transits without typing them again.</p>
    </header>
    <section class="card storage-explainer">
      <h2>Where your data lives</h2>
      <div class="storage-grid">
        <div><strong>This session</strong><p>Anyone you add without saving stays in this page's memory only.
          Nothing is written to disk or sent anywhere to be kept. Closing or reloading the page forgets it.</p></div>
        <div><strong>This device</strong><p>Optional. Saved in this browser's local storage, on this device only.
          It's never sent to the server for storage, and it's lost if you clear your browser data.</p></div>
        <div><strong>Your account</strong><p>Optional. Up to 50 charts, kept on this app's server and available whenever you
          sign in. Names, birth details, places and notes are encrypted in the database. Only you can see them, and you can delete
          any chart, or your whole account, at any time.</p></div>
      </div>
      <p class="note">Why birth data is stored at all: only so you can reopen charts and compare people without retyping.
        It isn't shared, published or used for anything else.</p>
    </section>
    <section class="card" id="lib-account"></section>
    <section class="card lib-charts">
      <div class="lib-head">
        <h2>Charts</h2>
        <button type="button" class="link-button" id="lib-add">+ Add a person</button>
      </div>
      <div class="lib-controls">
        <div class="tabs" role="tablist" id="lib-sources"></div>
        <label class="field"><span class="sr-only">Search by name</span>
          <input type="search" id="lib-search" placeholder="Search by name or label…"></label>
        <label class="field"><span class="sr-only">Sort</span>
          <select id="lib-sort"><option value="recent">Recently added</option><option value="name">Name A–Z</option></select></label>
      </div>
      <p class="note" id="lib-pick-note">Tick two people to compare them in synastry.</p>
      <ul class="lib-list" id="lib-list"></ul>
      <div class="panel-actions"><button type="button" class="button button--primary" id="lib-compare" disabled>Compare the two selected</button></div>
    </section>
    <section class="card" id="lib-comparisons" hidden></section>`;

  const $ = id => root.querySelector(`#${id}`);
  let source = "all";
  const selected = new Set();

  $("lib-add").addEventListener("click", async () => { await askForPerson({ title: "Add a person" }); });
  $("lib-search").addEventListener("input", renderList);
  $("lib-sort").addEventListener("change", renderList);
  $("lib-compare").addEventListener("click", () => {
    const [a, b] = [...selected];
    ctx.openSynastry({ a, b });
  });

  people.subscribe(() => { renderAccount(); renderSources(); renderList(); renderComparisons(); });

  /* ---------------- account box ---------------- */

  function renderAccount() {
    const box = $("lib-account");
    const user = people.user();
    box.replaceChildren();
    if (!user) {
      box.append(node("h2", null, "Account (optional)"));
      box.append(node("p", "note", "You never need an account to use the app. Create one only if you want your charts saved across visits and devices."));
      const forms = node("div", "account-forms");
      forms.append(accountForm("Sign in", "login"), accountForm("Create an account", "register"));
      box.append(forms);
      return;
    }
    box.append(node("h2", null, `Signed in as ${user.username}`));
    box.append(node("p", "note", `${user.chart_count} of ${user.chart_limit} charts saved.`));
    const actions = node("div", "panel-actions");
    const exportButton = node("button", "link-button", "Download my data");
    exportButton.type = "button";
    exportButton.addEventListener("click", async () => {
      const data = await account.exportAll();
      const link = document.createElement("a");
      link.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
      link.download = "my-birth-charts.json";
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    });
    const logout = node("button", "link-button", "Sign out");
    logout.type = "button";
    logout.addEventListener("click", async () => {
      await account.logout();
      people.signedOut();
    });
    const remove = node("button", "link-button link-button--danger", "Delete my account…");
    remove.type = "button";
    remove.addEventListener("click", () => deleteAccount(box));
    actions.append(exportButton, logout, remove);
    box.append(actions);
  }

  function accountForm(title, mode) {
    const form = document.createElement("form");
    form.className = "account-form";
    form.noValidate = true;
    const id = `acc-${mode}`;
    form.innerHTML = `
      <h3>${title}</h3>
      <div class="field"><label for="${id}-user">Username</label>
        <input type="text" id="${id}-user" autocomplete="username" autocapitalize="none" spellcheck="false" required></div>
      <div class="field"><label for="${id}-pass">Password ${mode === "register" ? '<span class="hint">at least 10 characters</span>' : ""}</label>
        <input type="password" id="${id}-pass" autocomplete="${mode === "register" ? "new-password" : "current-password"}" required></div>
      <p class="form-error" role="alert"></p>
      <button type="submit" class="link-button">${title}</button>`;
    if (mode === "register") {
      form.querySelector("h3").after(node("p", "note", "A username is enough, no email needed. There's no password reset without an email, so keep your password safe."));
    }
    form.addEventListener("submit", async event => {
      event.preventDefault();
      const errorBox = form.querySelector(".form-error");
      errorBox.textContent = "";
      const username = form.querySelector(`#${id}-user`).value;
      const password = form.querySelector(`#${id}-pass`).value;
      const done = busy(form.querySelector("button"), "Please wait…");
      try {
        await (mode === "login" ? account.login(username, password) : account.register(username, password));
        await people.refreshAccount();
      } catch (failure) {
        errorBox.textContent = failure.message;
      } finally {
        done();
      }
    });
    return form;
  }

  function deleteAccount(box) {
    const form = document.createElement("form");
    form.className = "danger-zone";
    form.innerHTML = `
      <p><strong>Delete the account and every chart and comparison in it.</strong> This can't be undone.
        Charts kept on this device or in this session are not affected.</p>
      <div class="field"><label for="acc-del-pass">Your password</label>
        <input type="password" id="acc-del-pass" autocomplete="current-password"></div>
      <p class="form-error" role="alert"></p>
      <button type="submit" class="link-button link-button--danger">Delete everything permanently</button>`;
    form.addEventListener("submit", async event => {
      event.preventDefault();
      try {
        await account.remove(form.querySelector("#acc-del-pass").value);
        people.signedOut();
      } catch (failure) {
        form.querySelector(".form-error").textContent = failure.message;
      }
    });
    box.append(form);
    form.querySelector("input").focus();
  }

  /* ---------------- the list ---------------- */

  function renderSources() {
    const tabs = $("lib-sources");
    tabs.replaceChildren();
    for (const key of ["all", "account", "device", "session"]) {
      const count = key === "all" ? people.all().length : people.bySource(key).length;
      if (key === "account" && !people.user()) continue;
      const button = node("button", "tab", `${key === "all" ? "All" : SOURCE_LABEL[key]} (${count})`);
      button.type = "button";
      button.setAttribute("role", "tab");
      button.setAttribute("aria-selected", String(source === key));
      button.addEventListener("click", () => { source = key; renderSources(); renderList(); });
      tabs.append(button);
    }
  }

  function visible() {
    const query = $("lib-search").value.trim().toLocaleLowerCase();
    let list = source === "all" ? people.all() : people.bySource(source);
    if (query) {
      list = list.filter(p => (p.name || "").toLocaleLowerCase().includes(query)
        || (p.relationship_label || "").toLocaleLowerCase().includes(query));
    }
    list = [...list];
    if ($("lib-sort").value === "name") {
      list.sort((a, b) => (a.name || "").localeCompare(b.name || "", undefined, { sensitivity: "base" }));
    } else {
      list.sort((a, b) => (b.created_at || "").localeCompare(a.created_at || ""));
    }
    return list;
  }

  function renderList() {
    for (const key of [...selected]) if (!people.get(key)) selected.delete(key);
    const list = $("lib-list");
    const items = visible();
    list.replaceChildren();
    if (!items.length) {
      list.append(node("li", "note", people.all().length ? "No one matches that search." : "No one here yet. Calculate a chart or add a person to start."));
    }
    for (const person of items) list.append(row(person));
    $("lib-compare").disabled = selected.size !== 2;
    $("lib-pick-note").textContent = selected.size === 2 ? "Two people selected." : "Tick two people to compare them in synastry.";
  }

  function row(person) {
    const li = node("li", "lib-row");
    li.dataset.key = person.key;
    const check = document.createElement("input");
    check.type = "checkbox";
    check.checked = selected.has(person.key);
    check.setAttribute("aria-label", `Select ${person.name} for synastry`);
    check.addEventListener("change", () => {
      if (check.checked) {
        if (selected.size >= 2) selected.delete([...selected][0]);
        selected.add(person.key);
      } else {
        selected.delete(person.key);
      }
      renderList();
    });

    const info = node("div", "lib-info");
    const title = node("strong", null, person.name || "Unnamed");
    if (person.is_self) title.append(" ", node("span", "badge", "me"));
    if (person.relationship_label) title.append(" ", node("span", "badge badge--soft", person.relationship_label));
    const accuracy = person.time_accuracy === "unknown" || person.time_known === false ? "time unknown"
      : person.time_accuracy === "approximate" ? `${person.time} (approx.)` : person.time;
    info.append(title, node("span", "lib-meta", `${person.date} · ${accuracy} · ${person.place || "coordinates"} · ${SOURCE_LABEL[person.source]}`));
    if (person.notes) info.append(node("span", "lib-notes", person.notes));

    const actions = node("div", "lib-actions");
    const button = (text, handler, className = "link-button") => {
      const b = node("button", className, text);
      b.type = "button";
      b.addEventListener("click", handler);
      actions.append(b);
      return b;
    };
    button("Open chart", () => ctx.openChart(person.key));
    button("Transits", () => ctx.openTransits(person.key));
    button("Edit", () => askForPerson({ title: `Edit ${person.name}`, editKey: person.key }));
    if (person.source !== "account" && people.user()) {
      button("Save to account", async event => {
        const done = busy(event.currentTarget, "Saving…");
        try {
          await people.saveToAccount(person.key);
          if (person.source === "session") await people.remove(person.key);
        } catch (failure) {
          alertIn(li, failure.message);
        } finally {
          done();
        }
      });
    }
    if (person.source === "session") button("Save on this device", () => { people.saveToDevice(person.key); people.remove(person.key); });
    if (person.source === "account") {
      button(person.is_self ? "Unmark as me" : "This is me", async () => {
        await people.update(person.key, { ...strip(person), is_self: !person.is_self });
      });
      button("Label…", async () => {
        const label = prompt(`Relationship label for ${person.name} (e.g. partner, mother, friend):`, person.relationship_label || "");
        if (label !== null) await people.update(person.key, { ...strip(person), relationship_label: label });
      });
    }
    button("Delete", async () => {
      const where = person.source === "account" ? "from your account (any saved comparisons using it are deleted too)"
        : person.source === "device" ? "from this device" : "from this session";
      if (confirm(`Delete ${person.name} ${where}?`)) {
        try { await people.remove(person.key); } catch (failure) { alertIn(li, failure.message); }
      }
    }, "link-button link-button--danger");

    li.append(check, info, actions);
    return li;
  }

  function strip(person) {
    const { key, source, id, created_at, updated_at, ...rest } = person;
    return rest;
  }

  function alertIn(container, message) {
    container.querySelector(".form-error")?.remove();
    container.append(node("p", "form-error", message));
  }

  /* ---------------- saved comparisons ---------------- */

  async function renderComparisons() {
    const box = $("lib-comparisons");
    if (!people.user()) {
      box.hidden = true;
      return;
    }
    let list = [];
    try {
      list = (await account.comparisons()).comparisons;
    } catch {
      return;
    }
    box.hidden = false;
    box.replaceChildren(node("h2", null, "Saved comparisons"));
    if (!list.length) {
      box.append(node("p", "note", "None yet. After comparing two saved charts in Synastry, choose “Save this comparison”."));
      return;
    }
    const ul = node("ul", "lib-list");
    for (const item of list) {
      const li = node("li", "lib-row");
      const info = node("div", "lib-info");
      const a = people.get(`account:${item.chart_a}`), b = people.get(`account:${item.chart_b}`);
      info.append(node("strong", null, item.label || `${a?.name} + ${b?.name}`),
                  node("span", "lib-meta", `${a?.name || "?"} + ${b?.name || "?"} · ${item.relationship_type}`));
      const actions = node("div", "lib-actions");
      const openButton = node("button", "link-button", "Open");
      openButton.type = "button";
      openButton.addEventListener("click", () => ctx.openSynastry({ a: `account:${item.chart_a}`, b: `account:${item.chart_b}`,
                                                                    type: item.relationship_type, run: true }));
      const del = node("button", "link-button link-button--danger", "Delete");
      del.type = "button";
      del.addEventListener("click", async () => {
        if (confirm("Delete this saved comparison? The two charts stay saved.")) {
          await account.deleteComparison(item.id);
          renderComparisons();
        }
      });
      actions.append(openButton, del);
      li.append(info, actions);
      ul.append(li);
    }
    box.append(ul);
  }

  ctx.comparisonsChanged = renderComparisons;
  renderAccount();
  renderSources();
  renderList();

  return { show() { renderList(); renderComparisons(); } };
}

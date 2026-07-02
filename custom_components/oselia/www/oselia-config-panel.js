// OSELIA Hearth — config panel (sidebar).
//
// Authors the household's *bindings* — (wall-switch input + gesture) → (light/cover +
// action) — and keeps a matching editor-visible automation in sync. Thin-ish client:
//   * bindings are owned by the integration (WS `oselia/bindings/{list,save,delete}`);
//   * the panel writes the generated automation through HA's automation config API
//     (`/api/config/automation/config/<id>`) — the only supported path to an
//     automation the built-in editor can still open ("Take control" = the escape hatch).
//
// Registered by frontend.py via panel_custom; no build step (plain custom element).

const GESTURES = ["single", "double", "long"];
const ACTIONS = {
  switch: ["toggle", "turn_on", "turn_off", "pulse"],
  cover: ["open", "close", "stop", "toggle"],
};
const GESTURE_LABEL = { single: "Single press", double: "Double press", long: "Long press" };

const STEPS = [
  "Provision each relay board's Modbus address (Waveshare integration).",
  "Pair roller-shutter relays into cover entities (Waveshare → Add a roller shutter).",
  "Learn & name inputs: walk the house, press each button, name it and drop it in an Area.",
  "Bind at the desk: map each named input + gesture to a light or cover below.",
];

class OseliaConfigPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._bindings = [];
    this._learn = null; // {entity_id, gesture, name} of the last-fired input
    this._unsub = null; // learn-mode event subscription
    this._rendered = false;
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._rendered) {
      this._render();
      this._rendered = true;
      this._loadBindings();
    }
    // Repopulate the input/target dropdowns only when the set of candidate entities
    // actually changes (e.g. inputs appear during commissioning) — not on every state
    // tick, so an open dropdown or in-progress edit isn't disturbed.
    const sig =
      this._inputEntities().map((s) => s.entity_id).join(",") +
      "|" +
      this._targetEntities().map((s) => s.entity_id).join(",");
    if (sig !== this._entitySig) {
      this._entitySig = sig;
      this._refreshEntityOptions();
    }
  }

  disconnectedCallback() {
    if (this._unsub) this._unsub.then((u) => u());
  }

  // ---- data ----
  async _loadBindings() {
    try {
      const res = await this._hass.callWS({ type: "oselia/bindings/list" });
      this._bindings = res.bindings || [];
      this._renderBindings();
      this._loadStatus();
    } catch (err) {
      this._toast(`Could not load bindings: ${err.message || err}`, true);
    }
  }

  // ---- lifecycle mirror (orphan sweep + "customized" detection) ----
  async _gatherPresent() {
    // Every oselia_bind_* automation currently on disk, with its full config (so the
    // server can tell "in sync" from "customized"). Configs come from HA's config API.
    const ids = Object.values(this._hass.states)
      .filter(
        (s) =>
          s.entity_id.startsWith("automation.") &&
          s.attributes.id &&
          String(s.attributes.id).startsWith("oselia_bind_")
      )
      .map((s) => String(s.attributes.id));
    const present = [];
    for (const id of ids) {
      let config = null;
      try {
        config = await this._hass.callApi("GET", `config/automation/config/${id}`);
      } catch (_e) {
        /* unreadable -> treated as present-but-unmatched */
      }
      present.push({ id, config });
    }
    return present;
  }

  async _loadStatus() {
    const slot = this.shadowRoot.getElementById("status-slot");
    if (slot) slot.innerHTML = `<p class="muted">Checking…</p>`;
    try {
      const present = await this._gatherPresent();
      this._status = await this._hass.callWS({ type: "oselia/bindings/status", present });
      this._renderStatus();
    } catch (err) {
      if (slot) slot.innerHTML = `<p class="muted">Status unavailable: ${err.message || err}</p>`;
    }
  }

  _desiredConfig(autoId) {
    const item = this._bindings.find((i) => i.automation_id === autoId);
    return item && item.config;
  }

  _autoLabel(autoId) {
    const item = this._bindings.find((i) => i.automation_id === autoId);
    return (item && item.binding.name) || autoId;
  }

  async _regenerate(autoId) {
    const cfg = this._desiredConfig(autoId);
    if (!cfg) {
      this._toast("No binding for that automation.", true);
      return;
    }
    if (
      this._status.customized.includes(autoId) &&
      !confirm("This automation was edited. Regenerate and discard your changes?")
    )
      return;
    try {
      await this._hass.callApi("POST", `config/automation/config/${autoId}`, cfg);
      this._toast("Automation written");
      setTimeout(() => this._loadStatus(), 600);
    } catch (err) {
      this._toast(`Failed: ${err.message || err}`, true);
    }
  }

  async _removeOrphan(autoId) {
    if (!confirm(`Remove orphaned automation "${autoId}"? It has no binding.`)) return;
    try {
      await this._hass.callApi("DELETE", `config/automation/config/${autoId}`);
      this._toast("Orphan removed");
      setTimeout(() => this._loadStatus(), 400);
    } catch (err) {
      this._toast(`Failed: ${err.message || err}`, true);
    }
  }

  async _syncMissing() {
    for (const id of this._status.missing) {
      const cfg = this._desiredConfig(id);
      if (cfg) {
        try {
          await this._hass.callApi("POST", `config/automation/config/${id}`, cfg);
        } catch (_e) {
          /* keep going */
        }
      }
    }
    this._toast("Created missing automations");
    setTimeout(() => this._loadStatus(), 600);
  }

  _renderStatus() {
    const slot = this.shadowRoot.getElementById("status-slot");
    const s = this._status;
    const chip = (n, txt, bg) =>
      n ? `<span class="chip" ${bg ? `style="background:${bg};color:#fff"` : ""}>${n} ${txt}</span> ` : "";
    const section = (title, ids, label, cls, attr) =>
      ids.length
        ? `<div style="margin-top:12px"><strong>${title}</strong>
             <ul style="margin:6px 0 0; padding-left:0; list-style:none">${ids
               .map(
                 (id) => `<li class="row" style="justify-content:space-between; border-bottom:1px solid var(--divider-color,#eee); padding:5px 0">
                   <span class="muted">${this._autoLabel(id)}</span>
                   <button class="${cls}" data-${attr}="${id}" style="padding:4px 10px">${label}</button></li>`
               )
               .join("")}</ul></div>`
        : "";
    slot.innerHTML = `
      <p>${chip(s.ok.length, "in sync", "#2e7d32")}${chip(s.missing.length, "missing")}${chip(
      s.customized.length,
      "customized"
    )}${chip(s.orphans.length, "orphaned", "var(--error-color,#c62828)")}${chip(
      s.invalid.length,
      "invalid",
      "var(--error-color,#c62828)"
    )}${!s.ok.length && !s.missing.length && !s.customized.length && !s.orphans.length ? '<span class="muted">Nothing to sync yet.</span>' : ""}</p>
      ${section("Missing — binding has no automation", s.missing, "Create", "ghost", "regen")}
      ${section("Customized — edited, kept as-is", s.customized, "Regenerate", "ghost", "regen")}
      ${section("Orphaned — automation has no binding", s.orphans, "Remove", "danger", "orphan")}
      ${s.missing.length > 1 ? `<button id="sync-all" style="margin-top:12px">Create all missing</button>` : ""}
    `;
    slot.querySelectorAll("[data-regen]").forEach((el) =>
      el.addEventListener("click", () => this._regenerate(el.getAttribute("data-regen")))
    );
    slot.querySelectorAll("[data-orphan]").forEach((el) =>
      el.addEventListener("click", () => this._removeOrphan(el.getAttribute("data-orphan")))
    );
    const sa = slot.querySelector("#sync-all");
    if (sa) sa.addEventListener("click", () => this._syncMissing());
  }

  async _saveBinding(binding) {
    // 1) persist the binding (server assigns id + validates) -> get the automation config
    const { binding: rec, config } = await this._hass.callWS({
      type: "oselia/bindings/save",
      binding,
    });
    // 2) write the editor-visible automation via HA's automation config API
    await this._hass.callApi("POST", `config/automation/config/${config.id}`, config);
    return rec;
  }

  async _deleteBinding(bindingId, automationId) {
    await this._hass.callWS({ type: "oselia/bindings/delete", binding_id: bindingId });
    // Best-effort: the automation may already be gone (user deleted it) — ignore 404.
    try {
      await this._hass.callApi("DELETE", `config/automation/config/${automationId}`);
    } catch (_e) {
      /* already removed */
    }
  }

  // ---- entity option sources ----
  _inputEntities() {
    // OSELIA wall-switch inputs = event entities that carry the gesture event types.
    return Object.values(this._hass.states)
      .filter(
        (s) =>
          s.entity_id.startsWith("event.") &&
          (s.attributes.event_types || []).includes("single")
      )
      .sort((a, b) => a.entity_id.localeCompare(b.entity_id));
  }

  _targetEntities() {
    return Object.values(this._hass.states)
      .filter((s) => s.entity_id.startsWith("switch.") || s.entity_id.startsWith("cover."))
      .sort((a, b) => a.entity_id.localeCompare(b.entity_id));
  }

  _friendly(entityId) {
    const s = this._hass.states[entityId];
    return (s && s.attributes.friendly_name) || entityId;
  }

  // ---- learn mode ----
  _toggleLearn(on) {
    if (on && !this._unsub) {
      this._unsub = this._hass.connection.subscribeEvents((ev) => {
        const d = ev.data || {};
        const ns = d.new_state;
        if (!ns || !d.entity_id || !d.entity_id.startsWith("event.")) return;
        const gesture = ns.attributes && ns.attributes.event_type;
        if (!GESTURES.includes(gesture)) return;
        this._learn = { entity_id: d.entity_id, gesture, name: this._friendly(d.entity_id) };
        this._renderLearn();
      }, "state_changed");
    } else if (!on && this._unsub) {
      this._unsub.then((u) => u());
      this._unsub = null;
    }
  }

  _useLearned() {
    if (!this._learn) return;
    this.shadowRoot.getElementById("f-input").value = this._learn.entity_id;
    this.shadowRoot.getElementById("f-gesture").value = this._learn.gesture;
    if (!this.shadowRoot.getElementById("f-name").value)
      this.shadowRoot.getElementById("f-name").value = this._learn.name;
  }

  // ---- rendering ----
  _render() {
    this.shadowRoot.innerHTML = `
      <style>
        :host { display:block; padding:16px 20px 48px; max-width:980px; margin:0 auto;
                color: var(--primary-text-color); font-family: var(--paper-font-body1_-_font-family, sans-serif); }
        h1 { font-size:1.4rem; margin:8px 0 4px; }
        .sub { color: var(--secondary-text-color); margin:0 0 20px; }
        .card { background: var(--card-background-color, #fff); border-radius:12px;
                box-shadow: var(--ha-card-box-shadow, 0 2px 6px rgba(0,0,0,.12)); padding:16px 18px; margin-bottom:18px; }
        .card h2 { font-size:1.05rem; margin:0 0 12px; }
        ol.steps { margin:0; padding-left:20px; } ol.steps li { margin:4px 0; }
        label { display:block; font-size:.8rem; color:var(--secondary-text-color); margin:8px 0 2px; }
        select, input { width:100%; box-sizing:border-box; padding:8px; border-radius:8px;
                border:1px solid var(--divider-color,#ccc); background:var(--card-background-color,#fff);
                color:var(--primary-text-color); font-size:.95rem; }
        .grid { display:grid; grid-template-columns:1fr 1fr; gap:8px 14px; }
        .row { display:flex; gap:10px; align-items:center; flex-wrap:wrap; }
        button { cursor:pointer; border:none; border-radius:8px; padding:9px 16px; font-size:.9rem;
                 background: var(--primary-color,#3f51b5); color: var(--text-primary-color,#fff); }
        button.ghost { background:transparent; color:var(--primary-color,#3f51b5); border:1px solid var(--primary-color,#3f51b5); }
        button.danger { background:transparent; color:var(--error-color,#c62828); border:1px solid var(--error-color,#c62828); padding:5px 10px; }
        table { width:100%; border-collapse:collapse; } th,td { text-align:left; padding:8px 6px; border-bottom:1px solid var(--divider-color,#eee); font-size:.9rem; }
        th { color:var(--secondary-text-color); font-weight:500; }
        .learn-banner { padding:10px 12px; border-radius:8px; background: var(--primary-color,#3f51b5); color:#fff; display:flex; justify-content:space-between; align-items:center; gap:12px; }
        .muted { color: var(--secondary-text-color); }
        .toast { position:fixed; bottom:20px; left:50%; transform:translateX(-50%); padding:10px 16px; border-radius:8px; background:#333; color:#fff; opacity:0; transition:opacity .2s; }
        .toast.show { opacity:1; } .toast.err { background: var(--error-color,#c62828); }
        .chip { font-size:.75rem; padding:2px 8px; border-radius:10px; background:var(--secondary-background-color,#eee); }
      </style>

      <h1>OSELIA — Rooms &amp; buttons</h1>
      <p class="sub">Map wall-switch gestures to lights and roller shutters. Each mapping becomes an
         automation you can still open in the editor.</p>

      <div class="card">
        <h2>Commissioning order</h2>
        <ol class="steps">${STEPS.map((s) => `<li>${s}</li>`).join("")}</ol>
      </div>

      <div class="card">
        <h2>Learn a button</h2>
        <div class="row">
          <label style="margin:0"><input type="checkbox" id="learn-toggle" style="width:auto"> Listen for presses</label>
          <span class="muted">Turn on, walk to a switch, press it — it appears below.</span>
        </div>
        <div id="learn-slot" style="margin-top:10px"></div>
      </div>

      <div class="card">
        <h2 id="form-title">Add a binding</h2>
        <div class="grid">
          <div><label>Input (wall-switch)</label><select id="f-input"></select></div>
          <div><label>Gesture</label><select id="f-gesture">${GESTURES.map(
            (g) => `<option value="${g}">${GESTURE_LABEL[g]}</option>`
          ).join("")}</select></div>
          <div><label>Target (light / cover)</label><select id="f-target"></select></div>
          <div><label>Action</label><select id="f-action"></select></div>
          <div><label>Name</label><input id="f-name" placeholder="e.g. Kitchen ceiling"></div>
        </div>
        <div class="row" style="margin-top:14px">
          <button id="f-save">Save binding</button>
          <button class="ghost" id="f-reset" style="display:none">Cancel edit</button>
          <input type="hidden" id="f-id">
        </div>
      </div>

      <div class="card">
        <h2>Bindings</h2>
        <div id="bindings-slot"><p class="muted">Loading…</p></div>
      </div>

      <div class="card">
        <h2>Automation health <button class="ghost" id="status-refresh" style="padding:4px 10px; float:right">Refresh</button></h2>
        <div id="status-slot"><p class="muted">Checking…</p></div>
      </div>

      <div class="toast" id="toast"></div>
    `;

    this.shadowRoot.getElementById("learn-toggle").addEventListener("change", (e) =>
      this._toggleLearn(e.target.checked)
    );
    this.shadowRoot.getElementById("f-target").addEventListener("change", () =>
      this._renderActionOptions()
    );
    this.shadowRoot.getElementById("f-save").addEventListener("click", () => this._onSave());
    this.shadowRoot.getElementById("f-reset").addEventListener("click", () => this._resetForm());
    this.shadowRoot.getElementById("status-refresh").addEventListener("click", () => this._loadStatus());
  }

  _refreshEntityOptions() {
    const inSel = this.shadowRoot.getElementById("f-input");
    const tgtSel = this.shadowRoot.getElementById("f-target");
    if (!inSel || !tgtSel) return;
    const keep = (sel, val) => (val && sel.querySelector(`option[value="${val}"]`) ? val : sel.value);
    const inVal = keep(inSel, inSel.value);
    const tgtVal = keep(tgtSel, tgtSel.value);
    inSel.innerHTML = this._inputEntities()
      .map((s) => `<option value="${s.entity_id}">${this._friendly(s.entity_id)}</option>`)
      .join("");
    tgtSel.innerHTML = this._targetEntities()
      .map((s) => `<option value="${s.entity_id}">${this._friendly(s.entity_id)} (${s.entity_id.split(".")[0]})</option>`)
      .join("");
    if (inVal) inSel.value = inVal;
    if (tgtVal) tgtSel.value = tgtVal;
    this._renderActionOptions();
  }

  _renderActionOptions() {
    const tgt = this.shadowRoot.getElementById("f-target").value || "";
    const domain = tgt.split(".")[0];
    const actSel = this.shadowRoot.getElementById("f-action");
    const prev = actSel.value;
    const opts = ACTIONS[domain] || [];
    actSel.innerHTML = opts.map((a) => `<option value="${a}">${a}</option>`).join("");
    if (opts.includes(prev)) actSel.value = prev;
  }

  _renderLearn() {
    const slot = this.shadowRoot.getElementById("learn-slot");
    if (!this._learn) {
      slot.innerHTML = "";
      return;
    }
    slot.innerHTML = `<div class="learn-banner">
        <span><strong>${this._learn.name}</strong> — ${GESTURE_LABEL[this._learn.gesture]}</span>
        <button class="ghost" style="color:#fff;border-color:#fff" id="learn-use">Use in form ↓</button>
      </div>`;
    this.shadowRoot.getElementById("learn-use").addEventListener("click", () => this._useLearned());
  }

  _renderBindings() {
    const slot = this.shadowRoot.getElementById("bindings-slot");
    if (!this._bindings.length) {
      slot.innerHTML = `<p class="muted">No bindings yet. Add one above.</p>`;
      return;
    }
    const rows = this._bindings
      .map((item) => {
        const b = item.binding;
        const bad = item.config === null;
        return `<tr>
          <td>${b.name || "<span class='muted'>(unnamed)</span>"}</td>
          <td>${this._friendly(b.input_entity)}</td>
          <td><span class="chip">${GESTURE_LABEL[b.gesture] || b.gesture}</span></td>
          <td>${this._friendly(b.target_entity)}</td>
          <td>${b.action || "<span class='muted'>default</span>"}</td>
          <td style="text-align:right">
            ${bad ? `<span class="chip" style="background:var(--error-color,#c62828);color:#fff">needs attention</span>` : ""}
            <button class="ghost" data-edit="${b.id}" style="padding:5px 10px">Edit</button>
            <button class="danger" data-del="${b.id}">Delete</button>
          </td></tr>`;
      })
      .join("");
    slot.innerHTML = `<table><thead><tr>
        <th>Name</th><th>Input</th><th>Gesture</th><th>Target</th><th>Action</th><th></th>
      </tr></thead><tbody>${rows}</tbody></table>`;
    slot.querySelectorAll("[data-edit]").forEach((el) =>
      el.addEventListener("click", () => this._editBinding(el.getAttribute("data-edit")))
    );
    slot.querySelectorAll("[data-del]").forEach((el) =>
      el.addEventListener("click", () => this._onDelete(el.getAttribute("data-del")))
    );
  }

  // ---- form actions ----
  _editBinding(id) {
    const item = this._bindings.find((i) => i.binding.id === id);
    if (!item) return;
    const b = item.binding;
    const g = (elId, v) => (this.shadowRoot.getElementById(elId).value = v);
    g("f-id", b.id);
    g("f-input", b.input_entity);
    g("f-gesture", b.gesture);
    g("f-target", b.target_entity);
    this._renderActionOptions();
    g("f-action", b.action || (ACTIONS[b.target_entity.split(".")[0]] || [""])[0]);
    g("f-name", b.name || "");
    this.shadowRoot.getElementById("form-title").textContent = "Edit binding";
    this.shadowRoot.getElementById("f-reset").style.display = "";
    this.shadowRoot.scrollTo({ top: 0, behavior: "smooth" });
  }

  _resetForm() {
    ["f-id", "f-name"].forEach((k) => (this.shadowRoot.getElementById(k).value = ""));
    this.shadowRoot.getElementById("form-title").textContent = "Add a binding";
    this.shadowRoot.getElementById("f-reset").style.display = "none";
  }

  async _onSave() {
    const val = (id) => this.shadowRoot.getElementById(id).value;
    const binding = {
      input_entity: val("f-input"),
      gesture: val("f-gesture"),
      target_entity: val("f-target"),
      action: val("f-action"),
      name: val("f-name"),
    };
    const id = val("f-id");
    if (id) binding.id = id;
    if (!binding.input_entity || !binding.target_entity) {
      this._toast("Pick an input and a target first.", true);
      return;
    }
    try {
      await this._saveBinding(binding);
      this._toast(id ? "Binding updated" : "Binding created");
      this._resetForm();
      await this._loadBindings();
    } catch (err) {
      this._toast(`Save failed: ${(err && (err.message || err.body)) || err}`, true);
    }
  }

  async _onDelete(id) {
    const item = this._bindings.find((i) => i.binding.id === id);
    if (!item) return;
    if (!confirm(`Delete binding "${item.binding.name || id}"? Its automation is removed too.`))
      return;
    try {
      await this._deleteBinding(id, item.automation_id);
      this._toast("Binding deleted");
      await this._loadBindings();
    } catch (err) {
      this._toast(`Delete failed: ${err.message || err}`, true);
    }
  }

  _toast(msg, err = false) {
    const t = this.shadowRoot.getElementById("toast");
    t.textContent = msg;
    t.className = `toast show${err ? " err" : ""}`;
    clearTimeout(this._toastT);
    this._toastT = setTimeout(() => (t.className = "toast"), 3200);
  }
}

if (!customElements.get("oselia-config-panel")) {
  customElements.define("oselia-config-panel", OseliaConfigPanel);
}

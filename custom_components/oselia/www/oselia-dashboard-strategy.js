// OSELIA Hearth — custom Lovelace dashboard strategies.
//
// Two thin clients; the whole layout is built server-side by the integration (single
// source of truth, in Python) and returned verbatim:
//   * custom:oselia          → the installer Diagnostics dashboard (oselia/dashboard/config)
//   * custom:oselia-resident → the resident per-room lights & shutters (oselia/dashboard/resident)
//
// Use one by creating a dashboard whose raw config is e.g.:
//
//   strategy:
//     type: custom:oselia-resident
//
// Loaded globally by the integration (frontend.add_extra_js_url); no build step.

async function fetchStrategyConfig(hass, wsType, unavailableTitle) {
  try {
    return await hass.connection.sendMessagePromise({ type: wsType });
  } catch (err) {
    return {
      title: "OSELIA Hearth",
      views: [
        {
          title: unavailableTitle,
          cards: [
            {
              type: "markdown",
              content:
                "## " + unavailableTitle + "\n\n" +
                "Could not reach the OSELIA integration to build this dashboard: `" +
                (err && err.message ? err.message : err) +
                "`.\n\nMake sure the **OSELIA Hearth** integration is installed and " +
                "loaded, then reload this page.",
            },
          ],
        },
      ],
    };
  }
}

class OseliaDashboardStrategy extends HTMLElement {
  static async generate(config, hass) {
    return fetchStrategyConfig(hass, "oselia/dashboard/config", "OSELIA dashboard unavailable");
  }
}

class OseliaResidentStrategy extends HTMLElement {
  static async generate(config, hass) {
    return fetchStrategyConfig(hass, "oselia/dashboard/resident", "OSELIA home dashboard unavailable");
  }
}

// Guard against double-registration: the module may be loaded both as a Lovelace resource
// (so it's ready before the panel resolves the strategy on a cold reload) and via the
// integration's add_extra_js_url. Same URL is deduped by the browser, but guard anyway so
// a second load can never throw "already defined".
if (!customElements.get("ll-strategy-dashboard-oselia")) {
  customElements.define("ll-strategy-dashboard-oselia", OseliaDashboardStrategy);
}
if (!customElements.get("ll-strategy-dashboard-oselia-resident")) {
  customElements.define("ll-strategy-dashboard-oselia-resident", OseliaResidentStrategy);
}

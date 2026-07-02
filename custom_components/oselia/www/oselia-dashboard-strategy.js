// OSELIA Hearth — custom Lovelace dashboard strategy.
//
// Thin client: the whole layout is built server-side by the integration's
// `oselia/dashboard/config` WebSocket command (single source of truth, in Python).
// This just asks for it and returns it, so the dashboard always reflects live devices.
//
// Use it by creating a dashboard whose raw config is:
//
//   strategy:
//     type: custom:oselia
//
// Loaded globally by the integration (frontend.add_extra_js_url); no build step.

class OseliaDashboardStrategy extends HTMLElement {
  static async generate(config, hass) {
    try {
      return await hass.connection.sendMessagePromise({
        type: "oselia/dashboard/config",
      });
    } catch (err) {
      return {
        title: "OSELIA Hearth",
        views: [
          {
            title: "OSELIA Hearth",
            cards: [
              {
                type: "markdown",
                content:
                  "## OSELIA dashboard unavailable\n\n" +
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
}

// Guard against double-registration: the module may be loaded both as a Lovelace
// resource (so it's ready before the panel resolves the strategy on a cold reload) and
// via the integration's add_extra_js_url. Same URL is deduped by the browser, but guard
// anyway so a second load can never throw "already defined".
if (!customElements.get("ll-strategy-dashboard-oselia")) {
  customElements.define("ll-strategy-dashboard-oselia", OseliaDashboardStrategy);
}

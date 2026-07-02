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

customElements.define("ll-strategy-dashboard-oselia", OseliaDashboardStrategy);

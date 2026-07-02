"""Serve and register the OSELIA dashboard-strategy JS.

The module is served from a static path and loaded two ways:

1. As a **Lovelace resource** (storage mode) — this is what makes a *cold browser
   reload* of a strategy dashboard work: the panel loads its resources before resolving
   the `custom:oselia` strategy, so the element is registered in time. `add_extra_js_url`
   alone races on cold reload (the panel gives up after 5 s waiting for the element).
2. Via `frontend.add_extra_js_url` — belt-and-suspenders for in-app navigation and any
   non-storage setup. The JS guards its own `customElements.define`, so loading it twice
   (same URL is deduped by the browser anyway) is harmless.

Resource registration is best-effort: it touches Lovelace's internal collection, so any
failure is logged and swallowed rather than blocking setup — the manual fallback is
documented in the README.
"""
from __future__ import annotations

import logging
import os

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

_URL_BASE = "/oselia_static"
_STRATEGY_FILE = "oselia-dashboard-strategy.js"


async def async_register(hass: HomeAssistant) -> None:
    www_dir = os.path.join(os.path.dirname(__file__), "www")
    # Cache hard: the module is requested with a `?v={version}` query (below), so the
    # browser reuses the cached copy until an integration upgrade busts it. Serving it
    # `no-cache` re-fetches on every load, which loses the strategy's 5 s element-
    # registration race in the iOS companion app (radio waking at cold launch) — the
    # dashboard then times out "almost always". A cached module registers instantly.
    await hass.http.async_register_static_paths(
        [StaticPathConfig(_URL_BASE, www_dir, cache_headers=True)]
    )
    integration = await async_get_integration(hass, DOMAIN)
    url = f"{_URL_BASE}/{_STRATEGY_FILE}?v={integration.version}"
    add_extra_js_url(hass, url)
    try:
        await _async_register_lovelace_resource(hass, url)
    except Exception:  # noqa: BLE001 - never let resource registration block setup
        _LOGGER.warning(
            "Could not auto-register the OSELIA dashboard resource; if the dashboard "
            "fails to load on a full page reload, add %s as a JavaScript-module resource "
            "manually (Settings -> Dashboards -> Resources).", url, exc_info=True
        )


async def _async_register_lovelace_resource(hass: HomeAssistant, url: str) -> None:
    """Add the strategy module to the Lovelace resource collection (storage mode),
    idempotently keeping the version query current."""
    lovelace = hass.data.get("lovelace")
    if lovelace is None or getattr(lovelace, "resource_mode", None) != "storage":
        # No Lovelace yet, or YAML-mode resources (user-managed) -> add_extra_js_url only.
        return
    resources = lovelace.resources
    if not getattr(resources, "loaded", True):
        await resources.async_load()
        resources.loaded = True

    base = url.split("?")[0]
    for item in resources.async_items():
        if item.get("url", "").split("?")[0] == base:
            if item.get("url") != url:  # keep the ?v= cache-bust current across updates
                await resources.async_update_item(item["id"], {"url": url})
            return
    await resources.async_create_item({"res_type": "module", "url": url})
    _LOGGER.debug("Registered OSELIA dashboard resource %s", url)

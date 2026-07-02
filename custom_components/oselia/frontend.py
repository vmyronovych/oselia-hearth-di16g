"""Serve and register the OSELIA dashboard-strategy JS.

The module is served from a static path and loaded two ways:

1. Via `frontend.add_extra_js_url` — loaded on frontend boot, so the custom element is
   defined for in-app navigation and warm reloads. This is the path that actually carries
   the current `?v=` on every start.
2. As a **Lovelace resource** (storage mode) — this is what makes a *cold full-page reload*
   of a strategy dashboard work: the panel loads its resources before resolving the
   `custom:oselia` strategy, so the element is registered in time. `add_extra_js_url` alone
   is not awaited by strategy resolution, so it can race on a cold reload.

Resource registration is deferred to `async_at_started` (so Lovelace's resource collection
is loaded before we touch it, and so it runs immediately on an integration reload of an
already-running HA) and is best-effort: any failure is logged and swallowed rather than
blocking setup — the manual fallback is documented in the README.
"""
from __future__ import annotations

import logging
import os

from homeassistant.components import panel_custom
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.helpers.start import async_at_started
from homeassistant.loader import async_get_integration

from .const import DOMAIN
from .resource_plan import plan_resource_ops

_LOGGER = logging.getLogger(__name__)

_URL_BASE = "/oselia_static"
_STRATEGY_FILE = "oselia-dashboard-strategy.js"
_PANEL_FILE = "oselia-config-panel.js"
_PANEL_URL_PATH = "oselia-config"  # sidebar route: /oselia-config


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

    await _register_config_panel(hass, integration.version)

    async def _register_resource(hass: HomeAssistant) -> None:
        try:
            await _async_register_lovelace_resource(hass, url)
        except Exception:  # noqa: BLE001 - never let resource bookkeeping block anything
            _LOGGER.warning(
                "Could not auto-register the OSELIA dashboard resource; if a full page "
                "reload fails with a strategy timeout, add %s as a JavaScript-module "
                "resource manually (Settings -> Dashboards -> Resources).", url,
                exc_info=True,
            )

    # Defer until Lovelace has loaded its resources (fires immediately if HA is already up).
    async_at_started(hass, _register_resource)


async def _register_config_panel(hass: HomeAssistant, version: str) -> None:
    """Register the OSELIA config panel as a sidebar page (admin-only).

    Idempotent: `panel_custom.async_register_panel` raises if the path is already taken,
    so on an integration reload of a running HA we skip re-registration. The `?v=` busts
    the module cache on upgrade, like the dashboard strategy.
    """
    if _PANEL_URL_PATH in hass.data.get("frontend_panels", {}):
        return
    try:
        await panel_custom.async_register_panel(
            hass,
            frontend_url_path=_PANEL_URL_PATH,
            webcomponent_name="oselia-config-panel",
            module_url=f"{_URL_BASE}/{_PANEL_FILE}?v={version}",
            sidebar_title="OSELIA Config",
            sidebar_icon="mdi:tune-variant",
            require_admin=True,
            embed_iframe=False,
        )
    except ValueError:  # already registered (race on concurrent setup) -- fine
        _LOGGER.debug("OSELIA config panel already registered")


def _storage_resource_collection(hass: HomeAssistant):
    """The Lovelace *storage-mode* resource collection, or None.

    Returns None for YAML-mode resources (user-managed) or if Lovelace isn't ready. Storage
    mode is confirmed both by the mode string and by duck-typing the collection (storage
    collections expose CRUD; YAML ones don't), because the mode attribute's *name* has
    drifted across HA versions: `hass.data["lovelace"]` was a dict with `["mode"]`, then a
    `LovelaceData` dataclass with `.mode` (2024.8+), and `.resource_mode` on newer builds —
    the previous `getattr(..., "resource_mode")` check silently matched none of the shipping
    shapes, so this path never actually ran.
    """
    lovelace = hass.data.get("lovelace")
    if lovelace is None:
        return None
    if isinstance(lovelace, dict):
        resources = lovelace.get("resources")
        mode = lovelace.get("mode")
    else:
        resources = getattr(lovelace, "resources", None)
        mode = getattr(lovelace, "mode", None) or getattr(lovelace, "resource_mode", None)
    # Storage-mode collections support create/update/delete; YAML-mode ones don't.
    if resources is None or not hasattr(resources, "async_create_item"):
        return None
    if mode not in (None, "storage"):
        return None
    return resources


async def _async_register_lovelace_resource(hass: HomeAssistant, url: str) -> None:
    """Add/refresh the strategy module in the Lovelace resource collection (storage mode).

    Reconciles any stale or hand-added entry (stray whitespace, old `?v=`, duplicates) so
    exactly one entry points at the current `?v=` URL — see `resource_plan.plan_resource_ops`.
    """
    resources = _storage_resource_collection(hass)
    if resources is None:
        return
    if hasattr(resources, "async_load") and not getattr(resources, "loaded", False):
        await resources.async_load()
        resources.loaded = True

    plan = plan_resource_ops(list(resources.async_items()), url)
    if plan["create"]:
        await resources.async_create_item({"res_type": "module", "url": plan["create"]})
        _LOGGER.debug("Registered OSELIA dashboard resource %s", url)
    if plan["update"]:
        item_id, new_url = plan["update"]
        await resources.async_update_item(item_id, {"url": new_url})
        _LOGGER.debug("Updated OSELIA dashboard resource to %s", new_url)
    for item_id in plan["delete"]:
        await resources.async_delete_item(item_id)
        _LOGGER.debug("Removed duplicate OSELIA dashboard resource %s", item_id)

"""Serve and register the OSELIA dashboard-strategy JS.

Standard integration pattern for shipping a Lovelace strategy: serve the bundled module
from a static path and load it on every frontend with `add_extra_js_url`, cache-busted by
the integration version so an update actually takes. The module is hand-written (no build
step); see `www/oselia-dashboard-strategy.js`.
"""
from __future__ import annotations

import os

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .const import DOMAIN

_URL_BASE = "/oselia_static"
_STRATEGY_FILE = "oselia-dashboard-strategy.js"


async def async_register(hass: HomeAssistant) -> None:
    www_dir = os.path.join(os.path.dirname(__file__), "www")
    await hass.http.async_register_static_paths(
        [StaticPathConfig(_URL_BASE, www_dir, cache_headers=False)]
    )
    integration = await async_get_integration(hass, DOMAIN)
    url = f"{_URL_BASE}/{_STRATEGY_FILE}?v={integration.version}"
    add_extra_js_url(hass, url)

"""WebSocket command `oselia/dashboard/config`.

The `custom:oselia` dashboard strategy (www/oselia-dashboard-strategy.js) calls this and
returns the result verbatim as its dashboard config. We build it here, server-side, from
live `client.gateways` across every loaded config entry, resolving each entity id from
the entity registry by unique id (robust against `has_entity_name` slugging and user
renames). Layout lives in the HA-free `dashboard` module.

Authenticated (any logged-in user), not admin: every household member who opens the
dashboard must be able to call it.
"""
from __future__ import annotations

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from . import dashboard
from .const import DOMAIN, PINS_PER_CHIP

# hass.data[DOMAIN] key for the logo data URI, read once off-loop at setup.
_LOGO_KEY = "dashboard_logo"

# spec-key -> (entity domain, unique-id suffix after `hearth_<id>`)
_PER_GATEWAY = {
    "diagnostics": ("sensor", "diagnostics"),
    "ip": ("sensor", "diag_ip"),
    "mem_free": ("sensor", "diag_mem_free"),
    "temperature": ("sensor", "diag_temperature"),
    "uptime": ("sensor", "diag_uptime"),
    "reconnects": ("sensor", "diag_reconnects"),
    "dropped": ("sensor", "diag_dropped"),
    "boards": ("sensor", "diag_boards"),
    "boards_ok": ("sensor", "diag_boards_ok"),
    "reset_cause": ("sensor", "diag_reset_cause"),
    "bus_recoveries": ("sensor", "diag_bus_recoveries"),
    "mcp_resets": ("sensor", "diag_mcp_resets"),
    "board_addrs": ("sensor", "diag_board_addrs"),
    "last_input": ("sensor", "diag_last_input"),
    "ethernet": ("binary_sensor", "diag_ethernet"),
    "firmware": ("update", "firmware"),
    "restart": ("button", "reboot"),
    "identify": ("button", "identify"),
    "long_ms": ("number", "long_ms"),
    "double_gap_ms": ("number", "double_gap_ms"),
    "debounce_ms": ("number", "debounce_ms"),
    "log_level": ("select", "log_level"),
    "fault": ("event", "fault"),
}


@callback
def _resolve(hass, ent_reg, domain, unique_id):
    """Entity id for our unique id, but only if it currently has a state.

    `async_get_entity_id` also returns ids for *disabled* entities (e.g. the
    disabled-by-default "Free memory" sensor) and stale registry entries; those have no
    state and would render as an "Entity not found" tile. Skipping stateless ids keeps
    the dashboard to entities that actually resolve."""
    eid = ent_reg.async_get_entity_id(domain, DOMAIN, unique_id)
    if eid is None or hass.states.get(eid) is None:
        return None
    return eid


@callback
def _gateway_spec(hass, ent_reg, dev_reg, entry_id, device_id, boards_total):
    gid = device_id
    prefix = "hearth_%s" % gid

    entities = {
        key: _resolve(hass, ent_reg, edomain, "%s_%s" % (prefix, suffix))
        for key, (edomain, suffix) in _PER_GATEWAY.items()
    }
    # Broker connection is per config entry, not per gateway.
    entities["broker"] = _resolve(hass, ent_reg, "binary_sensor",
                                  "oselia_broker_%s" % entry_id)

    boards = max(int(boards_total or 0), 1)
    board_specs = []
    for b in range(1, boards + 1):
        board_specs.append(dashboard.BoardSpec(
            board=b,
            mcp=_resolve(hass, ent_reg, "binary_sensor", "%s_board%d_mcp" % (prefix, b)),
            mcp_error=_resolve(hass, ent_reg, "sensor",
                               "%s_board%d_mcp_error" % (prefix, b)),
            inputs=[_resolve(hass, ent_reg, "event",
                             "%s_b%d_in%d_event" % (prefix, b, pin))
                    for pin in range(1, PINS_PER_CHIP + 1)],
        ))

    # Friendly title: honour a user rename in the device registry, else "Hearth <id>".
    title = "Hearth %s" % gid
    device = dev_reg.async_get_device(identifiers={(DOMAIN, prefix)})
    if device:
        title = device.name_by_user or device.name or title

    return dashboard.GatewaySpec(device_id=gid, title=title,
                                 entities=entities, boards=board_specs)


@callback
def _collect_specs(hass: HomeAssistant):
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    specs = []
    for entry in hass.config_entries.async_entries(DOMAIN):
        client = getattr(entry, "runtime_data", None)
        gateways = getattr(client, "gateways", None)
        if not gateways:
            continue
        for device_id, gw in gateways.items():
            specs.append(_gateway_spec(hass, ent_reg, dev_reg, entry.entry_id,
                                       device_id, gw.boards_total))
    return specs


@websocket_api.websocket_command({vol.Required("type"): "oselia/dashboard/config"})
@callback
def ws_dashboard_config(hass, connection, msg):
    specs = _collect_specs(hass)
    logo_uri = hass.data.get(DOMAIN, {}).get(_LOGO_KEY)
    config = dashboard.build_dashboard(specs, logo_uri)
    connection.send_result(msg["id"], config)


async def async_register(hass: HomeAssistant) -> None:
    # Read + base64-encode the logo once, off the event loop, so the per-request
    # callback never does blocking file I/O.
    hass.data.setdefault(DOMAIN, {})[_LOGO_KEY] = await hass.async_add_executor_job(
        dashboard.logo_data_uri
    )
    websocket_api.async_register_command(hass, ws_dashboard_config)

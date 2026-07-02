"""WebSocket API for the config panel's bindings.

Admin-only (editing bindings is configuration). The panel is the client:

  * `oselia/bindings/list`   -> every binding with its generated automation config + id.
  * `oselia/bindings/save`   -> create/update a binding; returns the record + its config.
  * `oselia/bindings/delete` -> drop a binding; returns the owned automation id to remove.

The panel POSTs/DELETEs the automations itself via HA's automation config API — this API
only owns the *bindings* (desired state) and hands back the exact config to write, so the
generation logic lives in one place (`generate`) and stays server-side and testable.
"""
from __future__ import annotations

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant

from .bindings import BindingStore
from .const import DOMAIN, GESTURES
from .generate import automation_id, generate_automation, reconcile

_STORE_KEY = "binding_store"

_BINDING_SCHEMA = {
    vol.Optional("id"): str,
    vol.Required("input_entity"): str,
    vol.Required("gesture"): vol.In(GESTURES),
    vol.Required("target_entity"): str,
    vol.Optional("action"): str,
    vol.Optional("params"): dict,
    vol.Optional("name"): str,
}


def _store(hass: HomeAssistant) -> BindingStore:
    return hass.data[DOMAIN][_STORE_KEY]


@websocket_api.websocket_command({vol.Required("type"): "oselia/bindings/list"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_list(hass, connection, msg):
    store = _store(hass)
    await store.async_load()
    items = []
    for binding in store.list():
        try:
            config = generate_automation(binding)
        except ValueError:
            config = None  # surfaced to the panel as "needs attention" rather than hiding
        items.append(
            {
                "binding": binding,
                "automation_id": automation_id(binding["id"]),
                "config": config,
            }
        )
    connection.send_result(msg["id"], {"bindings": items})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "oselia/bindings/save",
        vol.Required("binding"): _BINDING_SCHEMA,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_save(hass, connection, msg):
    store = _store(hass)
    try:
        record = await store.async_save(msg["binding"])
        config = generate_automation(record)
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_binding", str(err))
        return
    connection.send_result(msg["id"], {"binding": record, "config": config})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "oselia/bindings/delete",
        # NB: not "id" -- that key is the reserved WebSocket message id (an int); a binding
        # uuid there is rejected as "incorrectly formatted". Use a distinct param name.
        vol.Required("binding_id"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_delete(hass, connection, msg):
    store = _store(hass)
    binding_id = msg["binding_id"]
    deleted = await store.async_delete(binding_id)
    connection.send_result(
        msg["id"],
        {"deleted": deleted, "automation_id": automation_id(binding_id)},
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "oselia/bindings/status",
        # The panel gathers the current oselia_bind_* automations from HA's config API and
        # passes them here so the diff (source of truth for "customized") stays server-side.
        vol.Required("present"): [
            {vol.Required("id"): str, vol.Optional("config"): vol.Any(dict, None)}
        ],
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_status(hass, connection, msg):
    store = _store(hass)
    await store.async_load()
    connection.send_result(msg["id"], reconcile(store.list(), msg["present"]))


async def async_register(hass: HomeAssistant) -> None:
    hass.data.setdefault(DOMAIN, {})[_STORE_KEY] = BindingStore(hass)
    websocket_api.async_register_command(hass, ws_list)
    websocket_api.async_register_command(hass, ws_save)
    websocket_api.async_register_command(hass, ws_delete)
    websocket_api.async_register_command(hass, ws_status)

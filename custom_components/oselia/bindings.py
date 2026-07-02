"""The bindings store -- the household-level source of truth the config panel owns.

A binding is `(input event entity, gesture) -> (target entity, action, params)` plus a
human name. Bindings live in the integration's own `Store` (`.storage/oselia_bindings`),
not in a config entry: they reference entities by id and span every gateway/broker, so
they're global to the HA instance, like Areas.

A stored binding is a plain dict with the fields `normalize` guarantees:
`{id, input_entity, gesture, target_entity, action, params, name}`.

The store is the *desired state*; `generate.generate_automation` turns each binding into
the owned automation the panel writes through HA's automation config API. Keeping the two
apart is what lets the lifecycle be a faithful mirror (regenerate / orphan-sweep / detect
a user "take control" edit -- all keyed off the `oselia_bind_<id>` automation id).
"""
from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .generate import normalize

STORAGE_VERSION = 1
STORAGE_KEY = "oselia_bindings"


class BindingStore:
    """Async CRUD over the persisted bindings (loaded once, then in-memory)."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self._bindings: dict[str, dict] = {}
        self._loaded = False

    async def async_load(self) -> None:
        if self._loaded:
            return
        data = await self._store.async_load()
        self._bindings = dict((data or {}).get("bindings") or {})
        self._loaded = True

    def list(self) -> list[dict]:
        return list(self._bindings.values())

    def get(self, binding_id: str) -> dict | None:
        return self._bindings.get(binding_id)

    async def async_save(self, raw: dict) -> dict:
        """Create (no id) or update (id present) one binding; returns the stored record."""
        await self.async_load()
        record = normalize(raw)
        self._bindings[record["id"]] = record
        await self._persist()
        return record

    async def async_delete(self, binding_id: str) -> bool:
        await self.async_load()
        existed = self._bindings.pop(binding_id, None) is not None
        if existed:
            await self._persist()
        return existed

    async def _persist(self) -> None:
        await self._store.async_save({"bindings": self._bindings})

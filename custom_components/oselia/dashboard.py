"""Build the OSELIA Hearth Lovelace dashboard config as plain dicts.

This module is intentionally **HA-free** (only stdlib) so it is unit-testable without a
Home Assistant runtime. The live integration resolves entity ids from the entity
registry and hands them to `build_dashboard` via `GatewaySpec`; this module never
touches `hass`.

Output shape matches what a custom Lovelace *dashboard strategy* must return:
`{"title": ..., "views": [...]}`. See `websocket.py` (server side that fills the specs)
and `www/oselia-dashboard-strategy.js` (thin client that fetches and returns this).

Entity ids may be `None` when an entity is not yet registered (device just seen, board
count not resolved). Every card builder skips a `None` entity, so a partially-known
gateway still renders a coherent view instead of erroring.
"""
from __future__ import annotations

import base64
import os
from dataclasses import dataclass, field

TITLE = "OSELIA Hearth"

# Desktop columns for a Sections view. A section with column_span == this spans a full
# row (clamped down to the available column count on narrower/mobile widths).
_MAX_COLUMNS = 3

_LOGO_SVG = os.path.join(os.path.dirname(__file__), "hearth_logo.svg")

# Diagnostic sensors for the (bottom) Diagnostics section: (spec-key, label).
_DIAG_SENSORS = [
    ("ip", "IP address"),
    ("mem_free", "Free memory"),
    ("boards", "Input boards"),
    ("boards_ok", "Boards responding"),
    ("reset_cause", "Last reset"),
    ("reconnects", "Reconnects"),
    ("dropped", "Dropped events"),
    ("bus_recoveries", "I²C bus recoveries"),
    ("mcp_resets", "MCP resets"),
    ("board_addrs", "Board addresses"),
]


@dataclass
class BoardSpec:
    """Resolved entity ids for one input board (1-based)."""

    board: int
    mcp: str | None = None          # binary_sensor: MCP chip health
    mcp_error: str | None = None    # sensor: MCP last error
    inputs: list[str] = field(default_factory=list)  # event entity ids (may be empty)


@dataclass
class GatewaySpec:
    """Everything needed to render one gateway view. `entities` maps a stable key ->
    resolved entity id (or None). `boards` are the per-board specs."""

    device_id: str
    title: str
    entities: dict[str, str | None] = field(default_factory=dict)
    boards: list[BoardSpec] = field(default_factory=list)

    @property
    def path(self) -> str:
        return "gw-%s" % self.device_id.lower()

    def eid(self, key: str) -> str | None:
        return self.entities.get(key)


# --- primitive card builders (each returns None when its entity is missing) ---------
def _tile(entity, name=None, **extra):
    if not entity:
        return None
    d = {"type": "tile", "entity": entity}
    if name:
        d["name"] = name
    d.update(extra)
    return d


def _heading(text, icon=None):
    c = {"type": "heading", "heading": text, "heading_style": "title"}
    if icon:
        c["icon"] = icon
    return c


def _compact(*cards):
    """Drop the None cards a `_tile` may have produced."""
    return [c for c in cards if c is not None]


def logo_data_uri() -> str | None:
    """The bundled logo as a self-contained data URI, or None if unreadable."""
    try:
        with open(_LOGO_SVG, "rb") as f:
            return "data:image/svg+xml;base64," + base64.b64encode(f.read()).decode()
    except OSError:
        return None


def _logo_card(uri):
    return {"type": "picture", "image": uri, "tap_action": {"action": "none"},
            "alt_text": TITLE}


def _feed_error_note(fw_entity):
    """A markdown card that only shows when the firmware update feed errored."""
    if not fw_entity:
        return None
    expr = "state_attr('%s', 'release_feed_error')" % fw_entity
    return {
        "type": "markdown",
        "show_empty": False,
        "content": ("{% set e = " + expr + " %}"
                    "{% if e %}### ⚠️ Firmware updates unavailable\n\n{{ e }}{% endif %}"),
    }


# --- sections of a single gateway view ----------------------------------------------
def _status_section(gw: GatewaySpec, logo_uri):
    cards = []
    if logo_uri:
        cards.append(_logo_card(logo_uri))
    cards.append(_heading("Status", "mdi:heart-pulse"))
    cards += _compact(
        _tile(gw.eid("diagnostics"), "Health"),
        _tile(gw.eid("firmware"), "Firmware",
              features=[{"type": "update-actions", "backup": False}]),
    )
    note = _feed_error_note(gw.eid("firmware"))
    if note:
        cards.append(note)
    cards += _compact(
        _tile(gw.eid("ethernet"), "Ethernet"),
        _tile(gw.eid("broker"), "Broker"),
        _tile(gw.eid("last_input"), "Last input"),
        _tile(gw.eid("uptime"), "Uptime"),
        _tile(gw.eid("temperature"), "Temperature"),
    )
    return {"type": "grid", "cards": cards}


def _activity_section(gw: GatewaySpec):
    """A single device-scoped Logbook: wall-switch gestures + faults, one feed."""
    entities = [b_input for b in gw.boards for b_input in b.inputs if b_input]
    fault = gw.eid("fault")
    if fault:
        entities.append(fault)
    if not entities:
        return None
    # Full-width row of its own, below the Status/Controls/Diagnostics columns.
    return {"type": "grid", "column_span": _MAX_COLUMNS, "cards": [
        _heading("Activity", "mdi:history"),
        {"type": "logbook", "entities": entities, "hours_to_show": 72},
    ]}


def _controls_section(gw: GatewaySpec):
    cards = [_heading("Controls & configuration", "mdi:tune-vertical")]
    cards += _compact(
        _tile(gw.eid("restart"), "Restart"),
        _tile(gw.eid("identify"), "Identify"),
    )
    config_rows = [
        (gw.eid("long_ms"), "Long press"),
        (gw.eid("double_gap_ms"), "Double-tap window"),
        (gw.eid("debounce_ms"), "Debounce"),
        (gw.eid("log_level"), "Log level"),
    ]
    rows = [{"entity": e, "name": n} for e, n in config_rows if e]
    if rows:
        cards.append({"type": "entities", "title": "Configuration",
                      "show_header_toggle": False, "entities": rows})
    return {"type": "grid", "cards": cards}


def _diagnostics_section(gw: GatewaySpec):
    cards = [_heading("Diagnostics", "mdi:stethoscope")]
    cards += _compact(*[_tile(gw.eid(key), label) for key, label in _DIAG_SENSORS])
    for b in gw.boards:
        cards += _compact(
            _tile(b.mcp, "Board %d · MCP chip" % b.board),
            _tile(b.mcp_error, "Board %d · MCP last error" % b.board),
        )
    return {"type": "grid", "cards": cards}


def build_view(gw: GatewaySpec, logo_uri=None):
    """One Sections view for a single gateway.

    Desktop: Status | Controls & configuration | Diagnostics across the top row, then
    Activity as a full-width row beneath. Mobile: those four stacked in that order.
    """
    sections = [_status_section(gw, logo_uri),
                _controls_section(gw),
                _diagnostics_section(gw)]
    activity = _activity_section(gw)
    if activity:
        sections.append(activity)
    return {"type": "sections", "title": gw.title, "path": gw.path,
            "icon": "mdi:home-lightning-bolt", "max_columns": _MAX_COLUMNS,
            "sections": sections}


def build_overview_view(specs, logo_uri=None):
    """A summary tab (Health/Firmware/Ethernet per unit) shown only for 2+ gateways."""
    cards = []
    if logo_uri:
        cards.append(_logo_card(logo_uri))
    cards.append(_heading(TITLE, "mdi:view-dashboard"))
    for gw in specs:
        cards.append(_heading(gw.title, "mdi:home-lightning-bolt"))
        cards += _compact(
            _tile(gw.eid("diagnostics"), "Health"),
            _tile(gw.eid("firmware"), "Firmware"),
            _tile(gw.eid("ethernet"), "Ethernet"),
        )
    return {"type": "sections", "title": "Overview", "path": "overview",
            "icon": "mdi:view-dashboard", "max_columns": _MAX_COLUMNS,
            "sections": [{"type": "grid", "cards": cards}]}


def _placeholder_view():
    return {"type": "sections", "title": TITLE, "path": "overview",
            "icon": "mdi:home-lightning-bolt", "sections": [{"type": "grid", "cards": [
                {"type": "markdown", "content":
                 ("## No OSELIA gateways discovered yet\n\n"
                  "This dashboard fills in automatically once a Hearth gateway reports "
                  "to the broker. Check that the **OSELIA Hearth** integration is set up "
                  "and the gateway is powered and on the network.")}]}]}


def build_dashboard(specs, logo_uri=None):
    """Full dashboard config for the strategy: `{title, views}`.

    - no gateways -> a single friendly placeholder view;
    - one gateway -> its view (logo on it);
    - many gateways -> an Overview tab first (logo there), then one view per gateway,
      sorted by device id for a stable tab order.
    """
    specs = sorted(specs, key=lambda g: g.device_id.lower())
    if not specs:
        return {"title": TITLE, "views": [_placeholder_view()]}
    if len(specs) == 1:
        return {"title": TITLE, "views": [build_view(specs[0], logo_uri)]}
    views = [build_overview_view(specs, logo_uri)]
    views += [build_view(gw) for gw in specs]
    return {"title": TITLE, "views": views}


# --- resident-facing dashboard (HH#20): per-Area lights + covers ---------------------
# Separate audience from the diagnostics dashboard above: this is the daily-use surface a
# resident opens, and the answer to "a momentary wall button can't show state" -- the
# dashboard shows the *authoritative* relay/cover state. Built from bindings grouped by
# HA Area (see websocket._resident_area_specs), so it regenerates from live config with
# nothing to hand-maintain.
RESIDENT_TITLE = "Home"

# Sort so a real room always precedes the catch-all bucket, then alphabetical.
_UNASSIGNED = "Unassigned"


@dataclass
class AreaSpec:
    """One room's resident-facing entities. `lights` are relay `switch` entity ids;
    `covers` are `cover` entity ids. Either list may be empty."""

    name: str
    lights: list[str] = field(default_factory=list)
    covers: list[str] = field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return not self.lights and not self.covers


def _cover_tile(entity):
    # Native cover controls on a tile: open/stop/close buttons + a position slider.
    return {
        "type": "tile",
        "entity": entity,
        "features": [
            {"type": "cover-open-close"},
            {"type": "cover-position"},
        ],
    }


def _area_section(area: AreaSpec):
    """A heading for the room, then a tile per light and a cover tile per shutter."""
    cards = [_heading(area.name, "mdi:home-outline")]
    cards += [_tile(e) for e in area.lights]
    cards += [_cover_tile(e) for e in area.covers]
    return {"type": "grid", "cards": cards}


def _resident_placeholder_view():
    return {"type": "sections", "title": RESIDENT_TITLE, "path": "home",
            "icon": "mdi:sofa", "sections": [{"type": "grid", "cards": [
                {"type": "markdown", "content":
                 ("## No rooms set up yet\n\n"
                  "This view fills in automatically from your **bindings**. Open "
                  "**OSELIA Config** in the sidebar, bind some wall-switch inputs to "
                  "lights and roller shutters, and assign those to Areas — they'll appear "
                  "here grouped by room.")}]}]}


def build_resident_dashboard(areas, logo_uri=None):
    """Resident dashboard config `{title, views}`: one 'Home' view, a section per Area.

    Areas arrive pre-resolved and pre-sorted (see websocket). Empty areas are dropped; if
    nothing is bound at all, a friendly placeholder points at the config panel.
    """
    areas = [a for a in areas if not a.is_empty]
    if not areas:
        return {"title": RESIDENT_TITLE, "views": [_resident_placeholder_view()]}
    sections = []
    if logo_uri:
        sections.append({"type": "grid", "cards": [_logo_card(logo_uri)]})
    sections += [_area_section(a) for a in areas]
    return {"title": RESIDENT_TITLE, "views": [{
        "type": "sections", "title": RESIDENT_TITLE, "path": "home", "icon": "mdi:sofa",
        "max_columns": _MAX_COLUMNS, "sections": sections}]}

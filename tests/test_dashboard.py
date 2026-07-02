"""Unit tests for the HA-free dashboard config builder.

No Home Assistant runtime needed: `custom_components.oselia.dashboard` is pure stdlib.
Run with `python -m pytest tests/` from the repo root.
"""
import os
import sys

# Import the HA-free module directly, bypassing the package __init__ (which imports HA).
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                "custom_components", "oselia"))

import dashboard  # noqa: E402
from dashboard import BoardSpec, GatewaySpec  # noqa: E402


def _full_entities(gid):
    """A fully-registered gateway: every per-view key resolved to a plausible id."""
    p = "hearth_%s" % gid
    return {
        "diagnostics": "sensor.%s_diagnostics" % p,
        "firmware": "update.%s_firmware" % p,
        "ethernet": "binary_sensor.%s_ethernet" % p,
        "broker": "binary_sensor.oselia_broker_entry",
        "last_input": "sensor.%s_last_input" % p,
        "uptime": "sensor.%s_uptime" % p,
        "temperature": "sensor.%s_temperature" % p,
        "restart": "button.%s_restart" % p,
        "identify": "button.%s_identify" % p,
        "long_ms": "number.%s_long" % p,
        "double_gap_ms": "number.%s_double" % p,
        "debounce_ms": "number.%s_debounce" % p,
        "log_level": "select.%s_log_level" % p,
        "fault": "event.%s_fault" % p,
        "ip": "sensor.%s_ip" % p,
        "mem_free": "sensor.%s_mem" % p,
        "boards": "sensor.%s_boards" % p,
        "boards_ok": "sensor.%s_boards_ok" % p,
        "reset_cause": "sensor.%s_reset" % p,
        "reconnects": "sensor.%s_reconnects" % p,
        "dropped": "sensor.%s_dropped" % p,
        "bus_recoveries": "sensor.%s_bus" % p,
        "mcp_resets": "sensor.%s_mcp_resets" % p,
        "board_addrs": "sensor.%s_addrs" % p,
    }


def _gw(gid="abc123", title=None, boards=1):
    p = "hearth_%s" % gid
    board_specs = [
        BoardSpec(board=b,
                  mcp="binary_sensor.%s_board%d_mcp" % (p, b),
                  mcp_error="sensor.%s_board%d_mcp_error" % (p, b),
                  inputs=["event.%s_b%d_in%d" % (p, b, pin) for pin in range(1, 17)])
        for b in range(1, boards + 1)
    ]
    return GatewaySpec(device_id=gid, title=title or "Hearth %s" % gid,
                       entities=_full_entities(gid), boards=board_specs)


def _iter_cards(view):
    for section in view.get("sections", []):
        yield from section.get("cards", [])


def _card_types(view):
    return [c["type"] for c in _iter_cards(view)]


# --- top-level shape ----------------------------------------------------------------
def test_no_gateways_gives_single_placeholder_view():
    cfg = dashboard.build_dashboard([])
    assert len(cfg["views"]) == 1
    types = _card_types(cfg["views"][0])
    assert types == ["markdown"]


def test_single_gateway_has_no_overview_tab():
    cfg = dashboard.build_dashboard([_gw()])
    assert len(cfg["views"]) == 1
    assert cfg["views"][0]["path"] == "gw-abc123"


def test_multiple_gateways_prepend_overview_sorted_by_id():
    cfg = dashboard.build_dashboard([_gw("ffff01"), _gw("00aa02")])
    paths = [v["path"] for v in cfg["views"]]
    assert paths == ["overview", "gw-00aa02", "gw-ffff01"]


def test_logo_on_single_view_but_not_per_gateway_when_overview_exists():
    logo = "data:image/svg+xml;base64,AAAA"
    single = dashboard.build_dashboard([_gw()], logo)
    assert any(c["type"] == "picture" for c in _iter_cards(single["views"][0]))

    multi = dashboard.build_dashboard([_gw("a1"), _gw("a2")], logo)
    overview, first_gw = multi["views"][0], multi["views"][1]
    assert any(c["type"] == "picture" for c in _iter_cards(overview))
    assert not any(c["type"] == "picture" for c in _iter_cards(first_gw))


# --- per-gateway view content -------------------------------------------------------
def test_view_sections_in_order():
    view = dashboard.build_view(_gw())
    titles = [s["cards"][0]["heading"] for s in view["sections"]]
    assert titles == ["Status", "Controls & configuration", "Diagnostics", "Activity"]


def test_activity_is_full_width_last_row():
    view = dashboard.build_view(_gw(boards=2))
    activity = view["sections"][-1]
    assert activity["cards"][0]["heading"] == "Activity"
    # Spans the whole row, beneath the three top columns.
    assert activity["column_span"] == view["max_columns"]


def test_activity_logbook_includes_all_inputs_and_fault():
    view = dashboard.build_view(_gw(boards=2))
    logbook = next(c for c in _iter_cards(view) if c["type"] == "logbook")
    # 2 boards * 16 inputs + 1 fault entity.
    assert len(logbook["entities"]) == 33
    assert any(e.endswith("_fault") for e in logbook["entities"])


def test_diagnostics_has_per_board_mcp_but_no_input_tiles():
    view = dashboard.build_view(_gw(boards=2))
    diag = next(s for s in view["sections"]
                if s["cards"][0].get("heading") == "Diagnostics")
    labels = [c.get("name", "") for c in diag["cards"] if c["type"] == "tile"]
    assert "Board 1 · MCP chip" in labels
    assert "Board 2 · MCP last error" in labels
    # No wall-switch input tiles anywhere in the view.
    tile_entities = [c["entity"] for c in _iter_cards(view) if c["type"] == "tile"]
    assert not any("_in" in e and "event." in e for e in tile_entities)


def test_missing_entities_are_skipped_not_rendered_as_broken_cards():
    gw = _gw()
    gw.entities["temperature"] = None
    gw.entities["firmware"] = None
    view = dashboard.build_view(gw)
    entities = [c["entity"] for c in _iter_cards(view) if c["type"] == "tile"]
    assert all(e for e in entities)  # no None entity leaked into a tile
    # feed-error markdown is tied to firmware; gone when firmware is missing.
    assert not any(c.get("type") == "markdown" and "release_feed_error" in c.get(
        "content", "") for c in _iter_cards(view))


def test_unresolved_board_count_still_renders_one_board_worth_of_activity():
    # boards=1 (the fallback the WS layer applies) still yields a logbook.
    view = dashboard.build_view(_gw(boards=1))
    assert any(c["type"] == "logbook" for c in _iter_cards(view))


def test_registry_rename_is_used_as_view_title():
    view = dashboard.build_view(_gw(title="Living room"))
    assert view["title"] == "Living room"

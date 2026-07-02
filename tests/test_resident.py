"""Unit tests for the HA-free resident dashboard builder (HH#20).

No Home Assistant runtime needed: `custom_components.oselia.dashboard` is pure stdlib.
Run with `python -m pytest tests/` from the repo root.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                "custom_components", "oselia"))

import dashboard  # noqa: E402
from dashboard import AreaSpec, build_resident_dashboard  # noqa: E402


def _sections(cfg):
    assert len(cfg["views"]) == 1
    return cfg["views"][0]["sections"]


def _card_types(section):
    return [c.get("type") for c in section["cards"]]


def test_empty_when_no_areas_shows_placeholder():
    cfg = build_resident_dashboard([])
    assert cfg["title"] == "Home"
    types = _card_types(_sections(cfg)[0])
    assert types == ["markdown"]  # friendly "no rooms yet" pointer


def test_area_with_light_and_cover_renders_heading_tile_and_cover_tile():
    area = AreaSpec(name="Kitchen", lights=["switch.kitchen"], covers=["cover.kitchen_blind"])
    cfg = build_resident_dashboard([area])
    sec = _sections(cfg)[0]
    cards = sec["cards"]
    assert cards[0] == {"type": "heading", "heading": "Kitchen", "heading_style": "title",
                        "icon": "mdi:home-outline"}
    light = cards[1]
    assert light == {"type": "tile", "entity": "switch.kitchen"}
    cover = cards[2]
    assert cover["type"] == "tile" and cover["entity"] == "cover.kitchen_blind"
    feats = [f["type"] for f in cover["features"]]
    assert feats == ["cover-open-close", "cover-position"]  # up/stop/down + slider


def test_empty_areas_are_dropped():
    areas = [AreaSpec(name="Empty"), AreaSpec(name="Hall", lights=["switch.hall"])]
    sections = _sections(build_resident_dashboard(areas))
    headings = [c["heading"] for s in sections for c in s["cards"] if c.get("type") == "heading"]
    assert headings == ["Hall"]


def test_one_section_per_nonempty_area():
    areas = [
        AreaSpec(name="Bedroom", lights=["switch.bed"]),
        AreaSpec(name="Bathroom", covers=["cover.bath"]),
    ]
    assert len(_sections(build_resident_dashboard(areas))) == 2


def test_logo_prepended_as_first_section_when_present():
    area = AreaSpec(name="Hall", lights=["switch.hall"])
    sections = _sections(build_resident_dashboard([area], logo_uri="data:image/svg+xml;base64,x"))
    assert sections[0]["cards"][0]["type"] == "picture"
    assert sections[1]["cards"][0]["heading"] == "Hall"


def test_all_empty_areas_fall_back_to_placeholder():
    cfg = build_resident_dashboard([AreaSpec(name="Nada")])
    assert _card_types(_sections(cfg)[0]) == ["markdown"]

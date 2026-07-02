"""Unit tests for the HA-free Lovelace-resource reconciliation planner.

No Home Assistant runtime needed: `custom_components.oselia.resource_plan` is pure stdlib.
Run with `python -m pytest tests/` from the repo root.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                "custom_components", "oselia"))

import resource_plan  # noqa: E402
from resource_plan import plan_resource_ops  # noqa: E402

URL = "/oselia_static/oselia-dashboard-strategy.js?v=0.3.2"


def test_create_when_no_matching_resource():
    plan = plan_resource_ops([], URL)
    assert plan == {"create": URL, "update": None, "delete": []}


def test_unrelated_resources_are_ignored():
    items = [{"id": "x", "url": "/hacsfiles/foo/foo.js?v=1"}]
    assert plan_resource_ops(items, URL)["create"] == URL


def test_noop_when_already_current():
    items = [{"id": "a", "url": URL}]
    assert plan_resource_ops(items, URL) == {
        "create": None, "update": None, "delete": []}


def test_update_bumps_stale_version_in_place():
    items = [{"id": "a", "url": "/oselia_static/oselia-dashboard-strategy.js?v=0.3.0"}]
    plan = plan_resource_ops(items, URL)
    assert plan == {"create": None, "update": ("a", URL), "delete": []}


def test_heals_hand_added_entry_with_leading_space():
    # Mirrors the real .storage entry: a manually pasted URL with a stray leading space
    # and an old ?v=. It must be matched (not duplicated) and rewritten to the clean URL.
    items = [{"id": "a",
              "url": " /oselia_static/oselia-dashboard-strategy.js?v=0.3.0"}]
    plan = plan_resource_ops(items, URL)
    assert plan == {"create": None, "update": ("a", URL), "delete": []}


def test_dedupes_extra_entries_keeping_first():
    items = [
        {"id": "a", "url": "/oselia_static/oselia-dashboard-strategy.js?v=0.3.0"},
        {"id": "b", "url": " /oselia_static/oselia-dashboard-strategy.js?v=0.3.1"},
        {"id": "keep-me", "url": "/hacsfiles/other/other.js"},
    ]
    plan = plan_resource_ops(items, URL)
    assert plan == {"create": None, "update": ("a", URL), "delete": ["b"]}


def test_dedupes_even_when_kept_entry_is_already_current():
    items = [
        {"id": "a", "url": URL},
        {"id": "b", "url": "/oselia_static/oselia-dashboard-strategy.js?v=0.3.0"},
    ]
    plan = plan_resource_ops(items, URL)
    assert plan == {"create": None, "update": None, "delete": ["b"]}

"""Unit tests for the HA-free binding -> automation generation + validation.

No Home Assistant runtime needed: `custom_components.oselia.generate` is pure stdlib.
Run with `python -m pytest tests/` from the repo root.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                "custom_components", "oselia"))

import generate  # noqa: E402
from generate import (  # noqa: E402
    automation_id,
    binding_id_from_automation,
    generate_automation,
    normalize,
    reconcile,
)

SWITCH = {
    "id": "u1",
    "input_entity": "event.hearth_x_b1_in1",
    "gesture": "single",
    "target_entity": "switch.kitchen",
    "name": "Kitchen ceiling",
}
COVER = {
    "id": "u2",
    "input_entity": "event.hearth_x_b1_in2",
    "gesture": "long",
    "target_entity": "cover.living",
    "action": "open",
    "name": "Living shutter",
}


# ---- automation id ownership ----
def test_automation_id_round_trips():
    assert automation_id("abc") == "oselia_bind_abc"
    assert binding_id_from_automation("oselia_bind_abc") == "abc"


def test_binding_id_from_foreign_automation_is_none():
    assert binding_id_from_automation("automation.something_else") is None
    assert binding_id_from_automation("oselia_bind_") is None  # empty uuid -> not ours


# ---- switch generation ----
def test_switch_toggle_uses_relay_blueprint():
    a = generate_automation(SWITCH)
    assert a["id"] == "oselia_bind_u1"
    assert a["alias"] == "Kitchen ceiling — single press"
    ub = a["use_blueprint"]
    assert ub["path"] == "vmyronovych/oselia_button_to_relay.yaml"
    assert ub["input"] == {
        "oselia_event": "event.hearth_x_b1_in1",
        "gesture": "single",
        "relay": "switch.kitchen",
        "relay_action": "toggle",
    }


def test_switch_pulse_emits_duration():
    a = generate_automation({**SWITCH, "action": "pulse", "params": {"pulse_duration": 1.5}})
    assert a["use_blueprint"]["input"]["pulse_duration"] == 1.5


def test_switch_non_pulse_omits_duration():
    assert "pulse_duration" not in generate_automation(SWITCH)["use_blueprint"]["input"]


# ---- cover generation ----
def test_cover_open_uses_cover_blueprint_with_stop_default():
    ci = generate_automation(COVER)["use_blueprint"]
    assert ci["path"] == "vmyronovych/oselia_button_to_cover.yaml"
    assert ci["input"]["cover"] == "cover.living"
    assert ci["input"]["cover_action"] == "open"
    assert ci["input"]["stop_if_moving"] is True


def test_cover_stop_if_moving_override():
    a = generate_automation({**COVER, "params": {"stop_if_moving": False}})
    assert a["use_blueprint"]["input"]["stop_if_moving"] is False


def test_empty_action_falls_back_to_domain_default():
    assert generate_automation({**SWITCH, "action": ""})["use_blueprint"]["input"]["relay_action"] == "toggle"
    assert generate_automation({**COVER, "action": ""})["use_blueprint"]["input"]["cover_action"] == "open"


def test_alias_without_name_uses_target():
    a = generate_automation({**SWITCH, "name": ""})
    assert a["alias"] == "switch.kitchen — single press"


# ---- validation ----
@pytest.mark.parametrize("bad, needle", [
    ({**SWITCH, "target_entity": "light.foo"}, "unsupported target domain"),
    ({**SWITCH, "gesture": "triple"}, "unknown gesture"),
    ({**COVER, "action": "blimp"}, "not valid"),
    ({"id": "x", "gesture": "single", "target_entity": "switch.y"}, "missing required"),
])
def test_generate_rejects_bad_bindings(bad, needle):
    with pytest.raises(ValueError, match=needle):
        generate_automation(bad)


# ---- normalize gate ----
def test_normalize_assigns_uuid_when_absent():
    rec = normalize({k: v for k, v in SWITCH.items() if k != "id"})
    assert rec["id"] and len(rec["id"]) == 32  # uuid4().hex


def test_normalize_preserves_id_and_strips_name():
    rec = normalize({**SWITCH, "name": "  Hall  "})
    assert rec["id"] == "u1" and rec["name"] == "Hall"


def test_normalize_defaults_action_and_params():
    rec = normalize({k: v for k, v in SWITCH.items() if k not in ("action", "params")})
    assert rec["action"] == "" and rec["params"] == {}


@pytest.mark.parametrize("bad, needle", [
    ({"input_entity": "event.x", "gesture": "long"}, "missing fields"),  # no target
    ({"input_entity": "event.x", "gesture": "nope", "target_entity": "cover.a"}, "invalid gesture"),
    ({"input_entity": "event.x", "gesture": "long", "target_entity": "light.a"}, "unsupported target"),
])
def test_normalize_rejects_bad_input(bad, needle):
    with pytest.raises(ValueError, match=needle):
        normalize(bad)


# ---- reconcile (the two-way mirror) ----
def _present(binding):
    """The automation config a freshly-generated binding would appear as on disk."""
    return {"id": automation_id(binding["id"]), "config": generate_automation(binding)}


def test_reconcile_ok_when_present_matches():
    r = reconcile([SWITCH], [_present(SWITCH)])
    assert r == {"ok": ["oselia_bind_u1"], "missing": [], "customized": [],
                 "orphans": [], "invalid": []}


def test_reconcile_missing_when_no_automation():
    r = reconcile([SWITCH], [])
    assert r["missing"] == ["oselia_bind_u1"] and r["ok"] == []


def test_reconcile_orphan_when_binding_gone():
    r = reconcile([], [_present(SWITCH)])
    assert r["orphans"] == ["oselia_bind_u1"]


def test_reconcile_customized_when_inputs_edited():
    p = _present(SWITCH)
    p["config"]["use_blueprint"]["input"]["relay_action"] = "turn_on"  # user edit
    r = reconcile([SWITCH], [p])
    assert r["customized"] == ["oselia_bind_u1"] and r["ok"] == []


def test_reconcile_customized_when_take_control_expands_blueprint():
    # "Take control" removes use_blueprint entirely -> treated as customized, never clobbered.
    p = {"id": "oselia_bind_u1", "config": {"id": "oselia_bind_u1", "alias": "x",
         "trigger": [], "action": []}}
    assert reconcile([SWITCH], [p])["customized"] == ["oselia_bind_u1"]


def test_reconcile_alias_rename_is_not_customized():
    p = _present(SWITCH)
    p["config"]["alias"] = "My renamed automation"  # cosmetic only
    assert reconcile([SWITCH], [p])["ok"] == ["oselia_bind_u1"]


def test_reconcile_invalid_binding_reported_not_missing():
    bad = {**SWITCH, "id": "bad1", "target_entity": "light.nope"}
    r = reconcile([bad], [])
    assert r["invalid"] == ["bad1"] and r["missing"] == []

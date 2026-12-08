"""Tests for multi-target entity support across CronoStar backend."""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.data_entry_flow import FlowResultType

from custom_components.cronostar.config_flow import CronoStarConfigFlow
from custom_components.cronostar.const import (
    CONF_GLOBAL_PREFIX,
    CONF_NAME,
    CONF_PRESET,
    CONF_TARGET_ENTITY,
    DOMAIN,
)
from custom_components.cronostar.coordinator import CronoStarCoordinator
from custom_components.cronostar.sensor import CronoStarCurrentSensor
from custom_components.cronostar.setup.services import setup_services
from custom_components.cronostar.utils.targets import (
    collect_targets,
    invalid_targets,
    merge_target_update,
    normalize_target_fields,
    parse_targets,
)


def run(coro):
    return asyncio.run(coro)


def test_target_helpers():
    assert parse_targets("switch.a, switch.b; switch.a\nswitch.c") == [
        "switch.a",
        "switch.b",
        "switch.c",
    ]
    assert collect_targets({"target_entity": "switch.a", "target_entities": ["switch.a", "switch.b"]}) == [
        "switch.a",
        "switch.b",
    ]
    assert invalid_targets(["switch.a", "bad_entity"]) == ["bad_entity"]
    assert normalize_target_fields({"target_entity": "switch.a"}) == {"target_entity": "switch.a"}
    assert normalize_target_fields({"target_entity": "switch.a, switch.b"}) == {
        "target_entity": "switch.a",
        "target_entities": ["switch.a", "switch.b"],
    }
    # merge_target_update preserves existing extra targets if meta omits target_entities for same primary
    assert merge_target_update(
        {"target_entity": "switch.a"},
        {"target_entity": "switch.a", "target_entities": ["switch.a", "switch.b"]},
    ) == ["switch.a", "switch.b"]
    # Explicit empty target_entities clears extras
    assert merge_target_update(
        {"target_entity": "switch.a", "target_entities": []},
        {"target_entity": "switch.a", "target_entities": ["switch.a", "switch.b"]},
    ) == ["switch.a"]


def test_coordinator_applies_schedule_to_multiple_targets(hass):
    entry = MagicMock()
    entry.entry_id = "multi_entry"
    entry.title = "CronoStar: Multi"
    entry.data = {
        CONF_NAME: "Multi",
        CONF_PRESET: "generic_switch",
        CONF_TARGET_ENTITY: "switch.one",
        "target_entities": ["switch.one", "switch.two", "switch.offline"],
        CONF_GLOBAL_PREFIX: "cronostar_multi_",
    }
    entry.options = {}

    storage = MagicMock()
    storage.list_profiles = AsyncMock(return_value=["cronostar_multi_data.json"])
    storage.load_profile_cached = AsyncMock(
        return_value={
            "profiles": {
                "Default": {
                    "schedule": [{"time": "00:00", "value": 1.0}],
                }
            }
        }
    )
    hass.data[DOMAIN] = {"storage_manager": storage, "version": "7.0.0"}

    def _get_state(eid):
        if eid in ("switch.one", "switch.two"):
            return MagicMock(state="off")
        if eid == "switch.offline":
            return MagicMock(state=STATE_UNAVAILABLE)
        return None

    hass.states.get = MagicMock(side_effect=_get_state)
    hass.services.async_call = AsyncMock()

    coord = CronoStarCoordinator(hass, entry)
    run(coord.apply_schedule())

    called_entities = [c.args[2]["entity_id"] for c in hass.services.async_call.call_args_list]
    assert called_entities == ["switch.one", "switch.two"]

    sensor = CronoStarCurrentSensor(coord)
    assert sensor.extra_state_attributes["target_entities"] == [
        "switch.one",
        "switch.two",
        "switch.offline",
    ]


def test_apply_now_supports_multiple_targets(hass):
    ps = MagicMock()
    ps.get_profile_data = AsyncMock(return_value={"schedule": [{"time": "00:00", "value": 1.0}]})
    hass.data[DOMAIN] = {"settings_manager": MagicMock()}

    with patch("custom_components.cronostar.setup.services.ProfileService", return_value=ps):
        run(setup_services(hass, MagicMock()))

    call_data = {
        "target_entity": "switch.one",
        "target_entities": ["switch.one", "switch.two"],
        "profile_name": "Default",
        "preset_type": "generic_switch",
        "global_prefix": "cronostar_multi_",
    }
    run(hass.services.async_call(DOMAIN, "apply_now", call_data))

    called_entities = [
        c.args[2]["entity_id"]
        for c in hass.services.async_call.call_args_list
        if c.args[0] == "switch" and c.args[1] == "turn_on"
    ]
    assert called_entities == ["switch.one", "switch.two"]


def test_config_flow_comma_separated_targets(hass):
    flow = CronoStarConfigFlow()
    flow.hass = hass

    res = run(
        flow.async_step_controller(
            user_input={
                CONF_NAME: "Multi",
                CONF_PRESET: "generic_switch",
                CONF_TARGET_ENTITY: "switch.one, switch.two",
                CONF_GLOBAL_PREFIX: "cronostar_multi_",
            }
        )
    )
    assert res["type"] == FlowResultType.FORM
    assert res["step_id"] == "card_config"
    assert flow._controller_data[CONF_TARGET_ENTITY] == "switch.one"
    assert flow._controller_data["target_entities"] == ["switch.one", "switch.two"]

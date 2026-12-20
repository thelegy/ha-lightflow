"""Configure and edit virtual lamps through Home Assistant."""

from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    SOURCE_USER,
    ConfigEntryState,
)
from homeassistant.const import STATE_OFF
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from custom_components.lightflow.const import DOMAIN


async def test_migrate_weighted_overlap(hass, add_bulb, add_lamp):
    first = await add_bulb("light.first")
    second = await add_bulb("light.second")
    entry_id = await add_lamp(first, second)
    entry = hass.config_entries.async_get_entry(entry_id)
    hass.config_entries.async_update_entry(
        entry,
        version=1,
        data={
            **entry.data,
            "weights": {first.entity_id: 200, second.entity_id: 600},
            "overlap": 50,
        },
    )
    await hass.config_entries.async_reload(entry_id)
    await hass.async_block_till_done()
    assert entry.version == 2
    assert "weights" not in entry.data and "overlap" not in entry.data

    # V1 targets below, within and above the overlapping part of the two ramps.
    for level, expected in [
        (8, (32, 0)),
        (64, (116, 47)),
        (128, (198, 105)),
        (230, (255, 222)),
    ]:
        await hass.services.async_call(
            "light",
            "turn_on",
            {"brightness": level},
            target={"entity_id": "light.study"},
            blocking=True,
        )
        await hass.async_block_till_done()
        assert (
            tuple(b.brightness if b.is_on else 0 for b in (first, second)) == expected
        )


async def test_edit_lamp_with_offline_member(hass, add_bulb):
    first = await add_bulb("light.first")
    second = await add_bulb("light.second")
    flow = hass.config_entries.flow
    form = await flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    data = {
        "name": "Reading lamp",
        "members": [second.entity_id, first.entity_id],
        "join_time": 0,
        "fade_limit": 10,
        "circadian": False,
    }
    created = await flow.async_configure(
        form["flow_id"], {**data, "hide_members": False}
    )
    entry = created["result"]
    expected = {**data, "dim_to_warm": True, "hide_members": False}
    assert entry.data == expected
    registry = er.async_get(hass)
    assert not registry.async_get(first.entity_id).hidden

    # Older lamps had a combined adjustment and no visibility setting.
    mappings = {
        first.entity_id: {"start": 10, "end": 100, "maximum": 80},
        second.entity_id: {"start": 0, "end": 60, "maximum": 100},
    }
    hass.config_entries.async_update_entry(entry, data={**data, "mappings": mappings})

    second._attr_available = False
    second.async_write_ha_state()
    context = {"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    form = await flow.async_init(DOMAIN, context=context)
    edited = {
        "members": [first.entity_id, second.entity_id],
        "name": "Desk",
        "circadian": True,
    }
    result = await flow.async_configure(form["flow_id"], edited)
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    assert entry.title == "Desk"
    expected = {**expected, **edited, "dim_to_warm": False, "mappings": mappings}
    assert entry.data == expected
    assert not registry.async_get(first.entity_id).hidden
    assert entry.state is ConfigEntryState.LOADED

    # Removing a member drops its settings without changing the others.
    form = await flow.async_init(DOMAIN, context=context)
    await flow.async_configure(form["flow_id"], {"members": [first.entity_id]})
    await hass.async_block_till_done()
    assert entry.data["mappings"] == {first.entity_id: mappings[first.entity_id]}

    # Reset is local to the flow until the user saves.
    form = await flow.async_init(DOMAIN, context=context)
    await flow.async_configure(form["flow_id"], {"customize": True})
    await flow.async_configure(form["flow_id"], {"member": "reset"})
    assert "mappings" in entry.data
    await flow.async_configure(form["flow_id"], {"member": "save"})
    await hass.async_block_till_done()
    assert "mappings" not in entry.data


async def test_hide_only_visible_members_and_restore_on_removal(
    hass, add_bulb, add_lamp
):
    registry = er.async_get(hass)
    desk = await add_bulb("light.desk")
    shelf = await add_bulb("light.shelf")
    other = await add_bulb("light.other")
    private = await add_bulb("light.private")
    integration = er.RegistryEntryHider.INTEGRATION
    registry.async_update_entity(other.entity_id, hidden_by=integration)
    registry.async_update_entity(
        private.entity_id, hidden_by=er.RegistryEntryHider.USER
    )

    entry_id = await add_lamp(desk, shelf, other, private)
    assert registry.async_get(desk.entity_id).hidden_by == integration
    assert registry.async_get(shelf.entity_id).hidden_by == integration
    assert registry.async_get(private.entity_id).hidden_by == er.RegistryEntryHider.USER

    # A user made the shelf visible. Editing the lamp should respect that.
    registry.async_update_entity(shelf.entity_id, hidden_by=None)
    plug = registry.async_get_or_create(
        "switch", "demo", "plug", suggested_object_id="plug"
    )
    hass.states.async_set(plug.entity_id, STATE_OFF)
    flow = hass.config_entries.flow
    form = await flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry_id}
    )
    members = [shelf.entity_id, other.entity_id, private.entity_id, plug.entity_id]
    await flow.async_configure(form["flow_id"], {"members": members})
    await hass.async_block_till_done()
    assert not registry.async_get(desk.entity_id).hidden
    assert not registry.async_get(shelf.entity_id).hidden
    assert registry.async_get(plug.entity_id).hidden_by == integration

    # Registry identity survives an entity rename before the lamp is deleted.
    registry.async_update_entity(plug.entity_id, new_entity_id="switch.renamed")
    await hass.config_entries.async_remove(entry_id)
    assert not registry.async_get("switch.renamed").hidden
    assert registry.async_get(other.entity_id).hidden_by == integration
    assert registry.async_get(private.entity_id).hidden_by == er.RegistryEntryHider.USER


async def test_customize_mixed_lamp(hass):
    registry = er.async_get(hass)
    registry.async_get_or_create("switch", "demo", "plug", suggested_object_id="plug")
    hass.states.async_set(
        "light.instant", STATE_OFF, {"supported_color_modes": ["brightness"]}
    )
    hass.states.async_set(
        "light.relay", STATE_OFF, {"supported_color_modes": ["onoff"]}
    )
    hass.states.async_set("switch.plug", STATE_OFF)
    flow = hass.config_entries.flow
    form = await flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    fid = form["flow_id"]
    lamp = {
        "name": "Room",
        "members": ["light.instant", "light.relay", "switch.plug"],
    }
    await flow.async_configure(fid, {**lamp, "customize": True})
    await flow.async_configure(fid, {"member": "light.instant"})
    invalid = await flow.async_configure(fid, {"start": 50, "end": 25})
    assert invalid["errors"] == {"end": "invalid_range"}
    dimmer = {"start": 12.5, "end": 80, "maximum": 60}
    await flow.async_configure(fid, dimmer)
    await flow.async_configure(fid, {"member": "switch.plug"})
    await flow.async_configure(fid, {"threshold": 70})
    await flow.async_configure(fid, {"member": "light.relay"})
    await flow.async_configure(fid, {"threshold": 0})
    assert not registry.async_get("switch.plug").hidden
    result = await flow.async_configure(fid, {"member": "save"})
    entry = result["result"]
    await hass.async_block_till_done()
    assert registry.async_get("switch.plug").hidden
    assert entry.data["mappings"] == {
        "light.instant": dimmer,
        "switch.plug": {"threshold": 70},
    }

    # Restoring a default removes only that override.
    context = {"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    form = await flow.async_init(DOMAIN, context=context)
    fid = form["flow_id"]
    await flow.async_configure(fid, {"customize": True, "hide_members": False})
    await flow.async_configure(fid, {"member": "switch.plug"})
    await flow.async_configure(fid, {"threshold": 0})
    await flow.async_configure(fid, {"member": "save"})
    await hass.async_block_till_done()
    assert entry.data["mappings"] == {"light.instant": dimmer}
    assert not registry.async_get("switch.plug").hidden


async def test_reject_unsafe_members(hass, add_bulb):
    bulb = await add_bulb("light.bulb")
    flow = hass.config_entries.flow
    form = await flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    created = await flow.async_configure(
        form["flow_id"], {"name": "Desk", "members": [bulb.entity_id]}
    )
    await hass.config_entries.async_unload(created["result"].entry_id)

    hass.states.async_set(
        "light.group", STATE_OFF, {"entity_id": ["light.bulb", "light.lamp"]}
    )
    hass.states.async_set("sensor.lux", "100")
    form = await flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    for members, reason in [
        (["light.bulb"], "member_in_use"),
        (["light.desk"], "group_member"),
        (["light.group"], "group_member"),
        (["sensor.lux"], "unsupported_member"),
        (["light.instant", "light.instant"], "duplicate_member"),
    ]:
        result = await flow.async_configure(
            form["flow_id"], {"name": "Room", "members": members}
        )
        assert result["type"] is FlowResultType.FORM
        assert result["errors"] == {"members": reason}

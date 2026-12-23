"""Configure and edit virtual lamps through Home Assistant."""

import asyncio

from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntryState,
)
from homeassistant.const import STATE_OFF
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.translation import async_get_translations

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
            {"brightness": level, "transition": 0},
            target={"entity_id": "light.study"},
            blocking=True,
        )
        await hass.async_block_till_done()
        assert (
            tuple(b.brightness if b.is_on else 0 for b in (first, second)) == expected
        )


async def test_edit_lamp_with_offline_member(hass, add_bulb, add_lamp):
    first = await add_bulb("light.first")
    second = await add_bulb("light.second")
    flow = hass.config_entries.flow
    data = {
        "name": "Reading lamp",
        "members": [second.entity_id, first.entity_id],
        "join_time": 0,
        "fade_limit": 10,
        "circadian": False,
    }
    entry = hass.config_entries.async_get_entry(
        await add_lamp(
            second,
            first,
            name="Reading lamp",
            hide_members=False,
            join_time=0,
            fade_limit=10,
            circadian=False,
        )
    )
    registry = er.async_get(hass)
    hidden = [registry.async_get(m).id for m in data["members"]]
    expected = {**data, "dim_to_warm": True, "hidden_member_ids": hidden}
    assert entry.data == expected
    assert registry.async_get(first.entity_id).hidden

    # Older lamps had a combined adjustment.
    mappings = {
        first.entity_id: {"start": 10, "end": 100, "maximum": 80},
        second.entity_id: {"start": 0, "end": 60, "maximum": 100},
    }
    hass.config_entries.async_update_entry(
        entry, data={**data, "mappings": mappings, "hidden_member_ids": hidden}
    )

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
    expected = {
        **expected,
        **edited,
        "default_transition": 1,
        "dim_to_warm": False,
        "mappings": mappings,
    }
    assert entry.data == expected
    assert registry.async_get(first.entity_id).hidden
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

    entry_id = await add_lamp(desk, shelf, other, private, hide_members=False)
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


async def test_customize_mixed_lamp(hass, add_lamp):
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
    entry_id = await add_lamp(name="Room")
    form = await flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry_id}
    )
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
    await flow.async_configure(fid, {"member": "save"})
    entry = hass.config_entries.async_get_entry(entry_id)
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
    await flow.async_configure(fid, {"customize": True})
    await flow.async_configure(fid, {"member": "switch.plug"})
    await flow.async_configure(fid, {"threshold": 0})
    await flow.async_configure(fid, {"member": "save"})
    await hass.async_block_till_done()
    assert entry.data["mappings"] == {"light.instant": dimmer}
    assert registry.async_get("switch.plug").hidden


async def test_reject_unsafe_members(hass, add_bulb, add_lamp):
    bulb = await add_bulb("light.bulb")
    flow = hass.config_entries.flow
    await hass.config_entries.async_unload(await add_lamp(bulb, name="Desk"))

    hass.states.async_set(
        "light.group", STATE_OFF, {"entity_id": ["light.bulb", "light.lamp"]}
    )
    hass.states.async_set("sensor.lux", "100")
    hub = hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, "hub")
    form = await flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": hub.entry_id}
    )
    for members, reason in [
        (["light.bulb"], "member_in_use"),
        (["light.desk"], "group_member"),
        (["light.group"], "group_member"),
        (["sensor.lux"], "unsupported_member"),
        (["light.instant", "light.instant"], "duplicate_member"),
    ]:
        result = await flow.async_configure(form["flow_id"], {"members": members})
        assert result["type"] is FlowResultType.FORM
        assert result["errors"] == {"members": reason}


async def test_shared_wrappers(hass, add_bulb):
    first = await add_bulb("light.first")
    second = await add_bulb("light.second")
    members = [first.entity_id, second.entity_id]
    flow = hass.config_entries.flow
    form = await flow.async_init(DOMAIN, context={"source": "user"})
    result = await flow.async_configure(form["flow_id"], {"members": members})
    entry = result["result"]
    await hass.async_block_till_done()
    sub = hass.config_entries.subentries
    handler = (entry.entry_id, "composite")
    for title, selection in [("Room", members), ("Desk", members[:1])]:
        form = await sub.async_init(handler, context={"source": "user"})
        fid = form["flow_id"]
        result = await sub.async_configure(
            fid, {"name": title, "members": selection, "customize": title == "Room"}
        )
        if title == "Room":
            await sub.async_configure(fid, {"member": members[0]})
            await sub.async_configure(fid, {"maximum": 50})
            result = await sub.async_configure(fid, {"member": "save"})
        assert result["type"] == FlowResultType.CREATE_ENTRY
        await hass.async_block_till_done()
    assert len(entry.subentries) == 2

    async def command(entity, service, **data):
        await hass.services.async_call(
            "light", service, data, target={"entity_id": entity}, blocking=True
        )
        await hass.async_block_till_done()

    await command("light.room", "turn_on", brightness=200)
    assert (first.brightness, second.brightness) == (100, 200)
    assert hass.states.is_state("light.desk", "on")
    wrapper = hass.states.get("light.desk").attributes["entity_id"][0]
    er.async_get(hass).async_update_entity(wrapper, new_entity_id="light.renamed")
    await hass.async_block_till_done()
    wrapper = "light.renamed"
    assert hass.states.get("light.desk").attributes["entity_id"] == [wrapper]
    await command(wrapper, "turn_off")
    assert hass.states.is_state("light.desk", "off")
    assert hass.states.is_state("light.room", "on")
    await command("light.desk", "turn_on", brightness=200)
    assert first.brightness == 200
    await hass.services.async_call(
        DOMAIN,
        "request",
        {"key": "door", "source": "blackout"},
        target={"entity_id": ["light.desk", "light.room"]},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert not first.is_on and not second.is_on
    await hass.services.async_call(
        DOMAIN,
        "release",
        {"key": "door"},
        target={"entity_id": "light.room"},
        blocking=True,
    )
    await command("light.room", "turn_off")
    assert not first.is_on and not second.is_on
    form = await flow.async_init(
        DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
    )
    result = await flow.async_configure(
        form["flow_id"], {"members": [second.entity_id]}
    )
    assert result["reason"] == "still_used"
    room, desk = entry.subentries
    form = await sub.async_init(
        handler, context={"source": "reconfigure", "subentry_id": room}
    )
    await sub.async_configure(form["flow_id"], {"members": members[1:]})
    await hass.async_block_till_done()
    assert "mappings" not in entry.subentries[room].data
    hass.config_entries.async_remove_subentry(entry, desk)
    await hass.async_block_till_done()
    assert hass.states.get("light.desk") is None
    assert hass.states.get(wrapper)
    form = await flow.async_init(
        DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
    )
    await flow.async_configure(form["flow_id"], {"members": [second.entity_id]})
    await hass.async_block_till_done()
    assert not er.async_get(hass).async_get(first.entity_id).hidden
    assert er.async_get(hass).async_get(wrapper) is None


async def test_empty_hub(hass):
    flow = hass.config_entries.flow
    form = await flow.async_init(DOMAIN, context={"source": "user"})
    result = await flow.async_configure(form["flow_id"], {})
    entry = result["result"]
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert "composite" in entry.supported_subentry_types
    duplicate = await flow.async_init(DOMAIN, context={"source": "user"})
    assert duplicate["reason"] == "already_configured"
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "composite"), context={"source": "user"}
    )
    assert result["reason"] == "no_wrappers"


async def test_upgrade_adds_one_empty_hub(hass, add_lamp):
    entries = hass.config_entries
    form = await entries.flow.async_init(DOMAIN, context={"source": "user"})
    first, _ = await asyncio.gather(add_lamp(name="First"), add_lamp(name="Second"))
    if entries.flow.async_progress_by_handler(DOMAIN):
        entries.flow.async_abort(form["flow_id"])
    hub = entries.async_entry_for_domain_unique_id(DOMAIN, "hub")
    assert hub.state is ConfigEntryState.LOADED
    assert hub.data["members"] == []
    assert len(entries.async_entries(DOMAIN)) == 3

    await entries.async_remove(hub.entry_id)
    await entries.async_reload(first)
    await hass.async_block_till_done()
    assert entries.async_entry_for_domain_unique_id(DOMAIN, "hub") is None


async def test_upgrade_keeps_manual_hub(hass, add_lamp):
    entries = hass.config_entries
    form = await entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await entries.flow.async_configure(form["flow_id"], {"fade_limit": 15})
    await add_lamp()
    hub = entries.async_entry_for_domain_unique_id(DOMAIN, "hub")
    assert hub is result["result"]
    assert hub.data["fade_limit"] == 15
    assert hub.data["default_transition"] == 1
    assert len(entries.async_entries(DOMAIN)) == 2


async def test_add_composite_label(hass):
    labels = await async_get_translations(hass, "en", "config_subentries", [DOMAIN])
    assert (
        labels["component.lightflow.config_subentries.composite.initiate_flow.user"]
        == "Add composite lamp"
    )


async def test_device_color_reaches_only_wrapper(hass, add_bulb, add_lamp):
    from homeassistant.components.light import ColorMode
    from homeassistant.helpers import device_registry as dr

    bulb = await add_bulb("light.spot", modes={ColorMode.HS})
    owner = await add_lamp(name="Other")
    devices = dr.async_get(hass)
    device = devices.async_get_or_create(
        config_entry_id=owner, identifiers={("test", "spot")}, name="Büro Accent 1"
    )
    registry = er.async_get(hass)
    registry.async_update_entity(bulb.entity_id, device_id=device.id)
    flow = hass.config_entries.flow
    hub = hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, "hub")
    form = await flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": hub.entry_id}
    )
    await flow.async_configure(form["flow_id"], {"members": [bulb.entity_id]})
    await hass.async_block_till_done()
    (wrapper,) = er.async_entries_for_config_entry(registry, hub.entry_id)
    assert wrapper.device_id == device.id
    assert er.async_get_full_entity_name(hass, wrapper) == "Büro Accent 1"
    assert hass.states.get(wrapper.entity_id).name == "Büro Accent 1"
    assert (
        er.async_get_full_entity_name(hass, registry.async_get(bulb.entity_id))
        == "Büro Accent 1 Raw"
    )
    devices.async_update_device(device.id, name_by_user="Büro Neu")
    await hass.async_block_till_done()
    assert hass.states.get(wrapper.entity_id).name == "Büro Neu"
    assert hass.states.get(bulb.entity_id).name == "Büro Neu Raw"
    assert registry.async_get(bulb.entity_id).hidden
    await hass.services.async_call(
        "light",
        "turn_on",
        {"hs_color": [120, 100]},
        target={"device_id": device.id},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert len(bulb.calls) == 1
    assert bulb.hs_color == (120, 100)
    assert hass.states.is_state(wrapper.entity_id, "on")
    registry.async_update_entity(bulb.entity_id, device_id=None)
    await hass.async_block_till_done()
    assert registry.async_get(wrapper.entity_id).device_id is None
    await hass.config_entries.async_remove(hub.entry_id)
    assert registry.async_get(bulb.entity_id).name is None


async def test_hub_restores_only_its_own_raw_names(hass, add_bulb):
    registry = er.async_get(hass)
    for member in ("light.desk", "light.shelf", "light.bed"):
        await add_bulb(member)
    registry.async_update_entity("light.bed", name="Reading light")
    entries = hass.config_entries
    form = await entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await entries.flow.async_configure(
        form["flow_id"],
        {"take_over_ids": False, "members": ["light.desk", "light.shelf", "light.bed"]},
    )
    await hass.async_block_till_done()
    hub = result["result"]
    assert registry.async_get("light.desk").name == "desk Raw"
    assert registry.async_get("light.bed").name == "Reading light"
    registry.async_update_entity("light.shelf", name="My shelf")
    registry.async_update_entity("light.desk_lightflow", name="My desk")
    await entries.async_reload(hub.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get("light.desk").name == "desk Raw"
    assert hass.states.get("light.desk_lightflow").name == "My desk"
    assert registry.async_get("light.shelf").name == "My shelf"

    form = await entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": hub.entry_id}
    )
    await entries.flow.async_configure(
        form["flow_id"], {"members": ["light.shelf", "light.bed"]}
    )
    await hass.async_block_till_done()
    assert registry.async_get("light.desk").name is None
    await entries.async_remove(hub.entry_id)
    assert registry.async_get("light.shelf").name == "My shelf"
    assert registry.async_get("light.bed").name == "Reading light"


async def test_take_over_ids(hass, add_bulb):
    bulb = await add_bulb("light.desk")
    entries = hass.config_entries
    registry = er.async_get(hass)
    source = registry.async_get("light.desk")
    flow = entries.flow
    form = await flow.async_init(DOMAIN, context={"source": "user"})
    result = await flow.async_configure(form["flow_id"], {"members": ["light.desk"]})
    hub = result["result"]
    await hass.async_block_till_done()
    wrapper = registry.async_get("light.desk")
    assert wrapper.platform == DOMAIN
    assert bulb.entity_id == "light.desk_raw"
    assert hass.states.get("light.desk").name == "desk"
    assert hass.states.get("light.desk_raw").name == "desk Raw"
    assert registry.async_get(bulb.entity_id).id == source.id
    assert registry.async_get(bulb.entity_id).hidden
    await entries.async_reload(hub.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get("light.desk").id == wrapper.id
    for enabled in (False, True):
        form = await flow.async_init(
            DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": hub.entry_id}
        )
        result = await flow.async_configure(
            form["flow_id"], {"members": [bulb.entity_id], "take_over_ids": enabled}
        )
        assert result["reason"] == "reconfigure_successful"
        await hass.async_block_till_done()
        assert hub.state == ConfigEntryState.LOADED
        assert bulb.entity_id == ("light.desk_raw" if enabled else "light.desk")
        assert registry.async_get(wrapper.id).entity_id == (
            "light.desk" if enabled else "light.desk_lightflow"
        )
    await entries.async_remove(hub.entry_id)
    await hass.async_block_till_done()
    assert bulb.entity_id == "light.desk"
    assert registry.async_get("light.desk").id == source.id
    assert not registry.async_get("light.desk").hidden
    assert not registry.async_get("light.desk").name


async def test_existing_hub_opts_in_and_restores_custom_wrapper_id(hass, add_bulb):
    bulb = await add_bulb("light.lamp")
    entries = hass.config_entries
    registry = er.async_get(hass)
    flow = entries.flow
    form = await flow.async_init(DOMAIN, context={"source": "user"})
    result = await flow.async_configure(
        form["flow_id"], {"members": ["light.lamp"], "take_over_ids": False}
    )
    hub = result["result"]
    await hass.async_block_till_done()
    wrapper = registry.async_update_entity(
        "light.lamp_lightflow", new_entity_id="light.custom"
    )
    await hass.async_block_till_done()
    # Simulate the data of a hub saved before this option existed.
    entries.async_update_entry(
        hub,
        data={
            k: v
            for k, v in hub.data.items()
            if k not in ("take_over_ids", "id_transfers")
        },
    )
    await hass.async_block_till_done()
    for options, expected in [
        ({}, "light.custom"),
        ({"take_over_ids": True}, "light.lamp"),
        ({"take_over_ids": False}, "light.custom"),
    ]:
        form = await flow.async_init(
            DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": hub.entry_id}
        )
        await flow.async_configure(
            form["flow_id"], {"members": [bulb.entity_id], **options}
        )
        await hass.async_block_till_done()
        assert registry.async_get(wrapper.id).entity_id == expected
        assert hass.states.get(expected)
        assert bulb.entity_id == (
            "light.lamp_raw" if expected == "light.lamp" else "light.lamp"
        )


async def test_taken_raw_id_prevents_partial_changes(hass, add_bulb):
    for member in ("light.first", "light.second", "light.second_raw"):
        await add_bulb(member)
    flow = hass.config_entries.flow
    form = await flow.async_init(DOMAIN, context={"source": "user"})
    result = await flow.async_configure(
        form["flow_id"], {"members": ["light.first", "light.second"]}
    )
    assert result["errors"] == {"take_over_ids": "id_conflict"}
    registry = er.async_get(hass)
    assert not registry.async_get("light.first").hidden
    assert registry.async_get("light.first_raw") is None


async def test_unwrap_and_rewrap_light(hass, add_bulb):
    bulb = await add_bulb("light.lamp")
    entries = hass.config_entries
    flow = entries.flow
    form = await flow.async_init(DOMAIN, context={"source": "user"})
    result = await flow.async_configure(form["flow_id"], {"members": [bulb.entity_id]})
    hub = result["result"]
    await hass.async_block_till_done()
    for selected in (False, True):
        form = await flow.async_init(
            DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": hub.entry_id}
        )
        await flow.async_configure(
            form["flow_id"], {"members": [bulb.entity_id] if selected else []}
        )
        await hass.async_block_till_done()
        assert bulb.entity_id == ("light.lamp_raw" if selected else "light.lamp")
        assert er.async_get(hass).async_get(bulb.entity_id).hidden == selected
        assert (
            er.async_get(hass).async_get("light.lamp").platform == DOMAIN
        ) == selected


async def test_takeover_skips_switches_and_unregistered_lights(hass):
    registry = er.async_get(hass)
    plug = registry.async_get_or_create(
        "switch", "demo", "plug", suggested_object_id="plug"
    )
    hass.states.async_set(plug.entity_id, STATE_OFF)
    hass.states.async_set(
        "light.relay", STATE_OFF, {"supported_color_modes": ["onoff"]}
    )
    flow = hass.config_entries.flow
    form = await flow.async_init(DOMAIN, context={"source": "user"})
    await flow.async_configure(
        form["flow_id"], {"members": ["switch.plug", "light.relay"]}
    )
    await hass.async_block_till_done()
    assert registry.async_get("switch.plug").id == plug.id
    assert registry.async_get("light.relay") is None
    assert registry.async_get("light.plug_lightflow").platform == DOMAIN
    assert registry.async_get("light.relay_lightflow").platform == DOMAIN


async def test_hub_curves_adjust_color_only(hass, add_bulb):
    from homeassistant.components.light import ColorMode

    bulb = await add_bulb("light.desk", modes={ColorMode.COLOR_TEMP})
    flow = hass.config_entries.flow
    form = await flow.async_init(DOMAIN, context={"source": "user"})
    # x=t, y=t³. Missing sun yields 0.5 before applying the daylight curve.
    curve = {"name": "Evening", "segments": [[1 / 3, 0, 2 / 3, 0, 1, 1]]}
    result = await flow.async_configure(
        form["flow_id"], {"advanced": {"yaml": {"curves": {"evening": curve}}}}
    )
    hub = result["result"]
    await hass.async_block_till_done()
    form = await flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": hub.entry_id}
    )
    await flow.async_configure(
        form["flow_id"],
        {
            "members": [bulb.entity_id],
            "take_over_ids": False,
            "daylight_curve": "evening",
            "dimming_curve": "evening",
        },
    )
    await hass.async_block_till_done()
    await hass.services.async_call(
        "light",
        "turn_on",
        {"brightness": 204, "color_temp_kelvin": 5000, "transition": 0},
        target={"entity_id": "light.desk_lightflow"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert bulb.brightness == 204
    assert bulb.color_temp_kelvin == round(2000 + (700 + 2300 * 0.5**3) * 0.8**3)
    form = await flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": hub.entry_id}
    )
    fid = form["flow_id"]
    invalid = await flow.async_configure(fid, {"advanced": {"yaml": {"curves": {}}}})
    assert invalid["errors"] == {"base": "curve_in_use"}
    edited = {"name": "Evening", "segments": [[0, 0, 1, 1, 1, 1]]}
    await flow.async_configure(
        fid, {"advanced": {"yaml": {"curves": {"evening": edited}}}}
    )
    await hass.async_block_till_done()
    assert bulb.color_temp_kelvin == 3480


async def test_import_curves_once(hass):
    from homeassistant.helpers.storage import Store

    from custom_components.lightflow.curves import CURVES

    entries = hass.config_entries
    form = await entries.flow.async_init(DOMAIN, context={"source": "user"})
    hub = (await entries.flow.async_configure(form["flow_id"], {}))["result"]
    await hass.async_block_till_done()
    await entries.async_unload(hub.entry_id)
    curve = {"name": "Evening", "segments": [[0, 0, 1, 1, 1, 1]]}
    await Store(hass, 1, CURVES).async_save({"old": {**curve, "revision": "v1"}})
    data = dict(hub.data)
    del data["advanced"]
    entries.async_update_entry(hub, data={**data, "daylight_curve": "old"})
    await entries.async_setup(hub.entry_id)
    assert hub.data["advanced"]["yaml"]["curves"] == {"old": curve}
    assert hub.data["daylight_curve"] == "old"
    form = await entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": hub.entry_id}
    )
    entries.async_update_entry(hub, data={**data, "advanced": {"yaml": {"curves": {}}}})
    result = await entries.flow.async_configure(form["flow_id"], {})
    assert result["reason"] == "curves_changed"
    await hass.async_block_till_done()
    await entries.async_reload(hub.entry_id)
    assert hass.data[CURVES] == {}

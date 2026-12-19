"""Configure and edit virtual lamps through Home Assistant."""

from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    SOURCE_USER,
    ConfigEntryState,
)
from homeassistant.const import STATE_OFF
from homeassistant.data_entry_flow import FlowResultType

from custom_components.lightflow.const import DOMAIN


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
    created = await flow.async_configure(form["flow_id"], data)
    entry = created["result"]
    assert entry.data == {**data, "dim_to_warm": True}

    # Simulate an older lamp with the combined adjustment disabled.
    hass.config_entries.async_update_entry(entry, data=data)

    second._attr_available = False
    second.async_write_ha_state()
    context = {"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    form = await flow.async_init(DOMAIN, context=context)
    edited = {
        "members": [first.entity_id, second.entity_id],
        "name": "Desk",
        "circadian": True,
        "weights": {first.entity_id: 800, second.entity_id: 400},
        "overlap": 25,
    }
    result = await flow.async_configure(form["flow_id"], edited)
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    assert entry.title == "Desk"
    assert entry.data == {**data, **edited, "dim_to_warm": False}
    assert entry.state is ConfigEntryState.LOADED

    # Calibration is hidden while only one bulb remains. Retain its rating.
    form = await flow.async_init(DOMAIN, context=context)
    await flow.async_configure(form["flow_id"], {"members": [first.entity_id]})
    await hass.async_block_till_done()
    assert entry.data["weights"] == {first.entity_id: 800}

    third = await add_bulb("light.third")
    form = await flow.async_init(DOMAIN, context=context)
    await flow.async_configure(
        form["flow_id"], {"members": [third.entity_id, first.entity_id]}
    )
    await hass.async_block_till_done()
    assert entry.data["weights"] == {third.entity_id: 1, first.entity_id: 800}
    assert entry.data["overlap"] == 25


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
    hass.states.async_set(
        "light.instant", STATE_OFF, {"supported_color_modes": ["brightness"]}
    )
    form = await flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    for members, reason in [
        (["light.bulb"], "member_in_use"),
        (["light.desk"], "group_member"),
        (["light.group"], "group_member"),
        (["light.instant"], "unsupported_member"),
        (["light.instant", "light.instant"], "duplicate_member"),
    ]:
        result = await flow.async_configure(
            form["flow_id"], {"name": "Room", "members": members}
        )
        assert result["type"] is FlowResultType.FORM
        assert result["errors"] == {"members": reason}

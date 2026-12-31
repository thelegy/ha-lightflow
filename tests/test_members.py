"""Verify physical outputs when only some members can fade."""

import asyncio

import pytest
from homeassistant.components import switch
from homeassistant.components.light import ColorMode, LightEntityFeature
from homeassistant.setup import async_setup_component

from custom_components.lightflow.runtime import ENGINE


class Relay(switch.SwitchEntity):
    _attr_should_poll = False
    _attr_is_on = False
    entity_id = "switch.relay"

    def __init__(self):
        self.calls = []

    async def async_turn_on(self, **kwargs):
        self.calls.append("on")
        self._attr_is_on = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs):
        self.calls.append("off")
        self._attr_is_on = False
        self.async_write_ha_state()


@pytest.fixture
async def mixed_lamp(hass, add_bulb, add_lamp):
    assert await async_setup_component(hass, "switch", {})
    relay = Relay()
    await hass.data[switch.DATA_COMPONENT].async_add_entities([relay])
    fader = await add_bulb("light.fader")
    dimmer = await add_bulb("light.dimmer", modes={ColorMode.COLOR_TEMP})
    dimmer._attr_supported_features = LightEntityFeature(0)
    dimmer.async_write_ha_state()
    await add_lamp(
        fader,
        dimmer,
        relay,
        mappings={
            "switch.relay": {"threshold": 60},
            "light.dimmer": {"end": 80, "maximum": 80},
        },
    )
    return fader, dimmer, relay


@pytest.fixture
def advance_to(hass, monkeypatch):
    start = round(hass.loop.time())
    elapsed = 0
    monkeypatch.setattr(hass.loop, "time", lambda: start + elapsed)

    async def advance(seconds):
        nonlocal elapsed
        elapsed = seconds
        await asyncio.sleep(0)
        await hass.async_block_till_done()

    return advance


async def command(hass, action, **data):
    await hass.services.async_call(
        *action.split("."), data, target={"entity_id": "light.study"}, blocking=True
    )
    await hass.async_block_till_done()


async def test_manual_fade_switches_at_threshold_in_both_directions(
    hass, mixed_lamp, advance_to
):
    fader, dimmer, relay = mixed_lamp
    await command(hass, "light.turn_on", brightness=255, transition=10)
    assert dimmer.brightness == 204 and "transition" not in dimmer.calls[-1][1]
    await advance_to(5.9)
    assert not relay.is_on
    await advance_to(6.1)
    assert relay.is_on
    assert fader.calls == [("turn_on", {"brightness": 255, "transition": 10})]

    await advance_to(10)
    await command(hass, "light.turn_off", transition=10)
    assert not dimmer.is_on
    await advance_to(13.9)
    assert relay.is_on
    await advance_to(14.1)
    assert not relay.is_on
    assert relay.calls == ["on", "off"]


async def test_only_fader_wakes_for_pulse_or_follows_scene(
    hass, mixed_lamp, advance_to
):
    fader, dimmer, relay = mixed_lamp
    await command(
        hass, "lightflow.play", key="bell", preset="warm_double_pulse", wake=True
    )
    assert fader.is_on and not dimmer.is_on and not relay.is_on
    await advance_to(2)
    await command(hass, "light.turn_on", brightness=180, transition=0)
    assert dimmer.brightness == 180 and relay.is_on
    dimmer.calls.clear()
    # Neither a daylight update nor an effect should step the dimmer's white.
    hass.states.async_set("sun.sun", "above_horizon", {"elevation": 40})
    await hass.async_block_till_done()
    await command(hass, "lightflow.play", key="evening", preset="breathe")
    # The manual command at t=2 leaves a 50 ms gap before the join.
    await advance_to(2.05)
    assert 54 < fader.brightness < 180
    assert 0 < fader.calls[-1][1]["transition"] <= 0.95
    await advance_to(3)
    # The renderer splits the rising Oklab fade into native transitions.
    assert 36 < fader.brightness < 144 and relay.is_on
    for t in (7, 12, 17, 22):
        await advance_to(t)
    assert fader.brightness == 144 and relay.is_on
    await advance_to(27)
    await advance_to(32)
    assert 36 < fader.brightness < 144 and relay.is_on
    await command(hass, "lightflow.play", key="bell", preset="warm_double_pulse")
    await advance_to(32.5)
    # The second leg of the pulse blends back into the moving scene.
    assert 153 < fader.brightness < 255 and relay.is_on
    await advance_to(34)
    assert not dimmer.calls and relay.is_on

    # Stopping mid-fade must reveal the slider destination immediately.
    # The relay still follows the original threshold crossing.
    await command(hass, "light.turn_on", brightness=51, transition=1)
    await advance_to(34.1)
    await command(hass, "light.turn_on", effect="off")
    assert fader.brightness == dimmer.brightness == 51 and relay.is_on
    await advance_to(34.3)
    assert not relay.is_on


async def test_binary_light_follows_motion_expiry_and_blackout(
    hass, add_bulb, add_lamp, advance_to
):
    bulb = await add_bulb("light.binary", modes={ColorMode.ONOFF})
    entry_id = await add_lamp(bulb)
    await command(
        hass, "lightflow.play", key="bell", preset="warm_double_pulse", wake=True
    )
    assert not bulb.calls and hass.states.is_state("light.study", "off")
    await command(hass, "lightflow.request", key="pir", brightness_pct=20, ttl=5)
    assert bulb.calls[-1] == ("turn_on", {})
    assert hass.states.get("light.study").attributes["brightness"] == 51
    await advance_to(5)
    assert not bulb.is_on
    await command(hass, "lightflow.request", key="pir", brightness_pct=80)
    assert bulb.is_on
    # Reload drops the motion lease and must also switch the hardware off.
    await hass.config_entries.async_reload(entry_id)
    await hass.async_block_till_done()
    assert not bulb.is_on
    await command(hass, "light.turn_on")
    assert bulb.is_on
    await command(hass, "lightflow.request", key="movie", source="blackout")
    assert bulb.calls[-1] == ("turn_off", {})


async def test_color_edit_preserves_capped_output_at_adoption(hass, add_bulb, add_lamp):
    bulb = await add_bulb("light.bright", modes={ColorMode.COLOR_TEMP}, brightness=128)
    await add_lamp(
        bulb,
        circadian=False,
        dim_to_warm=False,
        mappings={"light.bright": {"maximum": 50}},
    )
    await command(hass, "light.turn_on", color_temp_kelvin=4000)
    assert (bulb.brightness, bulb.color_temp_kelvin) == (128, 4000)


async def test_composite_switch_crossing(hass, add_bulb, advance_to, monkeypatch):
    assert await async_setup_component(hass, "switch", {})
    relay = Relay()
    await hass.data[switch.DATA_COMPONENT].async_add_entities([relay])
    dimmer = await add_bulb("light.dimmer")
    flow = hass.config_entries.flow
    members = [dimmer.entity_id, relay.entity_id]
    form = await flow.async_init("lightflow", context={"source": "user"})
    entry = (
        await flow.async_configure(
            form["flow_id"], {"members": members, "default_transition": 10}
        )
    )["result"]
    await hass.async_block_till_done()
    sub = hass.config_entries.subentries
    form = await sub.async_init(
        (entry.entry_id, "composite"), context={"source": "user"}
    )
    fid = form["flow_id"]
    await sub.async_configure(
        fid, {"name": "Study", "members": members, "customize": True}
    )
    await sub.async_configure(fid, {"member": relay.entity_id})
    await sub.async_configure(fid, {"threshold": 60})
    await sub.async_configure(fid, {"member": "save"})
    await hass.async_block_till_done()
    form = await sub.async_init(
        (entry.entry_id, "composite"), context={"source": "user"}
    )
    await sub.async_configure(form["flow_id"], {"name": "Other", "members": members})
    await hass.async_block_till_done()
    engine = hass.data[ENGINE]
    request = engine.request

    async def delayed(job, forecast=None):
        result = await request(job, forecast)
        if job["type"] == "map":
            await advance_to(1)
        return result

    # A slow group plan must leave the dimmer and relay on the same timeline.
    with monkeypatch.context() as patch:
        patch.setattr(engine, "request", delayed)
        await command(hass, "light.turn_on", brightness=255)
    assert dimmer.calls[-1][1]["transition"] == 9
    await advance_to(5.9)
    assert not relay.is_on
    await advance_to(6.1)
    assert relay.is_on
    await advance_to(10)
    await command(hass, "light.turn_off")
    await advance_to(13.9)
    assert relay.is_on
    await advance_to(14.1)
    assert not relay.is_on
    await advance_to(20)
    await command(hass, "light.turn_on", brightness=255, transition=10)
    wrapper = hass.states.get("light.study").attributes["entity_id"][1]
    await hass.services.async_call(
        "light",
        "turn_off",
        {"transition": 0},
        target={"entity_id": wrapper},
        blocking=True,
    )
    await advance_to(27)
    assert not relay.is_on
    await advance_to(30)
    await command(hass, "light.turn_off", transition=0)
    await command(hass, "light.turn_on", brightness=255, transition=10)
    await advance_to(32)
    # From 20% to ~90% in seven seconds, crossing 60% four seconds later.
    await command(hass, "light.turn_on", brightness=230, transition=7)
    await advance_to(35.9)
    assert not relay.is_on
    await advance_to(36.1)
    assert relay.is_on
    # Another group replaces the fade while its original ramp is still active.
    await hass.services.async_call(
        "light",
        "turn_off",
        {"transition": 0},
        target={"entity_id": "light.other"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert not relay.is_on
    await command(hass, "light.turn_on", brightness=255, transition=10)
    await advance_to(42)
    assert not relay.is_on
    await advance_to(42.2)
    assert relay.is_on


async def test_notification_lands_on_edited_dashboard_target(
    hass, add_bulb, add_lamp, advance_to
):
    bulb = await add_bulb("light.desk", modes={ColorMode.COLOR_TEMP, ColorMode.HS})
    entry = await add_lamp(bulb, circadian=False, dim_to_warm=False)
    lamp = hass.config_entries.async_get_entry(entry).runtime_data
    start = hass.loop.time()

    async def play_until(seconds):
        # A rounded tick can freeze the loop just before a due timer.
        while (timer := lamp._timer) and timer.when() < start + seconds:
            await advance_to(timer.when() - start)

    await command(
        hass, "light.turn_on", brightness=76, color_temp_kelvin=2700, transition=0
    )
    await advance_to(1)
    await command(hass, "lightflow.play", key="bell", preset="warm_double_pulse")
    await play_until(2)
    await advance_to(2)
    await command(
        hass, "light.turn_on", brightness=153, hs_color=(240, 100), transition=1
    )
    controls = hass.states.get("light.study").attributes
    assert (controls["brightness"], controls["hs_color"]) == (153, (240, 100))
    assert bulb.hs_color != (240, 100)
    await play_until(3)
    assert (bulb.brightness, bulb.hs_color) == (153, (240, 100))
    assert bulb.calls[-1][1]["transition"] == pytest.approx(0.2)
    bulb.calls.clear()
    await advance_to(3)
    await advance_to(3.5)
    assert not bulb.calls

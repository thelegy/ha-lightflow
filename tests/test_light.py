"""Drive the virtual lamp through Home Assistant and inspect the physical lights."""

import asyncio
from datetime import timedelta

from homeassistant.components.light import ColorMode

from custom_components.lightflow import controller


async def command(hass, service, **data):
    await hass.services.async_call(
        "light", service, data, target={"entity_id": "light.study"}, blocking=True
    )
    await hass.async_block_till_done()


async def test_dashboard_edits_during_a_slow_turn_on(
    hass, add_bulb, add_lamp, monkeypatch
):
    hass.states.async_set("sun.sun", "above_horizon", {"elevation": 40})
    bulb = await add_bulb("light.one", modes={ColorMode.COLOR_TEMP})
    await add_lamp(bulb)
    start = round(hass.loop.time())
    monkeypatch.setattr(hass.loop, "time", lambda: start)

    await command(hass, "turn_on", brightness_pct=80, transition=30)
    assert hass.states.get("light.study").attributes["brightness"] == 204
    # A color command can change the duration while keeping the destination.
    await command(hass, "turn_on", color_temp_kelvin=3500, transition=4)
    assert hass.states.get("light.study").attributes["color_temp_kelvin"] == 3500
    assert bulb.calls[-1] == (
        "turn_on",
        {"brightness": 204, "color_temp_kelvin": 3200, "transition": 4},
    )
    await command(hass, "turn_on", brightness_step_pct=-20)
    assert bulb.brightness == 153 and bulb.is_on
    await command(hass, "turn_off", transition=5)
    assert hass.states.is_state("light.study", "off")
    assert bulb.calls[-1] == ("turn_off", {"transition": 5})


async def test_manual_color_tracks_sun_without_drift_after_reload(
    hass, add_bulb, add_lamp
):
    bulb = await add_bulb(
        "light.one", modes={ColorMode.COLOR_TEMP, ColorMode.HS}, brightness=128
    )
    entry_id = await add_lamp(bulb, dim_to_warm=False)
    hass.states.async_set("sun.sun", "above_horizon", {"elevation": 40})
    await command(hass, "turn_on", color_temp_kelvin=4000, transition=8)
    hass.states.async_set("sun.sun", "above_horizon", {"elevation": 41})
    await hass.async_block_till_done()
    assert len(bulb.calls) == 1  # Clamped daylight leaves the 8-second fade alone.
    assert bulb.color_temp_kelvin == 4000

    hass.states.async_set("sun.sun", "below_horizon", {"elevation": -10})
    await hass.async_block_till_done()
    assert bulb.color_temp_kelvin == 2379
    assert hass.states.get("light.study").attributes["color_temp_kelvin"] == 4000

    await command(hass, "turn_on", hs_color=(300, 100))
    night = bulb.hs_color
    assert 300 < night[0] < 360  # Magenta shifts toward red.
    await hass.config_entries.async_reload(entry_id)
    await hass.async_block_till_done()
    assert bulb.hs_color == night
    assert hass.states.get("light.study").attributes["hs_color"] == (300, 100)

    hass.states.async_set("sun.sun", "above_horizon", {"elevation": 40})
    await hass.async_block_till_done()
    assert bulb.hs_color == (300, 100)


async def test_dimming_without_daylight_warms_pastels_but_preserves_saturated_color(
    hass, add_bulb, add_lamp
):
    hass.states.async_set("sun.sun", "below_horizon", {"elevation": -10})
    bulb = await add_bulb("light.one", modes={ColorMode.HS})
    await add_lamp(bulb, circadian=False, dim_to_warm=True)

    await command(hass, "turn_on", brightness_pct=20)
    # On a color-only lamp, even the default white needs a dashboard swatch.
    base_white = hass.states.get("light.study").attributes["hs_color"]
    assert bulb.hs_color[1] > base_white[1]
    await command(hass, "turn_on", hs_color=(300, 50))
    assert 300 < bulb.hs_color[0] < 320  # A slight shift toward red.
    assert hass.states.get("light.study").attributes["hs_color"] == (300, 50)
    await command(hass, "turn_on", brightness_pct=100)
    assert bulb.hs_color == (300, 50)
    await command(hass, "turn_on", brightness_pct=20, hs_color=(300, 100))
    assert bulb.hs_color == (300, 100)


async def test_adopt_then_dim_with_sun_and_per_bulb_limits(hass, add_bulb, add_lamp):
    hass.states.async_set("sun.sun", "below_horizon", {"elevation": -10})
    first = await add_bulb("light.one", modes={ColorMode.COLOR_TEMP}, brightness=90)
    first._attr_min_color_temp_kelvin = 2700
    first._attr_color_temp_kelvin = 4000
    first.async_write_ha_state()
    second = await add_bulb("light.two", modes={ColorMode.COLOR_TEMP}, brightness=90)
    third = await add_bulb("light.three", brightness=90)
    entry_id = await add_lamp(first, second, third, circadian=False, dim_to_warm=False)
    assert hass.states.get("light.study").attributes["brightness"] == 90
    assert not (first.calls or second.calls or third.calls)

    await command(hass, "turn_on", brightness_pct=50)
    # HA rounds 50% to 128/255 before distributing it across the three bulbs.
    assert (first.brightness, second.brightness, third.brightness) == (128, 128, 128)
    assert first.color_temp_kelvin == 4000

    # Enabling daylight should replace the white learned at adoption.
    flow = hass.config_entries.flow
    form = await flow.async_init(
        "lightflow", context={"source": "reconfigure", "entry_id": entry_id}
    )
    await flow.async_configure(
        form["flow_id"], {"circadian": True, "dim_to_warm": True}
    )
    await hass.async_block_till_done()
    assert (first.color_temp_kelvin, second.color_temp_kelvin) == (2700, 2351)

    hass.states.async_set("sun.sun", "above_horizon", {"elevation": 40})
    await hass.async_block_till_done()
    assert first.color_temp_kelvin == second.color_temp_kelvin == 3506
    assert third.is_on
    await command(hass, "turn_off")
    assert not any(b.is_on for b in (first, second, third))


def solar_clock(hass, monkeypatch):
    """Advance the lamp clock and a rising sun together, between HA reports."""
    hass.states.async_set("sun.sun", "above_horizon", {"elevation": 12})
    reference = hass.states.get("sun.sun").last_updated
    start = round(hass.loop.time())
    elapsed = 0
    monkeypatch.setattr(hass.loop, "time", lambda: start + elapsed)
    monkeypatch.setattr(
        controller.dt_util, "utcnow", lambda: reference + timedelta(seconds=elapsed)
    )
    monkeypatch.setattr(
        controller,
        "elevation",
        lambda observer, at: 12 + 0.003 * (at - reference).total_seconds(),
    )

    async def advance_to(seconds):
        nonlocal elapsed
        elapsed = seconds
        await asyncio.sleep(0)
        await hass.async_block_till_done()

    return advance_to


async def test_steady_light_follows_sun_until_interrupted(
    hass, add_bulb, add_lamp, monkeypatch
):
    advance_to = solar_clock(hass, monkeypatch)
    bulb = await add_bulb("light.one", modes={ColorMode.COLOR_TEMP})
    await add_lamp(bulb, default_transition=0)
    await command(hass, "turn_on", brightness=255)
    assert bulb.calls[-1][1]["transition"] == 0
    assert bulb.color_temp_kelvin == 3850

    await advance_to(0.1)
    assert bulb.calls[-1][1]["transition"] == 60
    assert bulb.color_temp_kelvin == 3862
    await advance_to(20)
    hass.states.async_set(
        "sun.sun",
        "above_horizon",
        {"elevation": 12.06},
        timestamp=controller.dt_util.utcnow().timestamp(),
    )
    await hass.async_block_till_done()
    # Neither a routine sun report nor motion behind the manual level
    # should restart the running fade.
    await hass.services.async_call(
        "lightflow",
        "request",
        {"entity_id": "light.study", "key": "hall", "brightness_pct": 50},
        blocking=True,
    )
    assert len(bulb.calls) == 2
    await advance_to(60.2)
    assert bulb.color_temp_kelvin == 3873
    assert hass.states.get("light.study").attributes["color_temp_kelvin"] == 5000

    await command(hass, "turn_off")
    assert bulb.calls[-1] == ("turn_off", {"transition": 0})
    await advance_to(130)
    assert len(bulb.calls) == 4


async def test_manual_replacement_applies_before_bounded_solar_fade(
    hass, add_bulb, add_lamp, monkeypatch
):
    advance_to = solar_clock(hass, monkeypatch)
    bulb = await add_bulb("light.one", modes={ColorMode.COLOR_TEMP})
    await add_lamp(bulb, fade_limit=600)
    await command(hass, "turn_on", brightness=255, transition=30)
    await advance_to(10)
    await hass.services.async_call(
        "lightflow",
        "request",
        {
            "entity_id": "light.study",
            "key": "manual",
            "source": "manual",
            "brightness_pct": 60,
            "ttl": 45,
        },
        blocking=True,
    )
    assert bulb.brightness == 153 and bulb.calls[-1][1]["transition"] == 0
    await advance_to(11)
    assert bulb.calls[-1][1]["transition"] == 44  # Ends at expiry.
    await advance_to(55)
    assert not bulb.is_on


async def test_solar_targets_follow_bulb_handoffs(
    hass, add_bulb, add_lamp, monkeypatch
):
    advance_to = solar_clock(hass, monkeypatch)
    first = await add_bulb("light.one", modes={ColorMode.COLOR_TEMP})
    second = await add_bulb("light.two", modes={ColorMode.COLOR_TEMP})
    await add_lamp(
        first,
        second,
        dim_to_warm=False,
        mappings={"light.one": {"end": 50}, "light.two": {"start": 50}},
    )

    await command(hass, "turn_on", brightness=255, transition=40)
    # The first bulb reaches full brightness at 12.06° solar elevation.
    assert first.calls[-1][1]["transition"] == 20
    assert first.color_temp_kelvin == 3854
    assert not second.is_on

    await advance_to(20)
    # No new sun report. Both bulbs should target 12.12° at the original deadline.
    assert second.calls[-1][1]["transition"] == 20
    assert first.color_temp_kelvin == second.color_temp_kelvin == 3858


async def test_unload_during_fade_then_interrupt_and_restore_off(
    hass, add_bulb, add_lamp, monkeypatch
):
    bulb = await add_bulb("light.one")
    entry_id = await add_lamp(bulb)
    await command(hass, "turn_on", effect="breathe")
    assert hass.states.get("light.study").attributes["effect"] == "breathe"

    # Skipping the startup deadlines leaves the lamp behind the scene.
    # Let the renderer catch up before interrupting the long fade.
    clock = hass.loop.time
    for offset in (1, 1.3):
        monkeypatch.setattr(hass.loop, "time", lambda offset=offset: clock() + offset)
        await asyncio.sleep(0)
        await hass.async_block_till_done()
    assert bulb.calls[-1][1]["transition"] > 1

    entries = hass.config_entries
    assert await entries.async_unload(entry_id)
    bulb.calls.clear()
    monkeypatch.setattr(hass.loop, "time", lambda: clock() + 61)
    await asyncio.sleep(0)
    await hass.async_block_till_done()
    assert not bulb.calls

    assert await entries.async_setup(entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("light.study").attributes["effect"] == "breathe"
    await command(hass, "turn_off")
    assert not bulb.is_on
    assert await entries.async_unload(entry_id)
    await bulb.async_turn_on(brightness=100)
    assert await entries.async_setup(entry_id)
    await hass.async_block_till_done()
    assert not bulb.is_on
    assert hass.states.is_state("light.study", "off")


async def test_recovered_member_alone_rejoins_current_level(hass, add_bulb, add_lamp):
    first = await add_bulb("light.one")
    second = await add_bulb("light.two")
    await add_lamp(first, second)
    await command(hass, "turn_on", brightness=160, transition=0)
    assert (first.brightness, second.brightness) == (160, 160)
    first.calls.clear()
    second.calls.clear()

    second._attr_available = False
    second.async_write_ha_state()
    await hass.async_block_till_done()
    await command(hass, "turn_on", brightness=180, transition=0)
    assert not second.calls and first.brightness == 180
    first.calls.clear()
    second._attr_available = True
    second.async_write_ha_state()
    await hass.async_block_till_done()
    assert second.brightness == 180
    assert not first.calls


async def test_default_transition_and_overrides(hass, add_bulb, add_lamp, monkeypatch):
    bulb = await add_bulb("light.one", modes={ColorMode.COLOR_TEMP})
    await add_lamp(bulb, default_transition=2.5, circadian=False, dim_to_warm=False)
    start = round(hass.loop.time())
    monkeypatch.setattr(hass.loop, "time", lambda: start)
    await command(hass, "turn_on", brightness=200)
    assert bulb.calls[-1][1]["transition"] == 2.5
    await command(hass, "turn_on", color_temp_kelvin=4000, transition=0)
    assert bulb.calls[-1][1] == {
        "brightness": 200,
        "color_temp_kelvin": 4000,
        "transition": 0,
    }
    await command(hass, "turn_on", brightness=120, transition=5)
    assert bulb.calls[-1][1]["transition"] == 5
    await command(hass, "turn_off")
    assert bulb.calls[-1] == ("turn_off", {"transition": 2.5})
    await command(hass, "turn_off", transition=0)
    assert bulb.calls[-1] == ("turn_off", {"transition": 0})


async def test_lamp_brightness_applies_to_current_and_future_effects_and_steady_color(
    hass, add_bulb, add_lamp, monkeypatch
):
    bulb = await add_bulb("light.one", modes={ColorMode.COLOR_TEMP, ColorMode.HS})
    entry = await add_lamp(
        bulb, circadian=False, dim_to_warm=False, default_transition=0
    )
    now = round(hass.loop.time())
    monkeypatch.setattr(hass.loop, "time", lambda: now)

    def controls():
        attrs = hass.states.get("light.study").attributes
        return attrs["effect"], attrs["brightness"], attrs["color_temp_kelvin"]

    await command(hass, "turn_on", brightness=204, color_temp_kelvin=3200)
    now += 1
    await command(hass, "turn_on", effect="spectrum")
    assert controls() == ("spectrum", 204, 3200)
    assert bulb.brightness == 41 and bulb.hs_color == (0, 90)

    # HA computes a step from the virtual control, even mid-animation.
    now += 0.1
    await command(hass, "turn_on", brightness_step=-153)
    assert controls() == ("spectrum", 51, 3200)
    now += 1
    await command(hass, "turn_on", effect="breathe")
    assert controls() == ("breathe", 51, 3200)
    # Let any pending command clear the device spacing limit.
    now += 0.05
    await asyncio.sleep(0)
    await hass.async_block_till_done()
    assert bulb.brightness == 10
    await hass.config_entries.async_reload(entry)
    await hass.async_block_till_done()
    assert controls() == ("breathe", 51, 3200)
    await command(hass, "turn_on", effect="off")
    assert controls() == ("off", 51, 3200)
    assert (bulb.brightness, bulb.color_temp_kelvin) == (51, 3200)
    assert bulb.color_mode == ColorMode.COLOR_TEMP
    now += 1
    await command(hass, "turn_on", color_temp_kelvin=4000)
    assert (bulb.brightness, bulb.color_temp_kelvin) == (51, 4000)
    now += 1
    await command(hass, "turn_on", effect="spectrum")
    assert controls() == ("spectrum", 51, 4000)
    assert bulb.brightness == 10 and bulb.hs_color == (0, 90)


async def test_power_off_cancels_playback_and_preserves_steady_color(
    hass, add_bulb, add_lamp, monkeypatch
):
    bulb = await add_bulb("light.one", modes={ColorMode.HS})
    entry = await add_lamp(
        bulb, circadian=False, dim_to_warm=False, default_transition=0
    )
    lamp = hass.config_entries.async_get_entry(entry).runtime_data
    now = round(hass.loop.time())
    monkeypatch.setattr(hass.loop, "time", lambda: now)
    await command(hass, "turn_on", brightness=150, hs_color=(210, 80))
    now += 1
    await command(hass, "turn_on", effect="spectrum", brightness=100)
    assert bulb.brightness == 20
    attrs = hass.states.get("light.study").attributes
    assert (attrs["brightness"], attrs["hs_color"]) == (100, (210, 80))
    run = lamp.playback
    await command(hass, "turn_off")
    assert not bulb.is_on
    assert lamp.playback is None and "scene" not in lamp.stored
    assert run.timer.cancelled() and run.refill.cancelled()
    await command(hass, "turn_on")
    assert hass.states.get("light.study").attributes["effect"] == "off"
    assert (bulb.brightness, bulb.hs_color) == (100, (210, 80))

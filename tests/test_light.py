"""Drive the virtual lamp through Home Assistant and inspect the physical lights."""

import asyncio

from homeassistant.components.light import ColorMode


async def command(hass, service, **data):
    await hass.services.async_call(
        "light", service, data, target={"entity_id": "light.study"}, blocking=True
    )
    await hass.async_block_till_done()


async def test_dashboard_edits_during_a_slow_turn_on(
    hass, add_bulb, add_lamp, monkeypatch
):
    hass.states.async_set("sun.sun", "above_horizon", {"elevation": 30})
    bulb = await add_bulb("light.one", modes={ColorMode.COLOR_TEMP})
    await add_lamp(bulb)
    start = hass.loop.time()
    monkeypatch.setattr(hass.loop, "time", lambda: start)

    await command(hass, "turn_on", brightness_pct=80, transition=30)
    assert hass.states.get("light.study").attributes["brightness"] == 204
    # A separate color command must leave the brightness fade in progress.
    await command(hass, "turn_on", color_temp_kelvin=3500)
    assert hass.states.get("light.study").attributes["color_temp_kelvin"] == 3500
    assert bulb.calls[-1] == (
        "turn_on",
        {"brightness": 204, "color_temp_kelvin": 3200, "transition": 30},
    )
    await command(hass, "turn_on", brightness_step_pct=-20)
    assert bulb.brightness == 153 and bulb.is_on
    await command(hass, "turn_off", transition=5)
    assert hass.states.is_state("light.study", "off")
    assert bulb.calls[-1] == ("turn_off", {"transition": 5})


async def test_manual_color_tracks_sun_without_drift_after_reload(
    hass, add_bulb, add_lamp
):
    bulb = await add_bulb("light.one", modes={ColorMode.COLOR_TEMP, ColorMode.HS})
    entry_id = await add_lamp(bulb, dim_to_warm=False)
    hass.states.async_set("sun.sun", "above_horizon", {"elevation": 30})
    await command(hass, "turn_on", brightness=128, color_temp_kelvin=4000)
    assert bulb.color_temp_kelvin == 4000

    hass.states.async_set("sun.sun", "below_horizon", {"elevation": -6})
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

    hass.states.async_set("sun.sun", "above_horizon", {"elevation": 30})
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
    assert (first.brightness, second.brightness, third.is_on) == (255, 129, False)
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
    assert not third.is_on
    await command(hass, "turn_off")
    assert not any(b.is_on for b in (first, second, third))


async def test_unload_during_fade_then_interrupt_and_restore_off(
    hass, add_bulb, add_lamp, monkeypatch
):
    bulb = await add_bulb("light.one")
    entry_id = await add_lamp(bulb)
    await command(hass, "turn_on", effect="breathe")
    assert hass.states.get("light.study").attributes["effect"] == "breathe"

    # Advance past the initial join, yielding once so due timers can dispatch.
    clock = hass.loop.time
    monkeypatch.setattr(hass.loop, "time", lambda: clock() + 1)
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
    assert (first.brightness, second.brightness) == (255, 65)
    first.calls.clear()
    second.calls.clear()

    second._attr_available = False
    second.async_write_ha_state()
    await hass.async_block_till_done()
    await command(hass, "turn_on", brightness=180, transition=0)
    assert not second.calls
    second._attr_available = True
    second.async_write_ha_state()
    await hass.async_block_till_done()
    assert second.brightness == 105
    assert not first.calls

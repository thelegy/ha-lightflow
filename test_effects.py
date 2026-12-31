"""Drive Home Assistant light services and check both entities."""

import asyncio

import pytest
from homeassistant.components.light import ColorMode


@pytest.fixture
async def office(hass, add_bulb, add_lamp, monkeypatch):
    bulb = await add_bulb("light.raw", modes={ColorMode.COLOR_TEMP, ColorMode.HS})
    await add_lamp(
        bulb, name="Office", circadian=False, dim_to_warm=False, default_transition=0
    )
    now = round(hass.loop.time())
    monkeypatch.setattr(hass.loop, "time", lambda: now)

    async def command(service="turn_on", *, after=1, settle=0, **args):
        nonlocal now
        now += after
        await hass.services.async_call(
            "light", service, args, target={"entity_id": "light.office"}, blocking=True
        )
        if settle:
            now += settle
            await asyncio.sleep(0)
        await hass.async_block_till_done()
        return (
            hass.states.get("light.office").attributes,
            hass.states.get("light.raw").attributes,
        )

    await command(brightness_pct=80, color_temp_kelvin=3200)
    return command


async def test_only_the_bulb_changes_color_during_spectrum(office):
    virtual, bulb = await office(effect="spectrum")
    assert virtual["color_temp_kelvin"] == 3200
    assert bulb["hs_color"] == (0, 90)


async def test_no_slider_edit_restores_the_original_80_percent(office):
    await office(effect="spectrum")
    virtual, bulb = await office(effect="off")
    assert (virtual["brightness"], bulb["brightness"]) == (204, 204)
    assert bulb["color_temp_kelvin"] == 3200


async def test_slider_scales_the_current_effect_and_the_next_one(office):
    await office(effect="spectrum")
    virtual, bulb = await office(brightness_pct=20, after=0.1)
    assert virtual["brightness"] == 51  # 20% of 255
    assert 0 < bulb["brightness"] < 51
    virtual, bulb = await office(effect="breathe", settle=0.05)
    assert virtual["brightness"] == 51
    assert bulb["brightness"] == 10  # Breathe starts at 20% of 51.


async def test_stopping_after_dimming_keeps_20_percent_for_steady_colors(office):
    await office(effect="spectrum")
    await office(brightness_pct=20)
    virtual, bulb = await office(effect="off")
    assert round(bulb["brightness"] * 100 / 255) == 20
    assert (virtual["brightness"], virtual["color_temp_kelvin"]) == (51, 3200)
    virtual, bulb = await office(color_temp_kelvin=4000)
    assert (bulb["brightness"], bulb["color_temp_kelvin"]) == (51, 4000)


async def test_powering_the_lamp_back_on_keeps_the_effect_off(office):
    await office(effect="breathe")
    await office("turn_off")
    virtual, bulb = await office()
    assert virtual["effect"] == "off"
    assert (bulb["brightness"], bulb["color_temp_kelvin"]) == (204, 3200)


async def test_stopping_during_the_fade_does_not_flash_the_old_brightness(office):
    await office(effect="breathe")
    await office(brightness_pct=20, transition=1)
    virtual, bulb = await office(effect="off", after=0.3)
    assert virtual["brightness"] == 51
    assert bulb["brightness"] == 51

"""Drive Home Assistant light services and check both entities."""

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

    async def command(service="turn_on", **args):
        nonlocal now
        now += 1
        await hass.services.async_call(
            "light", service, args, target={"entity_id": "light.office"}, blocking=True
        )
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


async def test_stopping_the_dimmed_effect_restores_80_percent(office):
    await office(effect="spectrum")
    virtual, bulb = await office(brightness_pct=20)
    assert round(virtual["brightness"] * 100 / 255) == 20
    virtual, bulb = await office(effect="off")
    assert round(bulb["brightness"] * 100 / 255) == 80
    assert (virtual["brightness"], virtual["color_temp_kelvin"]) == (204, 3200)
    assert bulb["color_temp_kelvin"] == 3200


async def test_powering_the_lamp_back_on_keeps_the_effect_off(office):
    await office(effect="breathe")
    await office("turn_off")
    virtual, bulb = await office()
    assert virtual["effect"] == "off"
    assert (bulb["brightness"], bulb["color_temp_kelvin"]) == (204, 3200)

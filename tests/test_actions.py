"""HA automations can interrupt one lamp without losing a shared scene."""

import asyncio

from homeassistant.core import Context


async def test_motion_and_doorbell_rejoin_uninterrupted_lamp(
    hass, add_bulb, add_lamp, monkeypatch
):
    study = await add_bulb("light.desk")
    hall = await add_bulb("light.ceiling")
    await add_lamp(study)
    await add_lamp(hall, name="Hall")

    start = round(hass.loop.time())
    elapsed = 0
    monkeypatch.setattr(hass.loop, "time", lambda: start + elapsed)

    async def advance_to(seconds):
        nonlocal elapsed
        elapsed = seconds
        await asyncio.sleep(0)  # Let the loop dispatch due timers.
        await hass.async_block_till_done()

    async def action(service, key, target="light.study", **data):
        await hass.services.async_call(
            "lightflow",
            service,
            {"key": key, **data},
            target={"entity_id": target},
            blocking=True,
        )
        await hass.async_block_till_done()

    await action("play", "evening", ["light.study", "light.hall"], preset="breathe")
    await advance_to(0.5)
    assert study.calls == hall.calls

    await advance_to(18)
    await action("request", "hall_motion", source="motion", brightness_pct=90, ttl=7)
    await advance_to(19)
    await action("inhibit", "movie", sources=["motion"])
    assert study.brightness == 135  # Join the rising Oklab fade at t=19.5.
    await advance_to(20)
    await action("release", "movie")
    assert study.brightness == 230
    await advance_to(24)
    await action("play", "bell", preset="warm_double_pulse")
    assert study.brightness == 255

    await advance_to(25)  # Motion expires underneath the pulse.
    for t in (25.2, 25.4, 25.6, 25.8):
        await advance_to(t)
    # The final native leg meets the running scene at second 26.
    assert study.brightness == 175
    await advance_to(26)
    assert hass.states.get("light.study").attributes["brightness"] == 255
    assert study.brightness == hall.brightness == 204
    assert study.calls[-1][1]["transition"] == 4


async def test_blackout_overrides_individual_control(hass, add_bulb, add_lamp):
    desk = await add_bulb("light.desk")
    shelf = await add_bulb("light.shelf")
    await add_lamp(desk, shelf)

    async def request(source, **data):
        await hass.services.async_call(
            "lightflow",
            "request",
            {"key": source, "source": source, **data},
            target={"entity_id": "light.study"},
            blocking=True,
        )
        await hass.async_block_till_done()

    await request("motion", brightness_pct=20)
    desk.async_set_context(Context(user_id="reader"))
    await desk.async_turn_on(brightness=70)
    await hass.async_block_till_done()

    await request("motion", brightness_pct=90)
    assert (desk.brightness, shelf.brightness) == (70, 230)
    await request("blackout")
    assert not desk.is_on and not shelf.is_on

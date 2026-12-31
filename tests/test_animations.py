"""Run real TypeScript collections through the packaged engine and HA."""

import asyncio
import logging
from pathlib import Path

import pytest
from homeassistant.components.light import ColorMode, LightEntityFeature

from custom_components.lightflow.animations import playback
from custom_components.lightflow.animations.library import LIBRARY
from custom_components.lightflow.runtime import ENGINE

OCEAN = Path(__file__).parents[1] / "animations" / "ocean.ts"
CONSOLE = "custom_components.lightflow.animations.console"


async def test_animation_console(hass, add_bulb, add_lamp, tmp_path, caplog):
    directory = tmp_path / "lightflow"
    directory.mkdir()
    (directory / "demo.ts").write_text("""
    import {animation, hold} from "lightflow/v1"
    console.log("loaded")
    animation({id: "wave", name: "Wave", *run() {
      const { count } = yield
      console.debug("lamps", {count})
      yield hold(1.25)
      console.warn("fallback")
      console.error(new Error("recoverable"))
      yield hold(0.5)
      console.info("finished", true)
    }})
    """)
    caplog.set_level(logging.DEBUG, logger=CONSOLE)
    await add_lamp(await add_bulb("light.desk"))
    await hass.services.async_call(
        "light",
        "turn_on",
        {"entity_id": "light.study", "effect": "demo/wave"},
        blocking=True,
    )
    assert [
        (level, msg) for name, level, msg in caplog.record_tuples if name == CONSOLE
    ] == [
        (logging.INFO, "[demo.ts @ 0.000000s] loaded"),
        (logging.INFO, "[demo/wave @ 0.000000s] loaded"),
        (logging.DEBUG, '[demo/wave @ 0.000000s] lamps {"count":1}'),
        (logging.WARNING, "[demo/wave @ 1.250000s] fallback"),
        (logging.ERROR, "[demo/wave @ 1.250000s] Error: recoverable"),
        (logging.INFO, "[demo/wave @ 1.750000s] finished true"),
    ]


async def test_spectrum_combines_color_and_gain_and_restores_phase(
    hass, add_bulb, add_lamp, monkeypatch
):
    bulb = await add_bulb("light.desk", modes={ColorMode.HS}, brightness=153)
    entry = await add_lamp(bulb, circadian=False, dim_to_warm=False)
    start = round(hass.loop.time())
    elapsed = 0
    monkeypatch.setattr(hass.loop, "time", lambda: start + elapsed)
    monkeypatch.setattr(playback, "time", lambda: 1000000 + elapsed)
    await hass.services.async_call(
        "light",
        "turn_on",
        {"entity_id": "light.study", "effect": "spectrum"},
        blocking=True,
    )

    def rendered():
        frame = hass.config_entries.async_get_entry(entry).runtime_data.state["frame"]
        return round(frame["level"] * 255), tuple(frame["color"])

    # Check the join, a full cycle and a restore partway through a fade.
    assert 0 < bulb.calls[-1][1]["transition"] <= 1
    assert 0 < bulb.hs_color[0] < 60
    bulb.calls.clear()
    for elapsed in (0.5, *range(5, 26, 5), 27, *range(30, 61, 5)):
        await asyncio.sleep(0)
        await hass.async_block_till_done()
        if elapsed == 27:
            # Capture an uninterrupted point inside a fade for the restore below.
            controller = hass.config_entries.async_get_entry(entry).runtime_data
            await controller.async_update({"type": "refresh"})
            uninterrupted = rendered()
        assert len(bulb.calls) <= 1
        if bulb.calls:
            command = bulb.calls[0][1]
            assert 0 < command["transition"] <= 10 - elapsed % 10
            bulb.calls.clear()

    wrapped = hass.states.get("light.study").attributes
    assert (wrapped["brightness"], wrapped["hs_color"]) == (153, None)
    assert rendered() == (31, (0, 90))  # 20% of the virtual brightness (153).
    await hass.config_entries.async_unload(entry)
    elapsed = 36627  # More than ten hours later, 27 seconds into the cycle.
    await hass.config_entries.async_setup(entry)
    await hass.async_block_till_done()
    state = hass.states.get("light.study")
    assert state.attributes["brightness"] == 153
    assert rendered() == uninterrupted
    elapsed += 3
    await asyncio.sleep(0)
    await hass.async_block_till_done()
    assert rendered() == (122, (180, 90))  # 80% of 153.


async def test_bundled_animation_can_finish_after_a_long_wait(
    hass, add_bulb, add_lamp, tmp_path, monkeypatch
):
    bulb = await add_bulb("light.desk", brightness=100)
    await add_lamp(bulb, circadian=False, dim_to_warm=False)
    path = tmp_path / "presets.ts"
    monkeypatch.setattr(playback, "PRESETS", path)
    path.write_text("""
    import {animation, fade, from, hold, oklab, sequence} from "lightflow/v1"
    animation({ id: "breathe", name: "One shot",
        run: from(oklab(Math.cbrt(0.2), 0, 0), sequence(
            hold(125), fade(oklab(Math.cbrt(0.9), 0, 0), 5)
        ))
    })
    """)
    start = round(hass.loop.time())
    elapsed = 0
    monkeypatch.setattr(hass.loop, "time", lambda: start + elapsed)
    await hass.services.async_call(
        "light",
        "turn_on",
        {"entity_id": "light.study", "effect": "breathe"},
        blocking=True,
    )
    for elapsed in range(5, 201, 5):
        await asyncio.sleep(0)
        await hass.async_block_till_done()
        if elapsed < 125:
            assert bulb.brightness == 20
        elif elapsed == 125:
            assert 20 < bulb.brightness <= 90
        else:
            assert bulb.brightness == 90


async def test_playback(hass, add_bulb, add_lamp, tmp_path, monkeypatch):
    bulb = await add_bulb(
        "light.desk", modes={ColorMode.COLOR_TEMP, ColorMode.HS}, brightness=51
    )
    await add_lamp(bulb, circadian=False, dim_to_warm=False)
    directory = tmp_path / "lightflow"
    directory.mkdir()
    (directory / "ocean.ts").write_text(OCEAN.read_text())
    elapsed = 0
    start = round(hass.loop.time())
    monkeypatch.setattr(hass.loop, "time", lambda: start + elapsed)

    async def advance(seconds):
        nonlocal elapsed
        elapsed = seconds
        await asyncio.sleep(0)
        await hass.async_block_till_done()

    async def action(service, key="waves", **data):
        await hass.services.async_call(
            "lightflow",
            service,
            {"key": key, "entity_id": "light.study", **data},
            blocking=True,
        )
        await hass.async_block_till_done()

    await action(
        "animate", collection="ocean", animation="tide", speed=2, transition=0.5
    )
    assert hass.states.get("light.study").attributes["brightness"] == 51
    await advance(0.25)
    assert bulb.calls[-1][1]["transition"] == 0.25
    assert bulb.brightness == 17  # One third of the way through the accelerated fade.
    await advance(0.5)
    assert 0 < bulb.calls[-1][1]["transition"] <= 1
    await advance(1.5)
    assert hass.states.get("light.study").attributes["brightness"] == 51
    assert 0 < bulb.calls[-1][1]["transition"] <= 2.5
    await advance(4)
    assert bulb.brightness == 10
    await advance(5)
    assert bulb.brightness > 10
    await advance(10)
    await advance(11.5)
    assert hass.states.get("light.study").attributes["brightness"] == 51
    await action("release")
    bulb.calls.clear()
    await advance(20)
    assert not bulb.calls
    (directory / "ocean.ts").write_text("""
    import {animation, fade, from, hold, hsl, kelvin, sequence} from 'lightflow/v1'
    animation({id:'white', name:'White', run: from(
        hsl(240, 1, 0.5), sequence(hold(1), fade(kelvin(3000), 4))
    )})
    """)
    await action("animate", collection="ocean", animation="white")
    await advance(21)
    assert 0 < bulb.calls[-1][1]["transition"] <= 4
    await advance(25)
    # A color lamp renders the white point in its native color mode.
    assert bulb.hs_color == pytest.approx((27.8, 56.9), abs=1)


async def test_one_virtual_color_reaches_xy_and_hs_members(
    hass, add_bulb, add_lamp, tmp_path
):
    directory = tmp_path / "lightflow"
    directory.mkdir()
    (directory / "curves.ts").write_text("""
    import {animation, from, hold, xy} from "lightflow/v1"
    animation({ id: "gamut", name: "Gamut", run: from(xy(0.69, 0.3), function* () {
      const { count, lamps } = yield
      if (count !== 1 || lamps[0].memberCount !== 2) throw Error("wrong selection")
      yield hold(1)
    })})
    """)
    wide = await add_bulb("light.wide", modes={ColorMode.XY, ColorMode.HS})
    other = await add_bulb("light.other", modes={ColorMode.HS})
    await add_lamp(wide, other, circadian=False, dim_to_warm=False)
    await hass.services.async_call(
        "light",
        "turn_on",
        {"entity_id": "light.study", "effect": "curves/gamut"},
        blocking=True,
    )
    assert wide.calls[-1][1]["xy_color"] == (0.69, 0.3)
    assert "hs_color" in other.calls[-1][1]


async def test_notification_rejoins_script_in_phase(
    hass, add_bulb, add_lamp, tmp_path, monkeypatch
):
    bulb = await add_bulb("light.desk", modes={ColorMode.COLOR_TEMP}, brightness=102)
    await add_lamp(bulb, circadian=False, dim_to_warm=False)
    directory = tmp_path / "lightflow"
    directory.mkdir()
    (directory / "custom.ts").write_text("""
    import {animation, black, fade, from, hold, kelvin, mix, sequence} from 'lightflow/v1'
    animation({ id: 'sun', name: 'Sun', run: mix(
        black,
        from(kelvin(2000), sequence(hold(1), fade(kelvin(6000), 10))),
        from(Math.cbrt(0.4), sequence(hold(1), fade(1, 20)))
    )})
    """)
    start = round(hass.loop.time())
    elapsed = 0
    monkeypatch.setattr(hass.loop, "time", lambda: start + elapsed)

    async def advance(seconds):
        nonlocal elapsed
        elapsed = seconds
        await asyncio.sleep(0)
        await hass.async_block_till_done()

    await hass.services.async_call(
        "lightflow",
        "animate",
        {
            "entity_id": "light.study",
            "key": "sunrise",
            "collection": "custom",
            "animation": "sun",
            "transition": 0,
        },
        blocking=True,
    )
    assert bulb.color_temp_kelvin == pytest.approx(2000, abs=150)
    assert hass.states.get("light.study").attributes["color_temp_kelvin"] is None
    await advance(1)
    assert 41 < bulb.brightness < 72
    assert 0 < bulb.calls[-1][1]["transition"] <= 10
    await advance(3.5)
    await hass.services.async_call(
        "lightflow",
        "play",
        {"entity_id": "light.study", "key": "bell", "preset": "warm_double_pulse"},
        blocking=True,
    )
    assert 2000 < bulb.color_temp_kelvin < 3000
    await advance(5.5)
    assert bulb.calls[-1][1]["transition"] == 0.5
    # The command lands five seconds into the color fade, one quarter
    # of the way through the independent Oklab gain curve.
    gain = 0.4 ** (1 / 3)
    assert bulb.brightness == pytest.approx(102 * (gain + (1 - gain) / 4) ** 3, abs=6)
    assert 3000 < bulb.color_temp_kelvin < 4500
    await advance(6)
    assert 0 < bulb.calls[-1][1]["transition"] <= 5
    await advance(11)
    assert bulb.color_temp_kelvin == pytest.approx(6000, abs=250)
    assert bulb.brightness == 102
    assert bulb.calls[-1][1]["transition"] == 10


async def test_partial_release_during_startup(
    hass, add_bulb, add_lamp, tmp_path, monkeypatch
):
    first = await add_bulb("light.first")
    second = await add_bulb("light.second")
    await add_lamp(first, name="A")
    await add_lamp(second, name="B")
    directory = tmp_path / "lightflow"
    directory.mkdir()
    (directory / "dance.ts").write_text("""
    import {animation, black, from, hold, oklab} from 'lightflow/v1'
    animation({ id: 'wave', name: 'Wave', run: from([black, oklab(Math.cbrt(0.8), 0, 0)], hold(1)) })
    """)
    engine = hass.data[ENGINE]
    request = engine.request

    async def release_during_load(job, forecast=None):
        if job["type"] == "start":
            await hass.services.async_call(
                "lightflow",
                "release",
                {"entity_id": "light.a", "key": "demo"},
                blocking=True,
            )
        return await request(job, forecast)

    monkeypatch.setattr(engine, "request", release_during_load)
    await hass.services.async_call(
        "lightflow",
        "animate",
        {
            "entity_id": ["light.a", "light.b"],
            "key": "demo",
            "collection": "dance",
            "animation": "wave",
            "transition": 0,
        },
        blocking=True,
    )
    assert not first.is_on
    assert second.brightness == 204


async def test_animation_maps_explicit_start_independently_of_composite_level(
    hass, add_bulb, tmp_path, monkeypatch
):
    first = await add_bulb("light.first", brightness=255)
    second = await add_bulb("light.second")
    fixed = await add_bulb("light.fixed")
    fixed._attr_supported_features = LightEntityFeature(0)
    fixed.async_write_ha_state()
    members = [first.entity_id, second.entity_id]
    flow = hass.config_entries.flow
    form = await flow.async_init("lightflow", context={"source": "user"})
    result = await flow.async_configure(
        form["flow_id"],
        {
            "members": [first.entity_id, fixed.entity_id, second.entity_id],
            "take_over_ids": False,
        },
    )
    entry = result["result"]
    await hass.async_block_till_done()
    sub = hass.config_entries.subentries
    form = await sub.async_init(
        (entry.entry_id, "composite"), context={"source": "user"}
    )
    fid = form["flow_id"]
    await sub.async_configure(
        fid, {"name": "Room", "members": [*members, fixed.entity_id], "customize": True}
    )
    for member, limits in zip(members, [{"end": 50}, {"start": 50}], strict=True):
        await sub.async_configure(fid, {"member": member})
        await sub.async_configure(fid, limits)
    await sub.async_configure(fid, {"member": "save"})
    await hass.async_block_till_done()
    directory = tmp_path / "lightflow"
    directory.mkdir()
    (directory / "rise.ts").write_text("""
    import {animation, fade, from, oklab} from 'lightflow/v1'
    const start = oklab(Math.cbrt(0.25), 0, 0)
    animation({ id: "up", name: "Rise", run: from(start, fade(oklab(1, 0, 0), 10)) })
    """)
    await hass.data[LIBRARY].scan()
    await hass.async_block_till_done()
    now = round(hass.loop.time())
    monkeypatch.setattr(hass.loop, "time", lambda: now)

    await hass.services.async_call(
        "light",
        "turn_on",
        {"entity_id": "light.room", "effect": "rise/up", "transition": 0},
        blocking=True,
    )
    # An immediate entry maps the explicit 25% start to 50% on this member.
    assert first.brightness == pytest.approx(128, abs=1)
    assert not second.is_on
    for delta in (0.5, 5, 5):
        now += delta
        await asyncio.sleep(0)
        await hass.async_block_till_done()
    assert first.brightness == second.brightness == 255

    async def dim_effect(effect):
        nonlocal now
        now += 1
        await hass.services.async_call(
            "light",
            "turn_on",
            {"entity_id": "light.room", "brightness": 64, "transition": 0},
            blocking=True,
        )
        for name in ("first", "second"):
            attrs = hass.states.get(f"light.{name}_lightflow").attributes
            assert (attrs["effect"], attrs["brightness"]) == (effect, 64)
        assert not fixed.is_on

    # Only the custom scene maps its output. The second member stays in
    # playback even when its ramp maps the scaled cue to zero.
    await dim_effect("rise/up")
    assert first.brightness == 128 and not second.is_on
    now += 1
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": "light.room", "effect": "off"}, blocking=True
    )
    assert first.brightness == second.brightness == 64 and not fixed.is_on
    now += 0.1

    # Built-ins use each wrapper's own brightness before and after reload.
    monkeypatch.setattr(playback, "time", lambda: 1000000)
    await hass.services.async_call(
        "lightflow",
        "play",
        {
            "entity_id": "light.room",
            "key": "demo",
            "preset": "breathe",
            "transition": 0,
        },
        blocking=True,
    )
    assert first.brightness == second.brightness == 13
    await dim_effect("breathe")
    # This member yields during setup between the two dimmers. Both must
    # still resume from a single timeline.
    await hass.services.async_call(
        "light",
        "turn_on",
        {"entity_id": "light.fixed_lightflow", "brightness": 100},
        blocking=True,
    )
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert first.brightness == second.brightness == 13
    first_state = hass.states.get("light.first_lightflow")
    second_state = hass.states.get("light.second_lightflow")
    assert first_state.context.id == second_state.context.id

    # A group power-off must also detach members HA skips while offline.
    second._attr_available = False
    second.async_write_ha_state()
    await hass.async_block_till_done()
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": "light.room", "transition": 0}, blocking=True
    )
    second._attr_available = True
    second.async_write_ha_state()
    await hass.async_block_till_done()
    assert not first.is_on and not second.is_on
    assert all(c.playback is None for c in entry.runtime_data.values())


async def test_effect_picker_discovers_and_refreshes_collections(
    hass, add_bulb, add_lamp, tmp_path
):
    directory = tmp_path / "lightflow"
    directory.mkdir()
    (directory / "broken.ts").write_text("throw Error('broken')")
    path = directory / "ocean.ts"
    path.write_text(OCEAN.read_text())
    bulb = await add_bulb("light.desk", brightness=128)
    await add_lamp(bulb, default_transition=0)

    def effects():
        return hass.states.get("light.study").attributes["effect_list"]

    assert effects() == ["off", "breathe", "spectrum", "ocean/tide", "ocean/wave"]
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": "light.study"}, blocking=True
    )

    async def select(effect):
        await hass.services.async_call(
            "light",
            "turn_on",
            {"entity_id": "light.study", "effect": effect},
            blocking=True,
        )
        await hass.async_block_till_done()
        state = hass.states.get("light.study")
        if effect == "off":
            assert state.state == "off" and not bulb.is_on
        else:
            assert state.attributes["effect"] == effect

    await select("ocean/tide")
    assert hass.states.get("light.study").attributes["brightness"] == 128
    await select("off")
    await select("spectrum")
    path.unlink()
    (directory / "new.ts").write_text(OCEAN.read_text())
    await hass.data[LIBRARY].scan()
    assert effects() == ["off", "breathe", "spectrum", "new/tide", "new/wave"]


async def test_simulator_only_serves_discovered_collections_to_admins(
    hass, add_bulb, add_lamp, tmp_path
):
    from unittest.mock import Mock

    from homeassistant.exceptions import Unauthorized

    from custom_components.lightflow.curves import animations

    directory = tmp_path / "lightflow"
    directory.mkdir()
    path = directory / "coast.ts"
    path.write_text(OCEAN.read_text())
    await add_lamp(await add_bulb("light.desk"))
    connection = Mock()
    msg = {"id": 1, "type": "lightflow/animations"}
    connection.user.is_admin = False
    with pytest.raises(Unauthorized):
        animations(hass, connection, msg)

    connection.user.is_admin = True
    animations(hass, connection, msg)
    connection.send_result.assert_called_once_with(1, ["coast/tide", "coast/wave"])

    selection = {**msg, "effect": "coast/wave"}
    animations(hass, connection, selection)
    await hass.async_block_till_done(wait_background_tasks=True)
    connection.send_result.assert_called_with(
        1, {"id": "wave", "source": path.read_text()}
    )

    animations(hass, connection, {**msg, "effect": "../private/wave"})
    path.unlink()
    path.symlink_to(OCEAN)
    animations(hass, connection, selection)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert connection.send_error.call_count == 2
    assert connection.send_result.call_count == 2

"""Run real TypeScript collections through the isolated Wasm worker and HA."""

import asyncio
import logging
from collections import Counter
from pathlib import Path

import pytest
from homeassistant.components.light import ColorMode, LightEntityFeature
from homeassistant.exceptions import HomeAssistantError

from custom_components.lightflow.animations import playback
from custom_components.lightflow.animations.library import LIBRARY
from custom_components.lightflow.animations.model import decode
from custom_components.lightflow.animations.runtime import Runtime
from custom_components.lightflow.runtime import ENGINE

EXAMPLES = Path(__file__).parents[1] / "animations"
OCEAN = EXAMPLES / "ocean.ts"
CONSOLE = "custom_components.lightflow.animations.console"
BLACK = {"L": 0, "a": 0, "b": 0}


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


async def test_console_limits_reset_and_preserve_logs_on_error(
    hass, add_bulb, add_lamp, caplog
):
    await add_lamp(await add_bulb("light.desk"))
    runtime = hass.data[LIBRARY].runtime
    source = """
    import {animation, hold} from "lightflow/v1"
    animation({id:"test", name:"Test", *run() {
      const cycle: {self?: unknown} = {}
      cycle.self = cycle
      console.warn(cycle)
      for (let i = 0; i < 100; ++i) console.warn("x".repeat(900))
      yield hold(11)
      console.warn("last message")
      throw new Error("unrecoverable")
    }})
    """
    _, done = await runtime.request(
        "run",
        source=source,
        animation="test",
        label="demo/test",
        counts=[1],
        elapsed=2,
        until=10_000_000,
    )
    assert not done
    logs = [msg for name, _, msg in caplog.record_tuples if name == CONSOLE]
    assert len(logs) == 17
    assert logs[0] == "[demo/test @ 2.000000s] [unserializable]"
    assert logs[1] == "[demo/test @ 2.000000s] " + "x" * 512
    assert "suppressed" in logs[-1]
    caplog.clear()
    with pytest.raises(HomeAssistantError, match="unrecoverable"):
        await runtime.request("run", until=15_000_000)
    assert [msg for name, _, msg in caplog.record_tuples if name == CONSOLE] == [
        "[demo/test @ 13.000000s] last message"
    ]


async def test_worker_isolation_and_buffer_boundaries(hass, add_bulb, add_lamp):
    bulb = await add_bulb("light.desk")
    await add_lamp(bulb)
    runtime = hass.data[LIBRARY].runtime
    vm = hass.data[ENGINE]._vm
    source = OCEAN.read_text()
    args = {"source": source, "animation": "wave", "counts": [1] * 3}
    whole, _ = await runtime.request("a", until=15000000, **args)
    # Each crest keeps its full duration, even as the next lamp starts.
    assert [(row[0], row[1], row[3]) for row in whole[:7]] == [
        (0, [0, 1, 2], 2),
        (2_000_000, [0], 3),
        (2_500_000, [1], 3),
        (3_000_000, [2], 3),
        (5_000_000, [0], 5),
        (5_500_000, [1], 5),
        (6_000_000, [2], 5),
    ]
    part, _ = await runtime.request("b", until=2500000, **args)
    for program in [
        source.replace("lightflow/v1", "node:fs"),
        source.replace("lightflow/v1", "./local.js"),
        "while (true) {}",
        source.replace("*run() {", "*run() { while(true) yield;"),
        "await new Promise(() => {});" + source,
        "const x: =" + source,
        "throw Error('error');" + source,
        "new ArrayBuffer(100000000);" + source,
        "globalThis.lightflow.processBatch('[]');" + source,
    ]:
        with pytest.raises(HomeAssistantError):
            await runtime.request(
                "bad", source=program, animation="wave", counts=[1] * 3, until=15000000
            )
    rest, _ = await runtime.request("b", until=15000000)
    assert part + rest == whole
    assert runtime.process.returncode is None

    # Even a busy animation queue must leave the same lamp VM usable.
    async with runtime.lock, asyncio.timeout(3):
        await hass.services.async_call(
            "light",
            "turn_on",
            {"entity_id": "light.study", "brightness": 120},
            blocking=True,
        )
    assert bulb.brightness == 120 and hass.data[ENGINE]._vm is vm
    await hass.async_stop()
    assert runtime.process is None and hass.data[ENGINE]._vm is None


async def test_sparkle_shares_the_background_and_replays_across_windows(
    hass, add_bulb, add_lamp
):
    await add_lamp(await add_bulb("light.desk"))
    runtime = hass.data[LIBRARY].runtime
    source = (EXAMPLES / "aurora.ts").read_text()
    args = {"source": source, "counts": [1] * 32, "animation": "sparkle"}
    batch = await runtime.request("fixed", until=10_000_000, **args)
    whole, _ = batch
    assert whole[0][1] == list(range(32))
    cues, done = decode(batch, 32, -1, 10_000_000, 2)
    assert not done
    peaks = Counter(c.points[-1]["L"] for c in cues[32:64])
    assert sorted(peaks.values()) == [1, 31]
    assert cues[32].duration == 0.15  # 0.3 seconds at double speed

    # A run ID seeds randomness. Splitting the lookahead must not reseed it.
    await runtime.request("fixed")
    left, _ = await runtime.request("fixed", until=4_000_000, **args)
    right, _ = await runtime.request("fixed", until=10_000_000)
    assert left + right == whole
    other, _ = await runtime.request("other", until=4_000_000, **args)
    assert other != left


@pytest.mark.parametrize(
    ("members", "points"),
    [
        ([-1], [BLACK]),
        ([1], [BLACK]),
        ([False], [BLACK]),
        ([0] * 513, [BLACK]),
        ([0], []),
        ([0], [BLACK] * 18),
        ([0], [{**BLACK, "L": float("nan")}]),
        ([0], [{**BLACK, "a": False}]),
        ([0], [{**BLACK, "extra": 1}]),
    ],
)
def test_decoder_rejects_invalid_worker_output(members, points):
    with pytest.raises(ValueError):
        decode([[[0, members, points, 1]], True], 1, -1, 0, 1)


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
    for t in (3.9, 4.3, 4.7, 5.1, 5.3):
        await advance(t)
    # The last pulse leg lands 4.5 seconds into both independent curves.
    gain = 0.4 ** (1 / 3)
    assert bulb.brightness == pytest.approx(
        102 * (gain + (1 - gain) * 4.5 / 20) ** 3, abs=6
    )
    assert 3000 < bulb.color_temp_kelvin < 4500
    await advance(5.5)
    # Resume the same native segment that was already heading to second six.
    assert bulb.calls[-1][1]["transition"] == 0.5
    await advance(6)
    assert bulb.calls[-1][1]["transition"] == 5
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
    request = Runtime.request

    async def release_during_load(runtime, run, **fields):
        if "source" in fields:
            await hass.services.async_call(
                "lightflow",
                "release",
                {"entity_id": "light.a", "key": "demo"},
                blocking=True,
            )
        return await request(runtime, run, **fields)

    monkeypatch.setattr(Runtime, "request", release_during_load)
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
    # still resume from a single worker timeline.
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

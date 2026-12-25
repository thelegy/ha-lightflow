"""Run real TypeScript collections through the isolated Wasm worker and HA."""

import asyncio
from pathlib import Path

import pytest
from homeassistant.components.light import ColorMode, LightEntityFeature
from homeassistant.exceptions import HomeAssistantError

from custom_components.lightflow.animations import playback
from custom_components.lightflow.animations.expression import transitions
from custom_components.lightflow.animations.library import LIBRARY
from custom_components.lightflow.animations.model import decode
from custom_components.lightflow.animations.runtime import Runtime

OCEAN = Path(__file__).parents[1] / "animations/ocean.ts"


def evaluate(expression, initial, fraction):
    sample, _, _ = expression.bind(initial, {})
    return sample(fraction)


async def test_random_sequence_is_per_run_and_replayable_across_refills(hass):
    runtime = Runtime(hass)
    source = """
    import {animation, hold} from "lightflow/v1"
    const first = Math.random()
    animation({ id: "random", name: "Random", *run({log}) {
        log(first, Math.random())
        yield hold(2)
        log(Math.random(), Math.random())
    }})
    """
    args = {"source": source, "animation": "random", "members": 1}
    _, original, _ = await runtime.request("first", until=2_000_000, **args)
    _, other, _ = await runtime.request("second", until=2_000_000, **args)
    assert original != other
    _, start, _ = await runtime.request("replay", seed="first", until=0, **args)
    _, end, _ = await runtime.request("replay", until=2_000_000)
    assert start + end == original
    assert len(set(" ".join(line for _, line in original).split())) == 4


async def test_worker_isolation_and_buffer_boundaries(hass):
    runtime = Runtime(hass)
    source = OCEAN.read_text()
    args = {"source": source, "animation": "wave", "members": 3}
    whole, _, _ = await runtime.request("a", until=15000000, **args)
    assert [row[:2] for row in whole[:4]] == [
        [0, -1],
        [2000000, 0],
        [2500000, 1],
        [3000000, 2],
    ]
    part, _, _ = await runtime.request("b", until=2500000, **args)
    for program in [
        source.replace("lightflow/v1", "node:fs"),
        source.replace("lightflow/v1", "./local.js"),
        "while (true) {}",
        source.replace("yield hold(index * 0.5)", "while(true) yield hold(0)"),
    ]:
        with pytest.raises(HomeAssistantError):
            await runtime.request(
                "bad", source=program, animation="wave", members=3, until=15000000
            )
    rest, _, _ = await runtime.request("b", until=15000000)
    assert part + rest == whole
    assert runtime.process.returncode is None


async def test_spectrum_combines_unequal_fades_and_restores_phase(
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

    # Each native transition ends at the earlier brightness or hue deadline.
    targets = {
        0: (54, 3, 0.5),
        0.5: (153, 120, 19.5),
        20: (204, 180, 10),
        30: (153, 240, 10),
        40: (51, 0, 20),
        60: (153, 120, 20),
    }
    for elapsed in (0, 0.5, *range(5, 121, 5)):
        await asyncio.sleep(0)
        await hass.async_block_till_done()
        target = targets.get(elapsed if elapsed <= 60 else elapsed - 60)
        if target:
            brightness, hue, duration = target
            assert bulb.calls == [
                (
                    "turn_on",
                    {
                        "brightness": brightness,
                        "hs_color": (hue, 90),
                        "transition": duration,
                    },
                )
            ]
            bulb.calls.clear()
        else:
            assert not bulb.calls

    await hass.config_entries.async_unload(entry)
    elapsed = 36627  # More than ten hours later, 27 seconds into the cycle.
    await hass.config_entries.async_setup(entry)
    await hass.async_block_till_done()
    state = hass.states.get("light.study")
    assert state.attributes["brightness"] == 189
    assert state.attributes["hs_color"] == (162, 90)


async def test_bundled_animation_can_finish_after_a_long_wait(
    hass, add_bulb, add_lamp, tmp_path, monkeypatch
):
    bulb = await add_bulb("light.desk", brightness=100)
    await add_lamp(bulb, circadian=False, dim_to_warm=False)
    path = tmp_path / "presets.ts"
    monkeypatch.setattr(playback, "PRESETS", path)
    path.write_text("""
    import {animation, fade, hold} from "lightflow/v1"
    animation({ id: "breathe", name: "One shot", *run() {
        yield {brightness: 20}
        yield hold(125)
        yield fade({brightness: 90}, 5)
    }})
    """)
    start = hass.loop.time()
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
        assert bulb.brightness == (51 if elapsed < 125 else 230)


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

    await action("animate", collection="ocean", animation="tide", speed=2)
    assert bulb.brightness == 204
    assert bulb.calls[-1][1]["transition"] == 1.5
    await advance(1.5)
    assert bulb.brightness == 51
    assert bulb.calls[-1][1]["transition"] == 2.5
    await advance(5)
    assert bulb.brightness == 204
    await advance(10)
    await advance(11.5)
    assert bulb.brightness == 51
    await action("release")
    bulb.calls.clear()
    await advance(20)
    assert not bulb.calls
    (directory / "ocean.ts").write_text("""
    import {animation, fade, hold, hs, kelvin, light, mix} from 'lightflow/v1'
    animation({id:'white', name:'White', *run() {
        yield {brightness:50, color:hs(240)}
        yield hold(1)
        yield fade({color:kelvin(3000)}, 4)
    }})
    animation({id:'warm', name:'Warm', *run() {
        yield mix(hold(1), {brightness:100, color:kelvin(6000)}, 0.5)
        yield light({brightness:[hold(2), 100], color:fade(kelvin(2000), 10)})
    }})
    """)
    await action("animate", collection="ocean", animation="white")
    await advance(21)
    assert bulb.calls[-1][1]["color_temp_kelvin"] == 3000
    assert bulb.calls[-1][1]["transition"] == 4
    await advance(25)
    # Take over both channels from the outgoing scene.
    await action("animate", collection="ocean", animation="warm")
    assert (bulb.brightness, bulb.color_temp_kelvin) == (191, 4000)
    await action("request", key="motion", brightness_pct=80)
    await advance(26)
    assert bulb.calls[-1][1]["transition"] == 10
    bulb.calls.clear()
    await advance(28)
    assert not bulb.calls  # The masked brightness jump leaves the color fade alone.


async def test_notification_rejoins_script_in_phase(
    hass, add_bulb, add_lamp, tmp_path, monkeypatch
):
    bulb = await add_bulb("light.desk", modes={ColorMode.COLOR_TEMP}, brightness=102)
    await add_lamp(bulb, circadian=False, dim_to_warm=False)
    directory = tmp_path / "lightflow"
    directory.mkdir()
    (directory / "custom.ts").write_text("""
    import {animation, fade, hold, kelvin, light} from 'lightflow/v1'
    animation({ id: 'sun', name: 'Sun', *run() {
        yield {color:kelvin(2000)}
        yield hold(1)
        yield light({
            color: fade(kelvin(6000), 10),
            brightness: fade(100, 20)
        })
    }})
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
        },
        blocking=True,
    )
    assert bulb.color_temp_kelvin == 2000
    await advance(1)
    assert bulb.brightness == 178
    assert bulb.calls[-1][1]["transition"] == 10
    await advance(3.5)
    await hass.services.async_call(
        "lightflow",
        "play",
        {"entity_id": "light.study", "key": "bell", "preset": "warm_double_pulse"},
        blocking=True,
    )
    assert bulb.color_temp_kelvin == 2700
    await advance(5.5)
    # At t=6 the original fade is half way between 500 and 167 mired.
    assert bulb.color_temp_kelvin == 3000
    assert bulb.brightness == 140
    assert bulb.calls[-1][1]["transition"] == 0.5
    await advance(6)
    assert bulb.color_temp_kelvin == 6000
    assert bulb.calls[-1][1]["transition"] == 5
    await advance(11)
    assert bulb.brightness == 255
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
    import {animation, fade, hold, distribute} from 'lightflow/v1'
    animation({ id: 'wave', name: 'Wave', *run() {
        yield distribute(i => i === 1 ? fade({brightness:80}, 1) : hold(0))
    }})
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
        },
        blocking=True,
    )
    assert not first.is_on
    assert second.brightness == 204


async def test_animation_starts_from_shared_composite_level(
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
        fid, {"name": "Room", "members": members, "customize": True}
    )
    for member, limits in zip(members, [{"end": 50}, {"start": 50}], strict=True):
        await sub.async_configure(fid, {"member": member})
        await sub.async_configure(fid, limits)
    await sub.async_configure(fid, {"member": "save"})
    await hass.async_block_till_done()
    directory = tmp_path / "lightflow"
    directory.mkdir()
    (directory / "rise.ts").write_text("""
    import {animation, fade, hold} from 'lightflow/v1'
    for (const delay of [0,5]) {
        animation({ id: "rise"+delay, name: "Rise", *run() {
            yield hold(delay)
            yield fade({brightness:100}, 10)
        }})
    }
    """)
    await hass.data[LIBRARY].scan()
    await hass.async_block_till_done()
    assert "rise/rise5" in hass.states.get("light.room").attributes["effect_list"]
    now = round(hass.loop.time())
    monkeypatch.setattr(hass.loop, "time", lambda: now)

    async def rise(delay):
        await hass.services.async_call(
            "light",
            "turn_on",
            {"entity_id": "light.room", "effect": f"rise/rise{delay}"},
            blocking=True,
        )
        if delay:
            assert first.is_on and not second.is_on
        await advance(delay)
        assert first.brightness == second.brightness == 255
        assert second.calls[-1][1]["transition"] == 10

    async def advance(seconds):
        nonlocal now
        now += seconds
        await asyncio.sleep(0)
        await hass.async_block_till_done()

    await rise(0)
    await advance(10)
    # While the replacement waits, both lamps return to their base levels
    # (one on and one off), so the second fade also starts at 50%.
    await rise(5)

    # Built-ins use each wrapper's own brightness before and after reload.
    monkeypatch.setattr(playback, "time", lambda: 1000000)
    await hass.services.async_call(
        "lightflow",
        "play",
        {"entity_id": "light.room", "key": "demo", "preset": "breathe"},
        blocking=True,
    )
    assert first.brightness == second.brightness == 54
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
    assert first.brightness == second.brightness == 54
    first_state = hass.states.get("light.first_lightflow")
    second_state = hass.states.get("light.second_lightflow")
    assert first_state.context.id == second_state.context.id


async def test_effect_picker_discovers_and_refreshes_collections(
    hass, add_bulb, add_lamp, tmp_path
):
    directory = tmp_path / "lightflow"
    directory.mkdir()
    (directory / "broken.ts").write_text("throw Error('broken')")
    path = directory / "ocean.ts"
    path.write_text(OCEAN.read_text())
    bulb = await add_bulb("light.desk", brightness=128)
    await add_lamp(bulb)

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
        assert hass.states.get("light.study").attributes["effect"] == effect

    await select("ocean/tide")
    assert bulb.brightness == 204
    await select("off")
    await select("spectrum")
    path.unlink()
    (directory / "new.ts").write_text(OCEAN.read_text())
    await hass.data[LIBRARY].scan()
    assert effects() == ["off", "breathe", "spectrum", "new/tide", "new/wave"]


async def test_nested_mix_holds_and_returns(hass):
    runtime = Runtime(hass)
    source = """
    import {animation, light, mix, fade, hold, clamp, kelvin} from 'lightflow/v1'
    function* short() {
        yield 20
        yield fade(80, 2)
    }
    function* long() {
        yield 20
        yield fade(40, 4)
    }
    animation({ id: "example", name: "Example", *run({now, log}) {
        yield light({
            brightness: clamp(mix(short, long, 0.5), 10, 58),
            color: mix(kelvin(2000), kelvin(6000), fade(1, 2))
        })
        log("joined")
        yield hold(1)
        yield {brightness: 70}
    }})
    """
    kwargs = {"source": source, "animation": "example", "members": 1}
    first = await runtime.request("mix", until=1_000_000, **kwargs)
    rest = await runtime.request("mix", until=5_000_000)
    assert not first[2] and rest[2]
    assert rest[1] == [[4, "joined"]]
    cues, _ = decode(first, 1, -1, 1_000_000, 1)
    later, _ = decode(rest, 1, 1_000_000, 5_000_000, 1)
    assert [cue.time for cue in cues + later] == [0, 0, 2, 5]
    assert evaluate(cues[0].level, 0, 0) == 0.2
    assert evaluate(cues[0].level, 0, 1) == 0.55
    assert evaluate(cues[1].color, 3000, 0.5) == 3000
    assert evaluate(later[0].level, 0, 0.5) == 0.575
    assert evaluate(later[0].level, 0, 1) == 0.58
    assert later[1].level == 0.7


async def test_nested_flashes_restore_the_source_while_color_continues(hass):
    runtime = Runtime(hass)
    source = """
    import {animation, light, mix, fade, hold, repeat, kelvin} from 'lightflow/v1'
    const flash = mix(hold(2), 100, [1, hold(2), 0])
    animation({ id: "flash", name: "Flash", run: () => mix(
        light({
            brightness: repeat([flash, hold(1)], 3),
            color: [kelvin(2000), fade(kelvin(6000), 9)]
        }),
        {color: kelvin(3000)}, 0.5
    ) })
    """
    batch = await runtime.request(
        "flash", source=source, animation="flash", members=1, until=9_000_000
    )
    cues, done = decode(batch, 1, -1, 9_000_000, 1)
    assert done
    assert [(cue.time, evaluate(cue.level, 0.2, 0)) for cue in cues] == [
        (0, 0.6),
        (2, 0.2),
        (3, 0.6),
        (5, 0.2),
        (6, 0.6),
        (8, 0.2),
    ]
    assert all(cue.time + cue.duration == 9 for cue in cues)
    assert evaluate(cues[0].color, 2000, 1) == 4000
    assert all(cue.color is None for cue in cues[1:])


async def test_sparkle_only_interrupts_chosen_lamp(hass):
    runtime = Runtime(hass)
    source = OCEAN.with_name("sparkle.ts").read_text()
    # Pick the second of three lamps and start the first flare at 5s.
    source = source.replace("Math.random()", "0.5")
    batch = await runtime.request(
        "sparkle", source=source, animation="sparkle", members=3, until=10_000_000
    )
    cues, done = decode(batch, 3, -1, 10_000_000, 1)
    assert not done
    assert [(cue.member, cue.time, cue.duration) for cue in cues] == [
        (0, 0, 30),
        (1, 0, 30),
        (2, 0, 30),
        (1, 5, 0.2),
        (1, 5.2, 0.8),
        (1, 6, 24),
    ]
    assert evaluate(cues[3].level, 0, 1) == 1
    assert evaluate(cues[4].level, 0, 1) == pytest.approx(0.28)
    assert evaluate(cues[5].level, 0, 0) == pytest.approx(0.28)
    assert evaluate(cues[5].level, 0, 1) == 0.6


async def test_mixed_fade_keeps_its_source_and_final_target(
    hass, add_bulb, add_lamp, tmp_path, monkeypatch
):
    bulb = await add_bulb("light.desk", brightness=51)
    color = await add_bulb("light.color", modes={ColorMode.HS}, brightness=51)
    await add_lamp(bulb, color, circadian=False, dim_to_warm=False, fade_limit=15)
    directory = tmp_path / "lightflow"
    directory.mkdir()
    (directory / "demo.ts").write_text("""
    import {animation, light, mix, fade, hold, hs} from "lightflow/v1"
    function* flare() {
        yield 0
        yield hold(5)
        yield fade(1, 0.2)
        yield fade(0, 0.8)
    }
    animation({ id: "demo", name: "Demo", *run() {
        const background = light({
            brightness: fade(60, 30),
            color: [hold(2), hs(120), fade(hs(240), 1)]
        })
        yield mix(background, {brightness: 100}, flare)
    }})
    """)
    start = hass.loop.time()
    elapsed = 0
    monkeypatch.setattr(hass.loop, "time", lambda: start + elapsed)
    await hass.services.async_call(
        "lightflow",
        "animate",
        {
            "entity_id": "light.study",
            "key": "spark",
            "collection": "demo",
            "animation": "demo",
        },
        blocking=True,
    )
    for elapsed, level, duration in [
        (0, 102, 15),
        (2, None, 0),
        (2.05, None, 0.95),
        (3, None, 12),
        (5, 255, 0.2),
        (5.2, 71, 0.8),
        (6, 122, 15),
        (21, 153, 9),
    ]:
        await asyncio.sleep(0)
        await hass.async_block_till_done()
        if level is None:
            # The color jump and its follow-up leave the dimmer's deadline alone.
            assert not bulb.calls
            assert color.calls[-1][1]["transition"] == pytest.approx(duration)
            assert color.calls[-1][1]["hs_color"] == (120 if elapsed == 2 else 240, 100)
            continue
        assert len(bulb.calls) == 1
        data = bulb.calls.pop()[1]
        assert data["brightness"] == level
        assert data["transition"] == pytest.approx(duration)
    for elapsed in range(25, 61, 5):
        await asyncio.sleep(0)
        await hass.async_block_till_done()
    assert bulb.brightness == 153
    assert not bulb.calls


def test_command_budget_and_expression_validation():
    # A moving background and weight produce a quadratic. A short ramp has
    # room for only one command, even when its midpoint error is large.
    def plan(us, expr=None):
        if expr is None:
            expr = ["mix", ["fade", 0, us, 0, 100], 100, ["fade", 0, us, 0, 1]]
        cues, _ = decode([[[0, -1, expr, None, us / 1e6]], [], False], 1, -1, 0, 1)
        sample, _, crossings = cues[0].level.bind(0, {})
        return list(transitions(sample, cues[0].duration, False, crossings))

    assert plan(100_000) == [(0, 1, 0.1)]
    long = plan(10_000_000)
    assert len(long) == 8
    assert long[3] == (3.75, 0.75, 1.25)
    # The middle ramp sets a peak before the first quarter, then loses again.
    us = 30_000_000
    peak = [
        "min",
        ["fade", 0, us, 60, 100],
        ["fade", 0, us, 79, 1],
        ["fade", 0, us, 100, 0],
    ]
    pulse = plan(us, ["max", 60, peak])
    assert max(level for _, level, _ in pulse) == pytest.approx(0.6 + 0.4 * 19 / 118)
    for invalid in [["mix", 1, 2], ["fade", 0, 0, 0, 1], ["min"] + [1] * 130]:
        with pytest.raises(ValueError):
            decode([[[0, -1, invalid, None, 1]], [], False], 1, -1, 0, 1)


async def test_whole_light_mix_samples_each_lamps_own_source(hass):
    runtime = Runtime(hass)
    source = """
    import {animation, light, mix, fade, kelvin} from 'lightflow/v1'
    animation({ id: "wash", name: "Wash", *run() {
        yield mix(
            light({ brightness: fade(80, 4), color: fade(kelvin(6000), 2) }),
            { brightness: 100, color: kelvin(3000) },
            0.5
        )
    }})
    """
    batch = await runtime.request(
        "wash", source=source, animation="wash", members=2, until=4_000_000
    )
    cues, done = decode(batch, 2, -1, 4_000_000, 2)
    assert done
    brightness, color = cues
    assert [(cue.member, cue.time, cue.duration) for cue in cues] == [
        (-1, 0, 2),
        (-1, 0, 1),
    ]
    assert brightness.color is None and color.level is None
    assert evaluate(brightness.level, 0.2, 0.5) == 0.75
    assert evaluate(brightness.level, 0.6, 0.5) == 0.85
    assert evaluate(brightness.level, 0.2, 1) == 0.9
    assert evaluate(color.color, 2000, 0) == 2400
    assert evaluate(color.color, 6000, 0) == 4000
    assert evaluate(color.color, 2000, 1) == 4000


async def test_factories_replay_on_a_shared_virtual_clock(hass):
    runtime = Runtime(hass)
    source = """
    import {animation, distribute, hold, now, repeat} from "lightflow/v1"
    animation({ id: "clock", name: "Clock", run({now: clock, log}) {
        function* pulse() {
            const start = now()
            yield {brightness: start}
            yield hold(0.5)
            log(start, now(), clock())
        }
        const twice = repeat([pulse, hold(0.5)], 2)
        return [
            repeat(pulse, 0),
            distribute(index => [hold(index * 0.25), twice]),
            {brightness: 90},
        ]
    }})
    """
    first = await runtime.request(
        "clock", source=source, animation="clock", members=2, elapsed=7, until=600_000
    )
    second = await runtime.request("clock", until=2_250_000)
    assert not first[2] and second[2]
    assert [row[:3] for row in first[0] + second[0]] == [
        [0, 0, 7],
        [250_000, 1, 7.25],
        [1_000_000, 0, 8],
        [1_250_000, 1, 8.25],
        [2_250_000, -1, 90],
    ]
    assert first[1] + second[1] == [
        [7.5, "7 7.5 7.5"],
        [7.75, "7.25 7.75 7.75"],
        [8.5, "8 8.5 8.5"],
        [8.75, "8.25 8.75 8.75"],
    ]


async def test_repeat_rejects_invalid_inputs(hass):
    runtime = Runtime(hass)
    for item, message in [
        ("repeat(pulse())", "generator function"),
        ("repeat(() => shared, 2)", "fresh generator"),
        ("repeat(pulse, -1)", "repeat count"),
        ("repeat(pulse, 1.5)", "repeat count"),
        ("repeat(hold(0))", "advance virtual time"),
    ]:
        source = """
        import {animation, hold, repeat} from "lightflow/v1"
        function* pulse() { yield hold(1) }
        const shared = pulse()
        animation({ id: "bad", name: "Bad", run: () => ITEM })
        """.replace("ITEM", item)
        with pytest.raises(HomeAssistantError, match=message):
            await runtime.request(
                "bad", source=source, animation="bad", members=1, until=1_000_000
            )


async def test_nested_mix_settles_and_reuses_only_live_values(hass):
    runtime = Runtime(hass)
    source = """
    import {animation, light, mix, fade, hold, repeat, clamp, kelvin, max} from 'lightflow/v1'
    const background = mix(hold(3), 80, 0.5)
    const flash = [0, hold(1), 1, hold(1), 0, hold(1)]
    animation({ id: "flash", name: "Flash", run: () => light({
        brightness: max(mix(background, 100, flash), 10)
    }) })
    animation({ id: "drift", name: "Drift", run: () => light({
        brightness: clamp(repeat(mix(hold(1), 80, fade(0.5, 1))), 10, 90),
        color: mix(repeat(mix(hold(1), kelvin(6000), fade(0.5, 1))), kelvin(3000), 0)
    }) })
    animation({ id: "weight", name: "Weight", run: () => light({
        brightness: mix(fade(60, 30), 100, mix([fade(1,1), fade(0,1)], 0, 0.5)),
        color: mix(kelvin(2000), kelvin(6000), repeat(mix(mix(hold(1), 1, 0.5), 1, 0.5), 3))
    }) })
    """
    args = {"source": source, "members": 1}
    batch = await runtime.request("flash", animation="flash", until=3_000_000, **args)
    cues, _ = decode(batch, 1, -1, 3_000_000, 1)
    saved, samples = {}, []
    current = 0.2
    for cue in cues:
        source_level = 0.2 if cue.level.seed is not None else current
        sample, saved, _ = cue.level.bind(source_level, saved)
        current = sample(0)
        samples.append(current)
    assert samples == [0.5, 1, 0.5]

    batch = await runtime.request("weight", animation="weight", until=2_000_000, **args)
    cues, _ = decode(batch, 1, -1, 2_000_000, 1)
    last = next(cue for cue in reversed(cues) if cue.level is not None)
    assert last.duration == 28
    assert evaluate(last.level, 0.3, 0) == pytest.approx(0.32)
    assert [evaluate(c.color, 2000, 0) for c in cues if c.color is not None] == [
        4000,
        5333,
        5818,
    ]

    previous = -1
    args["animation"] = "drift"
    levels, colors = {}, {}
    brightness, kelvin = 0.2, 2000
    for end in (10_000_000, 20_000_000, 30_000_000):
        batch = await runtime.request("drift", until=end, **args)
        cues, done = decode(batch, 1, previous, end, 1)
        assert not done
        previous = end
        args = {}
        for cue in cues:
            if cue.level is not None:
                sample, levels, _ = cue.level.bind(0.2, levels)
                assert sample(0) == pytest.approx(brightness)
                brightness = (brightness + 0.8) / 2
                assert sample(1) == pytest.approx(brightness)
            else:
                sample, colors, _ = cue.color.bind(2000, colors)
                assert sample(0) == kelvin
                kelvin = round(2 / (1 / kelvin + 1 / 6000))
                assert sample(1) == kelvin
            assert len(levels) <= 2 and len(colors) <= 2
    assert brightness == pytest.approx(0.8)
    assert kelvin == pytest.approx(6000, abs=1)


async def test_composed_holds_preserve_native_transitions(hass):
    runtime = Runtime(hass)
    source = """
    import {animation, light, distribute, mix, fade, hold, repeat, max, hs} from 'lightflow/v1'
    const bg = [20, fade(60, 30)]
    const idle = repeat(hold(1), 30)
    const inner = mix(light({brightness: 10, color: [hold(2), hs(120)]}), {brightness: 30}, 0.5)
    animation({ id: "holds", name: "Holds", run: () => distribute(i => [
        mix(light({brightness: bg, color: hs(30)}), {brightness:100, color:hs(40)}, idle),
        light({brightness: max(bg, mix(0, 100, idle))}),
        light({brightness: mix(bg, 100, repeat([0.2, hold(1)], 30))}),
        light({brightness: mix(20, 100, idle)}),
        mix(inner, {brightness: 100}, fade(1, 30)),
    ][i]) })
    """
    batch = await runtime.request(
        "holds", source=source, animation="holds", members=5, until=30_000_000
    )
    cues, done = decode(batch, 5, -1, 30_000_000, 1)
    assert done
    assert [(cue.member, cue.time) for cue in cues[:-1]] == [(i, 0) for i in range(5)]
    assert [cue.duration for cue in cues[:3]] == [30, 30, 30]
    # Finishing the inner mix on a color jump must leave brightness running.
    jump = cues[-1]
    assert (jump.member, jump.time, jump.level) == (4, 2, None)


async def test_interrupting_a_curve_cancels_pending_pieces(
    hass, add_bulb, add_lamp, tmp_path, monkeypatch
):
    bulb = await add_bulb("light.desk", modes={ColorMode.HS}, brightness=51)
    await add_lamp(bulb, circadian=False, dim_to_warm=False)
    directory = tmp_path / "lightflow"
    directory.mkdir()
    (directory / "demo.ts").write_text("""
    import {animation, light, mix, fade, hold, hs} from "lightflow/v1"
    animation({ id: "demo", name: "Demo", run: () => light({
        brightness: mix([-20, fade(140, 30)], 100, [0, hold(5), 1, hold(10), 0]),
        color: mix([hs(0), fade(hs(240),30)], hs(120), [0,hold(5.3),fade(1,0.2),fade(0,0.8)])
    }) })
    """)
    start = hass.loop.time()
    elapsed = 0
    monkeypatch.setattr(hass.loop, "time", lambda: start + elapsed)
    await hass.services.async_call(
        "lightflow",
        "animate",
        {
            "entity_id": "light.study",
            "key": "overlay",
            "collection": "demo",
            "animation": "demo",
        },
        blocking=True,
    )
    for elapsed in (3.75, 5, 5.3, 5.5, 6.3, 7.5, 10):
        bulb.calls.clear()
        await asyncio.sleep(0)
        await hass.async_block_till_done()
        if elapsed >= 5:
            assert bulb.brightness == 255
        if elapsed == 5.3:
            assert bulb.calls[-1][1]["transition"] == pytest.approx(0.2)
        if elapsed == 7.5:
            assert not bulb.calls

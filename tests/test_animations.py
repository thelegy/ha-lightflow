"""Run real TypeScript collections through the isolated Wasm worker and HA."""

import asyncio
from pathlib import Path

import pytest
from homeassistant.components.light import ColorMode, LightEntityFeature
from homeassistant.exceptions import HomeAssistantError

from custom_components.lightflow.animations import playback
from custom_components.lightflow.animations.library import LIBRARY
from custom_components.lightflow.animations.runtime import Runtime
from custom_components.lightflow.runtime import ENGINE

OCEAN = Path(__file__).parents[1] / "animations/ocean.ts"


async def test_worker_isolation_and_buffer_boundaries(hass, add_bulb, add_lamp):
    bulb = await add_bulb("light.desk")
    await add_lamp(bulb)
    runtime = hass.data[LIBRARY].runtime
    vm = hass.data[ENGINE]._vm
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
        source.replace("await wait(index * 0.5)", "while(true) await wait(0)"),
        "const x: =" + source,
        "throw Error('error');" + source,
        "new ArrayBuffer(100000000);" + source,
        "globalThis.lightflow.processBatch('[]');" + source,
    ]:
        with pytest.raises(HomeAssistantError):
            await runtime.request(
                "bad", source=program, animation="wave", members=3, until=15000000
            )
    rest, _, _ = await runtime.request("b", until=15000000)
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
    import {animation} from "lightflow/v1"
    animation({ id: "breathe", name: "One shot", async run({light, wait}) {
        await light.fade({brightness: 20})
        await wait(125)
        await light.fade({brightness: 90}, 5)
    }})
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
    import {animation, hs, kelvin} from 'lightflow/v1'
    animation({id:'white', name:'White', async run({light,wait}) {
        await light.fade({color:hs(240)})
        await wait(1)
        await light.fade({color:kelvin(3000)}, 4)
    }})
    """)
    await action("animate", collection="ocean", animation="white")
    await advance(21)
    assert bulb.calls[-1][1]["color_temp_kelvin"] == 3000
    assert bulb.calls[-1][1]["transition"] == 4


async def test_notification_rejoins_script_in_phase(
    hass, add_bulb, add_lamp, tmp_path, monkeypatch
):
    bulb = await add_bulb("light.desk", modes={ColorMode.COLOR_TEMP}, brightness=102)
    await add_lamp(bulb, circadian=False, dim_to_warm=False)
    directory = tmp_path / "lightflow"
    directory.mkdir()
    (directory / "custom.ts").write_text("""
    import {animation, kelvin} from 'lightflow/v1'
    animation({ id: 'sun', name: 'Sun', async run({light,wait}) {
        await light.fade({color:kelvin(2000)})
        await wait(1)
        await Promise.all([
            light.fade({color:kelvin(6000)}, 10),
            light.fade({brightness:100}, 20)
        ])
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
    import {animation} from 'lightflow/v1'
    animation({ id: 'wave', name: 'Wave', async run({light}) {
        await light.members[1].fade({brightness:80}, 1)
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
    import {animation} from 'lightflow/v1'
    for (const delay of [0,5]) {
        animation({ id: "rise"+delay, name: "Rise", async run({light, wait}) {
            await wait(delay)
            await light.fade({brightness:100}, 10)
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

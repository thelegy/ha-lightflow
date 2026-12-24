"""Run real TypeScript collections through the isolated Wasm worker and HA."""

import asyncio
from pathlib import Path

import pytest
from homeassistant.components.light import ColorMode
from homeassistant.exceptions import HomeAssistantError

from custom_components.lightflow.animations.library import LIBRARY
from custom_components.lightflow.animations.runtime import Runtime

OCEAN = Path(__file__).parents[1] / "animations/ocean.ts"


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
        source.replace("await wait(index * 0.5)", "while(true) await wait(0)"),
    ]:
        with pytest.raises(HomeAssistantError):
            await runtime.request(
                "bad", source=program, animation="wave", members=3, until=15000000
            )
    rest, _, _ = await runtime.request("b", until=15000000)
    assert part + rest == whole
    assert runtime.process.returncode is None


async def test_playback(hass, add_bulb, add_lamp, tmp_path, monkeypatch):
    bulb = await add_bulb(
        "light.desk", modes={ColorMode.COLOR_TEMP, ColorMode.HS}, brightness=51
    )
    await add_lamp(bulb, circadian=False, dim_to_warm=False)
    directory = tmp_path / "lightflow"
    directory.mkdir()
    (directory / "ocean.ts").write_text(OCEAN.read_text())
    elapsed = 0
    start = hass.loop.time()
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
    start = hass.loop.time()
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
    members = [first.entity_id, second.entity_id]
    flow = hass.config_entries.flow
    form = await flow.async_init("lightflow", context={"source": "user"})
    result = await flow.async_configure(
        form["flow_id"], {"members": members, "take_over_ids": False}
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
    now = hass.loop.time()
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

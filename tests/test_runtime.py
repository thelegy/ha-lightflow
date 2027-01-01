"""HA behavior at the boundary with the packaged engine."""

import asyncio
import json
import threading
from unittest.mock import AsyncMock, Mock

import pytest
from homeassistant.components.light import ColorMode
from homeassistant.exceptions import HomeAssistantError

from custom_components.lightflow import controller
from custom_components.lightflow.animations import playback
from custom_components.lightflow.diagnostics import async_get_config_entry_diagnostics
from custom_components.lightflow.runtime import ENGINE


async def call(hass, service="light.turn_on", target="light.study", **data):
    await hass.services.async_call(
        *service.split("."), {**data, "entity_id": target}, blocking=True
    )


@pytest.fixture
async def study(hass, add_bulb, add_lamp):
    bulb = await add_bulb("light.desk")
    entry = hass.config_entries.async_get_entry(await add_lamp(bulb))
    return bulb, entry


async def test_retry_only_failed_members_and_redact_diagnostics(
    hass, add_bulb, add_lamp, monkeypatch
):
    a = await add_bulb("light.private_desk")
    b = await add_bulb("light.private_shelf")
    entry = hass.config_entries.async_get_entry(await add_lamp(a, b, join_time=0))
    lease = {"key": 'private "lease"', "brightness_pct": 60, "ttl": 30}
    with monkeypatch.context() as patch:
        offline = AsyncMock(side_effect=HomeAssistantError("offline"))
        patch.setattr(b, "async_turn_on", offline)
        await call(hass, "lightflow.request", **lease)
    assert a.brightness == 153 and not b.is_on
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert [m["command_failed"] for m in diagnostics["members"]] == [False, True]
    assert 0 < diagnostics["next_wake_seconds"] <= 30
    assert diagnostics["requests"][-1]["owns_level"]
    assert "private" not in json.dumps([diagnostics, entry.runtime_data.stored])
    assert "light.private" not in json.dumps(entry.runtime_data.state)

    await call(hass, "lightflow.request", **lease)
    assert b.brightness == 153 and len(a.calls) == 1
    assert not entry.runtime_data.faults


async def test_cancelled_plan_and_vm_loss_preserve_last_commit(
    hass, study, monkeypatch
):
    bulb, entry = study
    lamp = entry.runtime_data
    await call(hass, brightness=100, transition=30)
    await hass.async_block_till_done()
    vm, state, alarm = lamp.engine._vm, lamp.state, lamp._timer
    controls = lamp.controls
    invoke = vm.invoke

    def cancel_during_plan(data):
        assert threading.get_ident() != hass.loop_thread_id
        hass.loop.call_soon_threadsafe(task.cancel)
        return invoke(data)

    monkeypatch.setattr(vm, "invoke", cancel_during_plan)
    task = asyncio.create_task(lamp.async_update({"type": "manual", "level": 0}))
    with pytest.raises(asyncio.CancelledError):
        await task
    await hass.async_block_till_done()
    assert lamp.state is state and lamp._timer is alarm and lamp.engine._vm is vm

    monkeypatch.setattr(vm, "invoke", Mock(side_effect=RuntimeError("store lost")))
    with pytest.raises(HomeAssistantError, match="engine failed"):
        await call(hass, brightness=190)
    assert lamp.state is state and lamp._timer is alarm and len(bulb.calls) == 1
    assert lamp.controls is controls
    await call(hass, brightness=100, transition=0)
    assert lamp.engine._vm is not vm and alarm.cancelled()
    assert bulb.calls[-1] == ("turn_on", {"brightness": 100, "transition": 0})
    await hass.config_entries.async_unload(entry.entry_id)
    assert lamp.engine._vm is None


@pytest.mark.parametrize("runaway", ["while (true) {}", "new ArrayBuffer(100000000)"])
async def test_engine_bounds_collection_code_and_recovers(hass, study, runaway):
    bulb, entry = study
    engine = hass.data[ENGINE]
    await call(hass, brightness=120, transition=0)
    await call(hass, effect="breathe")
    vm = engine._vm

    async def discover(source):
        await engine.request({"type": "discover", "source": source, "label": "test.ts"})

    with pytest.raises(HomeAssistantError, match="broken"):
        await discover("throw Error('broken')")
    assert engine._vm is vm and entry.runtime_data.playback

    with pytest.raises(HomeAssistantError, match="engine failed"):
        await discover(runaway)
    await hass.async_block_till_done()
    assert hass.states.get("light.study").attributes["effect"] == "off"
    assert bulb.brightness == 120 and engine._vm is not vm
    await call(hass, brightness=180, transition=0)
    assert bulb.brightness == 180
    await hass.async_stop()
    assert engine._vm is None


async def test_cancelled_write_is_retried(hass, study, monkeypatch):
    bulb, entry = study
    lamp = entry.runtime_data
    with monkeypatch.context() as patch:
        patch.setattr(lamp, "send", AsyncMock(side_effect=asyncio.CancelledError))
        with pytest.raises(asyncio.CancelledError):
            await lamp.async_update({"type": "manual", "level": 1, "transition": 0})
    await call(hass, brightness=255, transition=0)
    assert bulb.brightness == 255 and not lamp.faults


async def test_queued_lease_expires_and_unload_drains_writes(hass, study, monkeypatch):
    _, entry = study
    lamp = entry.runtime_data
    now = round(hass.loop.time())
    monkeypatch.setattr(hass.loop, "time", lambda: now)
    busy, finish = asyncio.Event(), asyncio.Event()
    calls = []

    async def send(member, brightness, *args):
        calls.append(brightness)
        busy.set()
        await finish.wait()

    monkeypatch.setattr(lamp, "send", send)
    first = asyncio.create_task(
        call(hass, "lightflow.request", key="pir", ttl=10, brightness_pct=40)
    )
    await busy.wait()
    short = asyncio.create_task(
        call(hass, "lightflow.request", key="short", ttl=1, brightness_pct=100)
    )
    await asyncio.sleep(0)
    now += 3
    finish.set()
    await asyncio.gather(first, short)
    assert calls == [102] and lamp._timer.when() == now + 7

    busy.clear()
    finish.clear()
    edit = asyncio.create_task(call(hass, brightness=150, transition=10))
    await busy.wait()
    alarm = lamp._timer
    unload = asyncio.create_task(hass.config_entries.async_unload(entry.entry_id))
    await asyncio.sleep(0)
    assert not unload.done()
    finish.set()
    await asyncio.gather(unload, edit)
    assert alarm.cancelled() and lamp._timer is None and calls == [102, 150]


async def test_manual_edit_cancels_pending_effect(hass, study, monkeypatch):
    bulb, entry = study
    engine = hass.data[ENGINE]
    request = engine.request

    async def interrupt(job, forecast=None):
        result = await request(job, forecast)
        if job.get("event", {}).get("type") == "scene":
            hass.async_create_task(call(hass, brightness=120, transition=0))
            await asyncio.sleep(0)
        return result

    monkeypatch.setattr(engine, "request", interrupt)
    await call(hass, effect="breathe")
    await hass.async_block_till_done()
    assert bulb.calls == [("turn_on", {"brightness": 120, "transition": 0})]
    assert entry.runtime_data.playback is None


async def test_planning_latency_counts_toward_leases_and_fades(
    hass, study, monkeypatch
):
    bulb, _ = study
    now = round(hass.loop.time())
    monkeypatch.setattr(hass.loop, "time", lambda: now)
    await call(hass, "lightflow.request", key="pir", ttl=30, brightness_pct=40)
    await hass.async_block_till_done()
    engine = hass.data[ENGINE]
    request = engine.request

    async def slow(job, forecast):
        nonlocal now
        result = await request(job, forecast)
        if job["event"]["type"] in ("request", "manual"):
            now += 1
        return result

    monkeypatch.setattr(engine, "request", slow)
    await call(hass, "lightflow.request", key="short", ttl=0.5, brightness_pct=100)
    assert len(bulb.calls) == 1 and bulb.brightness == 102
    await call(hass, brightness=170, transition=4)
    assert bulb.calls[-1][1]["transition"] == 3
    await call(hass, brightness=150, transition=0.5)
    assert bulb.calls[-1] == ("turn_on", {"brightness": 150, "transition": 0})


@pytest.mark.parametrize("failure", [ValueError("unavailable"), float("nan")])
async def test_forecast_fallback_and_recovery(
    hass, add_bulb, add_lamp, monkeypatch, failure
):
    hass.states.async_set("sun.sun", "above_horizon", {"elevation": 3})
    sunny = await add_bulb("light.sunny", modes={ColorMode.COLOR_TEMP})
    plain = await add_bulb("light.plain")
    await add_lamp(sunny, fade_limit=600, dim_to_warm=False)
    await add_lamp(plain, name="Static", circadian=False, dim_to_warm=False)
    reference = hass.states.get("sun.sun").last_updated
    now = round(hass.loop.time())
    monkeypatch.setattr(hass.loop, "time", lambda: now)
    monkeypatch.setattr(controller.dt_util, "utcnow", lambda: reference)
    monkeypatch.setattr(controller, "elevation", Mock(side_effect=[failure, failure]))
    await asyncio.gather(
        call(hass, brightness=255, transition=3),
        call(hass, target="light.static", brightness=123, transition=3),
    )
    assert sunny.color_temp_kelvin == 3275 and plain.brightness == 123

    # A nonlinear forecast needs the exact endpoint, even between sun reports.
    samples = []

    def elevation(observer, at):
        assert threading.get_ident() != hass.loop_thread_id
        seconds = (at - reference).total_seconds()
        samples.append(seconds)
        return 3 + seconds**2 / 10000

    monkeypatch.setattr(controller, "elevation", elevation)
    await call(hass, brightness=240, transition=123.75)
    assert samples == [0, 123.75]
    assert sunny.color_temp_kelvin == round(3275 + 2300 / 36 * 123.75**2 / 10000)


async def test_same_key_replacement_and_lookahead_failure(
    hass, add_bulb, add_lamp, tmp_path, monkeypatch, caplog
):
    bulb = await add_bulb("light.desk", brightness=100, modes={ColorMode.HS})
    entry = hass.config_entries.async_get_entry(
        await add_lamp(bulb, circadian=False, dim_to_warm=False)
    )
    folder = tmp_path / "lightflow"
    folder.mkdir()
    (folder / "test.ts").write_text("""
    import {animation, fade, from, hold, xy} from "lightflow/v1"
    animation({id:"run", name:"Run", run:from(xy(0.3, 0.4, 0.2), function* () {
        yield hold(8)
        yield fade(xy(0.3, 0.4, 0.7), 3)
        const cycle = {}; cycle.self = cycle
        console.warn(cycle)
        for (let i = 0; i < 100; i++) console.warn("x".repeat(900))
        throw Error("failed in lookahead")
    })})
    """)
    now = round(hass.loop.time())
    monkeypatch.setattr(hass.loop, "time", lambda: now)
    lamp = entry.runtime_data
    run = {"key": "shared", "collection": "test", "animation": "run", "transition": 0}
    await call(hass, "lightflow.animate", **run)
    old, alarm = lamp.playback, lamp._timer
    await call(hass, "lightflow.animate", **run)
    await hass.async_block_till_done()
    assert alarm.cancelled()
    await lamp.async_update({"type": "release", "key": "shared"}, run=old)
    assert lamp.playback and lamp.playback is not old and bulb.brightness == 20
    assert (
        bulb.hs_color and hass.states.get("light.study").attributes["hs_color"] is None
    )

    now += 5
    await asyncio.sleep(0)
    await hass.async_block_till_done()
    messages = [
        m for name, _, m in caplog.record_tuples if name.endswith("animations.console")
    ]
    assert len(messages) == 17 and "suppressed" in messages[-1]
    assert messages[0] == "[test/run @ 11.000000s] [unserializable]"
    assert messages[1] == "[test/run @ 11.000000s] " + "x" * 512
    assert "failed in lookahead" in caplog.text
    assert lamp.playback is None and bulb.brightness == 100
    assert hass.states.get("light.study").attributes["effect"] == "off"
    # A bulb may echo the script's last hue even after a power cycle.
    await call(hass, "light.turn_off")
    await call(hass)
    await hass.async_block_till_done()
    assert "color" not in lamp.stored["base"]


async def test_restore_keeps_durable_targets_only(
    hass, add_bulb, add_lamp, monkeypatch
):
    bulb = await add_bulb("light.desk", brightness=51, modes={ColorMode.HS})
    entry = hass.config_entries.async_get_entry(
        await add_lamp(bulb, default_transition=0)
    )
    monkeypatch.setattr(playback, "time", lambda: 1000000)
    await call(hass, brightness=102, hs_color=(35, 65))
    await call(hass, "lightflow.play", key="dusk", preset="breathe")
    await call(hass, "lightflow.request", key="motion", brightness_pct=90)
    await call(hass, "lightflow.inhibit", key="film", sources=["scene"])
    await call(hass, "lightflow.request", key="sleep", source="blackout")
    await call(hass, "lightflow.request", key="timed", source="blackout", ttl=5)
    await call(hass, "light.turn_off")
    await hass.async_block_till_done()
    saved = entry.runtime_data.stored
    assert saved == {
        "base": {"level": 0.2},
        "last_level": 0.4,
        "manual": {"level": 0, "color": (35, 65)},
        "blackouts": ["sleep"],
    }
    # Older versions kept the scene running behind a manual off.
    # Reload that format, including the former steady fallback.
    entry.runtime_data.stored = {
        **saved,
        "steady": {"level": 0.4, "color": (35, 65)},
        "manual": {"level": 0, "color": None},
        "scene": {"key": "dusk", "preset": "breathe", "start": 1000000},
    }
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.stored == {
        **saved,
        "scene": {
            "key": "dusk",
            "preset": "breathe",
            "start": 1000000,
            "overrides": ["level"],
        },
    }
    description = await async_get_config_entry_diagnostics(hass, entry)
    assert not description["inhibited_sources"]
    assert {r["source"] for r in description["requests"]} == {
        "base",
        "manual",
        "blackout",
        "scene",
    }
    await call(hass, "lightflow.release", key="sleep")
    assert not bulb.is_on
    # The outgoing blackout command and the scene rejoin must be spaced.
    now = hass.loop.time()
    monkeypatch.setattr(hass.loop, "time", lambda: now)
    await call(hass, "lightflow.release", key="manual")
    now += 0.05
    await asyncio.sleep(0)
    await hass.async_block_till_done()
    # Releasing manual restores the adopted 20% baseline.
    assert bulb.brightness == pytest.approx(11, abs=1)


async def test_scene_leaves_dashboard_input_intact(
    hass, add_bulb, add_lamp, monkeypatch
):
    bulb = await add_bulb("light.desk", modes={ColorMode.HS}, brightness=51)
    entry = hass.config_entries.async_get_entry(
        await add_lamp(bulb, default_transition=0, circadian=False, dim_to_warm=False)
    )
    now = round(hass.loop.time())
    monkeypatch.setattr(hass.loop, "time", lambda: now)
    await call(hass, brightness=102, hs_color=(35, 65))
    now += 1
    await call(hass, effect="spectrum")
    await hass.async_block_till_done()
    assert bulb.hs_color != (35, 65)
    now += 1
    await call(hass, "lightflow.play", key="bell", preset="warm_double_pulse")
    controls = hass.states.get("light.study").attributes
    assert (controls["brightness"], controls["hs_color"]) == (102, (35, 65))
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await call(hass, effect="off")
    assert (bulb.brightness, bulb.hs_color) == (102, (35, 65))


@pytest.mark.parametrize("mode", ["pulse", "stop", "continue"])
async def test_color_turn_on_over_an_off_selection(
    hass, add_bulb, add_lamp, monkeypatch, mode
):
    bulb = await add_bulb("light.desk", modes={ColorMode.HS})
    await add_lamp(bulb, default_transition=0, circadian=False, dim_to_warm=False)
    now = round(hass.loop.time())
    monkeypatch.setattr(hass.loop, "time", lambda: now)
    await call(hass, brightness=102)
    now += 1
    await call(hass, "light.turn_off")
    now += 1
    if mode == "pulse":
        await call(
            hass, "lightflow.play", key="bell", preset="warm_double_pulse", wake=True
        )
    else:
        await call(hass, effect="breathe")
    assert hass.states.get("light.study").attributes["brightness"] == 102

    now += 0.5
    options = {"effect": "off"} if mode == "stop" else {}
    await call(hass, hs_color=(35, 65), **options)
    now += 2
    await asyncio.sleep(0)
    await hass.async_block_till_done()
    if mode == "continue":
        assert bulb.is_on and bulb.brightness != 102
        assert bulb.hs_color == (35, 65)
        await call(hass, effect="off")
        assert not bulb.is_on
    else:
        assert bulb.is_on and (bulb.brightness, bulb.hs_color) == (102, (35, 65))
        assert hass.states.get("light.study").attributes["effect"] == "off"


@pytest.mark.parametrize("stage", ["async_restore", "start"])
async def test_manual_edit_while_resuming_scene(
    hass, add_bulb, add_lamp, monkeypatch, stage
):
    bulb = await add_bulb("light.desk", modes={ColorMode.HS})
    entry = hass.config_entries.async_get_entry(
        await add_lamp(bulb, default_transition=0, circadian=False, dim_to_warm=False)
    )
    now = round(hass.loop.time())
    monkeypatch.setattr(hass.loop, "time", lambda: now)
    await call(hass, brightness=102)
    now += 1
    await call(hass, effect="breathe")
    original = getattr(playback.Playback, stage)

    async def interrupt(run, *args, **kwargs):
        nonlocal now
        if stage == "async_restore":
            await call(hass, "light.turn_off")
        else:
            await call(hass, brightness=51, hs_color=(35, 65))
        now += 1
        return await original(run, *args, **kwargs)

    monkeypatch.setattr(playback.Playback, stage, interrupt)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    if stage == "async_restore":
        assert not bulb.is_on
        assert entry.runtime_data.playback is None
        assert "scene" not in entry.runtime_data.stored
    else:
        assert bulb.hs_color == (35, 65)
        assert hass.states.get("light.study").attributes["brightness"] == 51
        assert entry.runtime_data.stored["scene"]["overrides"] == ["color"]
        assert entry.runtime_data.state["frame"]["owner"] == "scene"


async def test_power_off_during_automation_startup(hass, study, monkeypatch):
    bulb, entry = study
    lamp = entry.runtime_data
    await call(hass, brightness=120, transition=0)
    engine = hass.data[ENGINE]
    request = engine.request

    async def turn_off_during_load(job, forecast=None):
        if job["type"] == "start":
            await call(hass, "light.turn_off", transition=0)
        return await request(job, forecast)

    monkeypatch.setattr(engine, "request", turn_off_during_load)
    await call(hass, "lightflow.play", key="evening", preset="breathe")
    assert lamp.pending_animation is None and lamp.playback is None
    assert "scene" not in lamp.stored
    assert not bulb.is_on
    await call(hass, transition=0)
    assert bulb.brightness == 120
    assert hass.states.get("light.study").attributes["effect"] == "off"

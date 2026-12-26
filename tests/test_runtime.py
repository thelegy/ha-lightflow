"""Exercise the packaged engine through Home Assistant with simulated outputs."""

import asyncio
import json
import threading

import pytest
from homeassistant.components.light import ColorMode
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from custom_components.lightflow.animations.library import LIBRARY
from custom_components.lightflow.diagnostics import async_get_config_entry_diagnostics
from custom_components.lightflow.quickjs_vm import Bundle
from custom_components.lightflow.runtime import ENGINE


async def call(hass, service="light.turn_on", target="light.study", **data):
    await hass.services.async_call(
        *service.split("."), {**data, "entity_id": target}, blocking=True
    )


async def test_failed_member_retries_alone_and_diagnostics_are_redacted(
    hass, add_bulb, add_lamp, monkeypatch
):
    a = await add_bulb("light.private_desk")
    b = await add_bulb("light.private_shelf")
    entry = hass.config_entries.async_get_entry(await add_lamp(a, b, join_time=0))
    controller = entry.runtime_data
    send = controller.send
    attempts = []

    async def unreliable(member, *args):
        attempts.append(member)
        if member == b.entity_id and attempts.count(member) == 1:
            raise HomeAssistantError("offline")
        await send(member, *args)

    monkeypatch.setattr(controller, "send", unreliable)
    key = 'private "lease"\n\\"); throw Error("not code") //'
    await call(hass, "lightflow.request", key=key, brightness_pct=60, ttl=30)
    await hass.async_block_till_done()
    assert a.brightness == 153 and not b.is_on
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert [m["command_failed"] for m in diagnostics["members"]] == [False, True]
    assert 0 < diagnostics["next_wake_seconds"] <= 30
    assert diagnostics["requests"][-1]["owns_level"]
    assert "private" not in json.dumps(diagnostics)
    assert "private" not in json.dumps(controller.stored)
    assert "light.private" not in json.dumps(controller.state)
    await call(hass, "lightflow.request", key=key, brightness_pct=60, ttl=30)
    await hass.async_block_till_done()
    assert b.brightness == 153 and attempts.count(a.entity_id) == 1
    assert not controller.faults
    await call(hass, "lightflow.release", key=key)
    assert not a.is_on and not b.is_on
    assert controller._timer is None


async def test_cancelled_evaluation_and_vm_loss_leave_snapshot_and_alarm_intact(
    hass, add_bulb, add_lamp, monkeypatch
):
    bulb = await add_bulb("light.desk")
    entry = hass.config_entries.async_get_entry(await add_lamp(bulb))
    c = entry.runtime_data
    await call(hass, brightness=100, transition=30)
    await hass.async_block_till_done()
    vm = c.engine._vm
    alarm = c._timer
    before = json.dumps(c.state)
    started = asyncio.Event()
    release = threading.Event()
    original = vm.invoke

    def slow(data):
        assert threading.get_ident() != hass.loop_thread_id
        hass.loop.call_soon_threadsafe(started.set)
        assert release.wait(5)
        return original(data)

    with monkeypatch.context() as patch:
        patch.setattr(vm, "invoke", slow)
        task = asyncio.create_task(c.async_update({"type": "manual", "level": 0}))
        try:
            async with asyncio.timeout(3):
                await started.wait()
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
        finally:
            release.set()
        await hass.async_block_till_done()
    assert c.engine._vm is vm and c._timer is alarm
    assert json.dumps(c.state) == before and len(bulb.calls) == 1

    def stopped(self, data):
        raise RuntimeError("store lost")

    with monkeypatch.context() as patch:
        patch.setattr(Bundle, "invoke", stopped)
        with pytest.raises(HomeAssistantError, match="engine failed"):
            await call(hass, brightness=190)
    assert json.dumps(c.state) == before and c._timer is alarm
    await call(hass, brightness=100, transition=0)
    assert c.engine._vm is not vm and alarm.cancelled()
    assert bulb.calls[-1] == ("turn_on", {"brightness": 100, "transition": 0})
    await hass.config_entries.async_unload(entry.entry_id)
    assert c.engine._vm is None and not c.engine.controllers


async def test_queued_requests_keep_their_start_time_and_unload_drains_writes(
    hass, add_bulb, add_lamp, monkeypatch
):
    bulb = await add_bulb("light.desk")
    entry = hass.config_entries.async_get_entry(await add_lamp(bulb))
    c = entry.runtime_data
    now = round(hass.loop.time())
    monkeypatch.setattr(hass.loop, "time", lambda: now)
    busy = asyncio.Event()
    finish = asyncio.Event()
    calls = []

    async def send(member, brightness, *args):
        calls.append(brightness)
        busy.set()
        await finish.wait()

    monkeypatch.setattr(c, "send", send)
    first = hass.async_create_task(
        call(hass, "lightflow.request", key="pir", ttl=10, brightness_pct=40)
    )
    await busy.wait()
    # While the first write is blocked a second, higher-priority lease expires.
    short = hass.async_create_task(
        call(
            hass,
            "lightflow.request",
            source="manual",
            key="short",
            ttl=1,
            brightness_pct=100,
        )
    )
    await asyncio.sleep(0)
    now += 3
    finish.set()
    await asyncio.gather(first, short)
    assert calls == [102]
    assert c._timer.when() == now + 7
    busy.clear()
    finish.clear()
    edit = hass.async_create_task(call(hass, brightness=150, transition=10))
    await busy.wait()
    alarm = c._timer
    unload = hass.async_create_task(hass.config_entries.async_unload(entry.entry_id))
    await asyncio.sleep(0)
    assert not unload.done()
    finish.set()
    await asyncio.gather(unload, edit)
    assert alarm.cancelled() and c._timer is None
    now += 20
    await asyncio.sleep(0)
    await hass.async_block_till_done()
    assert calls == [102, 150]


async def test_manual_edit_cancels_dashboard_effect_during_first_plan(
    hass, add_bulb, add_lamp, monkeypatch
):
    bulb = await add_bulb("light.desk")
    c = hass.config_entries.async_get_entry(await add_lamp(bulb)).runtime_data
    request = c.engine.request

    async def interrupt(job, forecast):
        result = await request(job, forecast)
        if job["event"]["type"] == "scene":
            hass.async_create_task(call(hass, brightness=120, transition=0))
            await asyncio.sleep(0)
            assert c.pending_animation is None
        return result

    monkeypatch.setattr(c.engine, "request", interrupt)
    await call(hass, effect="breathe")
    await hass.async_block_till_done()
    assert bulb.calls == [("turn_on", {"brightness": 120, "transition": 0})]
    assert c.playback is None


async def test_planning_latency_counts_toward_leases_and_fades(
    hass, add_bulb, add_lamp, monkeypatch
):
    bulb = await add_bulb("light.desk")
    await add_lamp(bulb)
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


async def test_animation_worker_cannot_block_or_poison_planning(
    hass, add_bulb, add_lamp, tmp_path
):
    bulb = await add_bulb("light.desk")
    await add_lamp(bulb)
    runtime = hass.data[LIBRARY].runtime
    vm = hass.data[ENGINE]._vm
    folder = tmp_path / "lightflow"
    folder.mkdir()
    path = folder / "test.ts"

    async def play():
        await call(
            hass, "lightflow.animate", key="show", collection="test", animation="run"
        )

    path.write_text("while(true){}")
    async with runtime.lock:
        blocked = asyncio.create_task(play())
        async with asyncio.timeout(3):
            await call(hass, brightness=120, transition=0)
        assert bulb.brightness == 120 and not blocked.done()
    with pytest.raises(ServiceValidationError):
        await blocked
    for script in (
        "const x: =",
        "throw Error('error')",
        "new ArrayBuffer(100000000)",
        "globalThis.lightflow.processBatch('[]')",
    ):
        path.write_text(script)
        with pytest.raises(ServiceValidationError):
            await play()
    assert hass.data[ENGINE]._vm is vm
    await call(hass, brightness=190, transition=0)
    assert bulb.brightness == 190
    await hass.async_stop()
    assert runtime.process is None and hass.data[ENGINE]._vm is None


async def test_nonlinear_forecast_only_queries_actual_fade_endpoints(
    hass, add_bulb, add_lamp, monkeypatch
):
    from custom_components.lightflow import controller

    hass.states.async_set("sun.sun", "above_horizon", {"elevation": 12})
    bulb = await add_bulb("light.desk", modes={ColorMode.COLOR_TEMP})
    await add_lamp(bulb, fade_limit=600, dim_to_warm=False)
    reference = hass.states.get("sun.sun").last_updated
    now = round(hass.loop.time())
    monkeypatch.setattr(hass.loop, "time", lambda: now)
    monkeypatch.setattr(controller.dt_util, "utcnow", lambda: reference)
    samples = []

    def angle(observer, at):
        assert threading.get_ident() != hass.loop_thread_id
        dt = (at - reference).total_seconds()
        samples.append(dt)
        return 12 + dt**2 / 10000

    monkeypatch.setattr(controller, "elevation", angle)
    await call(hass, brightness=255, transition=123.75)
    await hass.async_block_till_done()
    assert samples == [0, 123.75]
    assert bulb.color_temp_kelvin == round(3850 + 2300 / 36 * 123.75**2 / 10000)
    await call(hass, brightness=255, transition=0)
    await hass.async_block_till_done()
    samples.clear()
    await call(hass, color_temp_kelvin=4000, transition=7.25)
    await hass.async_block_till_done()
    assert samples == [0, 7.25, 307.25]


@pytest.mark.parametrize("failure", ["error", "nonfinite"])
async def test_failed_forecast_keeps_last_reading_and_sibling_command(
    hass, add_bulb, add_lamp, monkeypatch, failure
):
    from custom_components.lightflow import controller

    hass.states.async_set("sun.sun", "above_horizon", {"elevation": 3})
    sunny = await add_bulb("light.sunny", modes={ColorMode.COLOR_TEMP})
    plain = await add_bulb("light.plain")
    await add_lamp(sunny, dim_to_warm=False)
    await add_lamp(plain, name="Static", circadian=False, dim_to_warm=False)
    reference = hass.states.get("sun.sun").last_updated
    now = round(hass.loop.time())
    monkeypatch.setattr(hass.loop, "time", lambda: now)
    monkeypatch.setattr(controller.dt_util, "utcnow", lambda: reference)

    def unavailable(observer, at):
        if failure == "error":
            raise ValueError("unavailable")
        return float("nan")

    monkeypatch.setattr(controller, "elevation", unavailable)
    await asyncio.gather(
        call(hass, brightness=255, transition=3),
        call(hass, target="light.static", brightness=123, transition=3),
    )
    await hass.async_block_till_done()
    assert sunny.color_temp_kelvin == 3275
    assert plain.brightness == 123
    assert len(plain.calls) == len(sunny.calls) == 1

    def recovered(observer, at):
        return 3 + (at - reference).total_seconds()

    monkeypatch.setattr(controller, "elevation", recovered)
    await call(hass, brightness=240, transition=9)
    await hass.async_block_till_done()
    assert sunny.color_temp_kelvin == 3850


async def test_worker_color_jump_keeps_a_plain_dimmer_fading(
    hass, add_bulb, add_lamp, tmp_path, monkeypatch
):
    plain = await add_bulb("light.plain", brightness=51)
    color = await add_bulb("light.color", brightness=51, modes={ColorMode.HS})
    await add_lamp(plain, color, circadian=False, dim_to_warm=False)
    folder = tmp_path / "lightflow"
    folder.mkdir()
    (folder / "test.ts").write_text("""
    import {animation, hs} from "lightflow/v1"
    animation({id:"rise", name:"Rise", async run({light, wait}) {
        await Promise.all([
            light.fade({brightness:80}, 15),
            wait(5).then(() => light.fade({color:hs(120)}))
        ])
    }})
    """)
    now = round(hass.loop.time())
    elapsed = 0
    monkeypatch.setattr(hass.loop, "time", lambda: now + elapsed)
    await call(
        hass, "lightflow.animate", key="show", collection="test", animation="rise"
    )
    for elapsed in (0, 5, 5.05, 15):
        await asyncio.sleep(0)
        await hass.async_block_till_done()
    assert color.hs_color == (120, 100)
    assert color.brightness == 204
    assert plain.calls == [("turn_on", {"brightness": 204, "transition": 15})]


async def test_same_key_replacement_ignores_late_cues_and_worker_failure(
    hass, add_bulb, add_lamp, tmp_path, monkeypatch
):
    """Only decoded cues cross the boundary. Stale callbacks retain run identity."""
    bulb = await add_bulb("light.desk", brightness=100, modes={ColorMode.HS})
    entry = hass.config_entries.async_get_entry(
        await add_lamp(bulb, circadian=False, dim_to_warm=False)
    )
    folder = tmp_path / "lightflow"
    folder.mkdir()
    (folder / "test.ts").write_text("""
    import {animation,xy} from "lightflow/v1"
    animation({id:"old",name:"Old",async run({light,wait}){
        await light.fade({brightness:70})
        await wait(1)
        await light.fade({brightness:100})
        await wait(40)
    }})
    animation({id:"new",name:"New",async run({light,wait}){
        await light.fade({brightness:20,color:xy(0.3,0.4)})
        await wait(11)
        throw Error("failed in lookahead")
    }})
    """)
    now = round(hass.loop.time())
    monkeypatch.setattr(hass.loop, "time", lambda: now)

    async def play(name):
        await call(
            hass, "lightflow.animate", key="shared", collection="test", animation=name
        )
        await hass.async_block_till_done()

    await play("old")
    controller = entry.runtime_data
    old = controller.playback
    await play("new")
    new = controller.playback
    assert old.timer.cancelled() and old.refill.cancelled()
    assert new is not old and bulb.brightness == 51
    assert hass.states.get("light.study").attributes["hs_color"] == bulb.hs_color
    await controller.async_update(
        {
            "type": "cues",
            "key": "shared",
            "cues": [{"at": now, "level": 1, "duration": 0}],
        },
        run=old,
    )
    await controller.async_update({"type": "release", "key": "shared"}, run=old)
    assert controller.playback is new and bulb.brightness == 51
    now += 5
    await asyncio.sleep(0)
    await hass.async_block_till_done()
    assert controller.playback is None
    assert bulb.brightness == 100
    assert hass.states.get("light.study").attributes["effect"] == "off"


async def test_restore_schema_holds_durable_targets_without_transient_leases(
    hass, add_bulb, add_lamp, monkeypatch
):
    from custom_components.lightflow.animations import playback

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
    await call(hass, "light.turn_off")
    await hass.async_block_till_done()
    expected = {
        "base": {"level": 0.2, "color": None},
        "steady": {"level": 0.4, "color": [35, 65]},
        "last_level": 0.4,
        "manual": {"level": 0, "color": None},
        "blackouts": ["sleep"],
        "scene": {"key": "dusk", "preset": "breathe", "start": 1000000},
    }
    assert entry.runtime_data.stored == expected
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.stored == expected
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
    await call(hass, "lightflow.release", key="manual")
    assert bulb.brightness == 54


async def test_cancelled_dispatch_is_not_remembered_as_delivered(
    hass, add_bulb, add_lamp, monkeypatch
):
    bulb = await add_bulb("light.desk")
    entry = hass.config_entries.async_get_entry(await add_lamp(bulb))
    controller = entry.runtime_data
    started = asyncio.Event()

    async def blocked(*args):
        started.set()
        await asyncio.Event().wait()

    with monkeypatch.context() as patch:
        patch.setattr(controller, "send", blocked)
        async with asyncio.timeout(3):
            task = asyncio.create_task(
                controller.async_update({"type": "manual", "level": 1, "transition": 0})
            )
            await started.wait()
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
    await call(hass, brightness=255, transition=0)
    assert bulb.brightness == 255 and not controller.faults

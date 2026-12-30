"""Route real HA composite commands with a simulated Zigbee2MQTT bridge."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from homeassistant import components
from homeassistant.core import Context
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from custom_components.lightflow import zigbee

TOPIC = "floor/zigbee2mqtt"
A = "0x0000000000000001"
B = "0x0000000000000002"


async def test_cancelled_group_sender_waits_for_shared_write(
    hass, add_bulb, monkeypatch
):
    a = await add_bulb("light.a")
    b = await add_bulb("light.b")
    group = await add_bulb("light.group")
    members = {a.entity_id, b.entity_id}
    router = zigbee.ZigbeeGroups(hass, members)
    router.groups[group.entity_id] = members
    started, release = asyncio.Event(), asyncio.Event()

    async def blocked(hass, entity_id, *args):
        assert entity_id == group.entity_id
        started.set()
        await release.wait()

    monkeypatch.setattr(zigbee, "async_send", blocked)
    context = Context(parent_id=Context().id)
    first, second = [
        asyncio.create_task(router.async_send(m, 100, None, 1, context))
        for m in members
    ]
    async with asyncio.timeout(3):
        await started.wait()
        first.cancel()
        await asyncio.sleep(0)
        release.set()
        assert not first.done()
        with pytest.raises(asyncio.CancelledError):
            await first
        await second


@pytest.mark.parametrize("mapped", [False, True])
async def test_composite_routing(hass, monkeypatch, mapped, tmp_path):
    registry = er.async_get(hass)
    mqtt = SimpleNamespace(
        async_wait_for_mqtt_client=AsyncMock(return_value=not mapped),
        async_subscribe=AsyncMock(return_value=Mock(return_value=None)),
        async_subscribe_connection_status=Mock(return_value=Mock(return_value=None)),
    )
    monkeypatch.setattr(components, "mqtt", mqtt, raising=False)
    hass.config.components.add("mqtt")

    def light(name, identifier):
        entity = registry.async_get_or_create(
            "light", "mqtt", f"{identifier}_light_{TOPIC}", suggested_object_id=name
        )
        hass.states.async_set(
            entity.entity_id,
            "off",
            {"supported_color_modes": ["brightness"], "supported_features": 32},
        )
        return entity.entity_id

    members = [light("first", A), light("second", B)]
    group = light("ceiling", 7)
    send = AsyncMock()
    monkeypatch.setattr(zigbee, "async_send", send)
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
    await sub.async_configure(
        form["flow_id"], {"name": "Room", "members": members, "customize": mapped}
    )
    if mapped:
        fid = form["flow_id"]
        await sub.async_configure(fid, {"member": members[0]})
        await sub.async_configure(fid, {"maximum": 50})
        await sub.async_configure(fid, {"member": "save"})
    await hass.async_block_till_done()
    _, connection = mqtt.async_subscribe_connection_status.call_args.args
    if mapped:
        # Simulate the bridge becoming available after hub startup.
        mqtt.async_subscribe.assert_not_called()
        await connection(True)
    _, topic, receive = mqtt.async_subscribe.call_args.args
    assert topic == f"{TOPIC}/bridge/groups"

    def publish(*addresses):
        payload = json.dumps(
            [
                {
                    "id": 7,
                    "members": [{"ieee_address": a, "endpoint": 1} for a in addresses],
                }
            ]
        )
        receive(SimpleNamespace(topic=f"{TOPIC}/bridge/groups", payload=payload))

    async def command(level):
        send.reset_mock()
        await hass.services.async_call(
            "light",
            "turn_on",
            {"entity_id": "light.room", "brightness": level, "transition": 2},
            blocking=True,
        )
        await hass.async_block_till_done()
        return sorted(call.args[1] for call in send.call_args_list)

    publish(A, B)
    assert not registry.async_get(group).hidden
    if not mapped:
        directory = tmp_path / "lightflow"
        directory.mkdir()
        (directory / "dance.ts").write_text("""
        import {animation, fade, from, hold, oklab, sequence} from 'lightflow/v1'
        const low = oklab(0.5, 0, 0), high = oklab(0.9, 0, 0)
        animation({id:'dance', name:'Dance', run: from(high, sequence(
            hold(1),
            fade(low, 0.2), hold(0.8),
            fade([low, high], 0.2),
        ))})
        """)
        with monkeypatch.context() as fixed:
            now = round(hass.loop.time())
            fixed.setattr(hass.loop, "time", lambda: now)
            await hass.services.async_call(
                "lightflow",
                "animate",
                {
                    "entity_id": "light.room",
                    "key": "demo",
                    "collection": "dance",
                    "animation": "dance",
                },
                blocking=True,
            )
            assert [c.args[1] for c in send.call_args_list] == [group]
            for expected in [group, members[1]]:
                send.reset_mock()
                now += 1
                await asyncio.sleep(0)
                await hass.async_block_till_done()
                assert [c.args[1] for c in send.call_args_list] == [expected]
            await hass.services.async_call(
                "lightflow",
                "release",
                {"entity_id": "light.room", "key": "demo"},
                blocking=True,
            )
    if mapped:
        assert await command(180) == members
        assert sorted(c.args[2] for c in send.call_args_list) == [90, 180]
        # Both mapped outputs converge on off.
        assert await command(0) == [group]
        return
    # Measure group durations independently of executor latency.
    now = round(hass.loop.time())
    monkeypatch.setattr(hass.loop, "time", lambda: now)
    assert await command(180) == [group]
    assert send.call_args.args[2:5] == (180, None, 2)
    assert await command(0) == [group]

    # A direct wrapper command must never spill over to its siblings.
    send.reset_mock()
    wrapper = hass.states.get("light.room").attributes["entity_id"][0]
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": wrapper, "brightness": 50}, blocking=True
    )
    assert send.call_count == 1
    assert send.call_args.args[1] in members

    # A rejected group call retries each individual output.
    send.side_effect = [HomeAssistantError("offline"), None, None]
    # Identical levels with different fade deadlines intentionally retime.
    # Exercise the same deadline regardless of how long the retries take.
    assert await command(110) == sorted([group, *members])
    send.side_effect = None
    assert await command(110) == []
    await connection(False)
    assert not registry.async_get(group).hidden
    assert await command(140) == members
    publish(A, B)
    receive(SimpleNamespace(topic=topic, payload="invalid"))
    assert not registry.async_get(group).hidden
    publish(A, B, "0x0000000000000003")
    assert not registry.async_get(group).hidden
    assert await command(90) == members
    registry.async_update_entity(group, hidden_by=er.RegistryEntryHider.USER)
    publish(A, B)
    publish()
    assert registry.async_get(group).hidden_by is er.RegistryEntryHider.USER
    registry.async_update_entity(group, hidden_by=None)
    publish(A, B)
    await hass.config_entries.async_remove(entry.entry_id)
    assert not registry.async_get(group).hidden
    assert (
        mqtt.async_subscribe.return_value.call_count == mqtt.async_subscribe.call_count
    )
    assert (
        mqtt.async_subscribe_connection_status.return_value.call_count
        == mqtt.async_subscribe_connection_status.call_count
    )

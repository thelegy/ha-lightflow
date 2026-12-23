"""Verify retained discovery and group transactions without Zigbee hardware."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from homeassistant import components
from homeassistant.helpers import entity_registry as er

from custom_components.lightflow import zigbee
from custom_components.lightflow.const import MANAGE_GROUPS, OPTIMIZE_GROUPS


class Bridge:
    def __init__(self, topic, count, native=()):
        self.topic = topic
        self.addresses = [f"0x{i:016x}" for i in range(1, count + 1)]
        self.config = {
            "groups": {},
            "devices": {
                self.addresses[i]: {"hue_native_control": True} for i in native
            },
        }
        self.devices = []
        for address in self.addresses:
            inputs = ["genGroups", "genLevelCtrl", "genOnOff"]
            if address in self.config["devices"]:
                inputs.append("manuSpecificPhilips2")
            self.devices.append(
                {
                    "ieee_address": address,
                    "endpoints": {
                        "11": {"bindings": [], "clusters": {"input": inputs}}
                    },
                }
            )
        self.groups = []
        self.listeners = {}
        self.calls = []
        self.reject = None

    def send(self, suffix, data):
        key = "response/group/#" if suffix.startswith("response/") else suffix
        if key in self.listeners:
            self.listeners[key](
                SimpleNamespace(
                    topic=f"{self.topic}/bridge/{suffix}", payload=json.dumps(data)
                )
            )

    async def settle(self):
        manager = self.listeners["devices"].__self__
        if manager.task:
            try:
                await asyncio.wait_for(manager.task, 2)
            except asyncio.CancelledError:
                if manager.online:
                    raise

    def subscribe(self, suffix, cb):
        self.listeners[suffix] = cb
        if not suffix.startswith("response/"):
            self.send(
                suffix,
                {
                    "state": {"state": "online"},
                    "info": {"config": self.config},
                    "groups": self.groups,
                    "devices": self.devices,
                }[suffix],
            )

        def unsubscribe():
            del self.listeners[suffix]

        return unsubscribe

    def request(self, action, p):
        self.calls.append(action)
        response = {"transaction": p["transaction"], "status": "ok", "data": {}}
        suffix = "response/group/" + action
        if self.reject == action:
            self.send(suffix, {**response, "status": "error", "error": "full"})
            return
        if action == "add":
            assert not any(g["id"] == p["id"] for g in self.groups)
            response["data"] = {"id": p["id"], "friendly_name": p["friendly_name"]}
            self.groups.append({**response["data"], "members": []})
        else:
            group = next(
                g
                for g in self.groups
                if g["friendly_name"] == p.get("group", p.get("id", p.get("from")))
            )
            if action == "rename":
                group["friendly_name"] = p["to"]
            elif action == "options":
                self.config["groups"].setdefault(str(group["id"]), {}).update(
                    p["options"]
                )
                if "description" in p["options"]:
                    group["description"] = p["options"]["description"]
                self.send("info", {"config": self.config})
            elif action == "remove":
                self.groups.remove(group)
            else:
                member = {"ieee_address": p["device"], "endpoint": p["endpoint"]}
                assert member["endpoint"] == 11
                if action == "members/add":
                    group["members"].append(member)
                else:
                    assert action == "members/remove"
                    group["members"].remove(member)
                self.send(suffix, response)
                asyncio.get_running_loop().call_soon(self.send, "groups", self.groups)
                return
        self.send("groups", self.groups)
        self.send(suffix, response)


@pytest.fixture
async def setup(hass, monkeypatch):
    async def start(*bridges, enabled=True):
        by_topic = {b.topic: b for b in bridges}

        async def subscribe(hass, topic, callback):
            prefix, suffix = topic.split("/bridge/")
            return by_topic[prefix].subscribe(suffix, callback)

        async def publish(hass, topic, payload, *, retain):
            assert not retain
            prefix, action = topic.split("/bridge/request/group/")
            by_topic[prefix].request(action, json.loads(payload))

        mqtt = SimpleNamespace(
            async_subscribe=subscribe,
            async_publish=publish,
            async_wait_for_mqtt_client=AsyncMock(return_value=True),
            async_subscribe_connection_status=Mock(return_value=lambda: None),
        )
        monkeypatch.setattr(components, "mqtt", mqtt, raising=False)
        hass.config.components.add("mqtt")
        registry = er.async_get(hass)
        members = []
        for bridge in bridges:
            for address in bridge.addresses:
                entity = registry.async_get_or_create(
                    "light",
                    "mqtt",
                    f"{address}_light_{bridge.topic}",
                    suggested_object_id=f"bulb_{len(members)}",
                )
                members.append(entity.entity_id)
                hass.states.async_set(
                    entity.entity_id, "off", {"supported_color_modes": ["brightness"]}
                )
        flow = hass.config_entries.flow
        form = await flow.async_init("lightflow", context={"source": "user"})
        result = await flow.async_configure(
            form["flow_id"],
            {"members": members, "take_over_ids": False, MANAGE_GROUPS: enabled},
        )
        entry = result["result"]
        await hass.async_block_till_done()

        async def edit(selection, uid=None, **options):
            sub = hass.config_entries.subentries
            context = (
                {"source": "reconfigure", "subentry_id": uid}
                if uid
                else {"source": "user"}
            )
            form = await sub.async_init((entry.entry_id, "composite"), context=context)
            assert (OPTIMIZE_GROUPS in form["data_schema"].schema) == entry.data[
                MANAGE_GROUPS
            ]
            await sub.async_configure(
                form["flow_id"], {"name": "Room", "members": selection, **options}
            )
            await hass.async_block_till_done()
            for b in bridges:
                if "devices" in b.listeners:
                    await b.settle()

        return entry, members, edit

    return start


async def test_two_bridges_hue_and_cleanup(hass, setup):
    first = Bridge("floor/a", 4, native=[0, 1])
    second = Bridge("floor/b", 2)
    entry, members, edit = await setup(first, second)
    await edit(members)
    assert next(iter(entry.subentries.values())).data[OPTIMIZE_GROUPS]
    assert len(first.groups) == 2 and len(second.groups) == 1
    assert {g["friendly_name"] for g in first.groups} == {
        "Lightflow: Room",
        "Lightflow: Room (Hue)",
    }
    assert first.calls.count("options") == 2 and second.calls.count("options") == 1
    for group in first.groups:
        native = first.config["groups"][str(group["id"])].get(
            "hue_native_control", False
        )
        assert {m["ieee_address"] for m in group["members"]} == set(
            first.addresses[:2] if native else first.addresses[2:]
        )
    await hass.config_entries.async_remove(entry.entry_id)
    assert not first.groups and not second.groups


async def test_shared_group_and_edits(hass, setup):
    bridge = Bridge("z2m", 3)
    entry, members, edit = await setup(bridge)
    await edit(members[:2])
    uid = next(iter(entry.subentries))
    await edit(members, uid)
    assert bridge.calls == [
        "add",
        "options",
        "rename",
        "members/add",
        "members/add",
        "members/add",
    ]
    await edit(members[:2], uid)
    assert bridge.calls[-1] == "members/remove"
    await edit(members[:2])
    assert len(bridge.groups) == 1
    await edit(members[:2], uid, optimize_zigbee_groups=False)
    assert len(bridge.groups) == 1
    hass.config_entries.async_remove_subentry(entry, list(entry.subentries)[1])
    await hass.async_block_till_done()
    await bridge.settle()
    assert bridge.calls[-1] == "remove"
    assert not bridge.groups


@pytest.mark.parametrize(
    "conflict", ["rename", "membership", "binding", "scenes", "id", "marker"]
)
async def test_conflict(hass, setup, conflict):
    bridge = Bridge("z2m", 3)
    entry, members, edit = await setup(bridge)
    await edit(members[:2])
    group = bridge.groups[0]
    if conflict == "marker":
        group.pop("description")
    elif conflict == "rename":
        group["friendly_name"] = "remote"
    elif conflict == "membership":
        group["members"].pop()
    elif conflict == "binding":
        bridge.devices[0]["endpoints"]["11"]["bindings"] = [
            {"target": {"type": "group", "id": group["id"]}}
        ]
    elif conflict == "scenes":
        group["scenes"] = [{"id": 2}]
    else:
        group["id"] += 1
    bridge.calls.clear()
    await hass.config_entries.async_remove(entry.entry_id)
    assert not bridge.calls
    assert bridge.groups


async def test_existing_group(hass, setup):
    bridge = Bridge("z2m", 2)
    bridge.groups.append(
        {
            "id": 7,
            "friendly_name": "remote",
            "members": [{"ieee_address": a, "endpoint": 11} for a in bridge.addresses],
        }
    )
    er.async_get(hass).async_get_or_create(
        "light", "mqtt", "7_light_z2m", suggested_object_id="remote"
    )
    entry, members, edit = await setup(bridge)
    await edit(members)
    assert not bridge.calls
    await hass.config_entries.async_remove(entry.entry_id)
    assert not bridge.calls


async def test_disabled_and_failure(hass, setup):
    bridge = Bridge("z2m", 2)
    entry, members, edit = await setup(bridge, enabled=False)
    await edit(members)
    assert not bridge.calls
    bridge.reject = "members/add"
    flow = hass.config_entries.flow

    async def enable(value):
        form = await flow.async_init(
            "lightflow", context={"source": "reconfigure", "entry_id": entry.entry_id}
        )
        await flow.async_configure(form["flow_id"], {MANAGE_GROUPS: value})
        await hass.async_block_till_done()
        await bridge.settle()

    await enable(True)
    assert bridge.calls == ["add", "options", "rename", "members/add"]
    await enable(False)
    assert bridge.calls[-1] == "remove"


async def test_managed_route_and_offline_fallback(hass, setup, monkeypatch):
    bridge = Bridge("z2m", 2)
    entry, members, edit = await setup(bridge)
    await edit(members)
    group = bridge.groups[0]
    registry = er.async_get(hass)
    entity = registry.async_get_or_create(
        "light", "mqtt", f"{group['id']}_light_z2m", suggested_object_id="managed"
    )
    hass.states.async_set(
        entity.entity_id, "off", {"supported_color_modes": ["brightness"]}
    )
    await hass.async_block_till_done()
    assert registry.async_get(entity.entity_id).hidden
    send = AsyncMock()
    monkeypatch.setattr(zigbee, "async_send", send)

    async def command(level):
        send.reset_mock()
        await hass.services.async_call(
            "light",
            "turn_on",
            {"entity_id": "light.room", "brightness": level, "transition": 0},
            blocking=True,
        )
        await hass.async_block_till_done()
        return sorted(c.args[1] for c in send.call_args_list)

    assert await command(150) == [entity.entity_id]
    bridge.send("state", {"state": "offline"})
    assert await command(75) == members
    bridge.send("state", {"state": "online"})
    bridge.send("info", {"config": bridge.config})
    bridge.send("devices", bridge.devices)
    bridge.send("groups", bridge.groups)
    await bridge.settle()
    assert await command(100) == [entity.entity_id]
    assert bridge.calls.count("add") == 1
    form = await hass.config_entries.flow.async_init(
        "lightflow", context={"source": "reconfigure", "entry_id": entry.entry_id}
    )
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"members": [entity.entity_id]}
    )
    assert result["errors"] == {"members": "group_member"}
    group["scenes"] = [{"id": 2}]
    await hass.config_entries.async_remove(entry.entry_id)
    assert bridge.groups and not registry.async_get(entity.entity_id).hidden


@pytest.mark.parametrize("interrupt", ["add", "options", "rename", "members/add"])
async def test_reload_after_lost_response(hass, setup, interrupt):
    bridge = Bridge("z2m", 2)
    entry, members, edit = await setup(bridge)
    send = bridge.send

    def drop(suffix, data):
        if suffix == "response/group/" + interrupt:
            send("state", {"state": "offline"})
            return
        send(suffix, data)

    bridge.send = drop
    await edit(members)
    bridge.send = send
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await bridge.settle()
    assert len(bridge.groups) == 1
    assert len(bridge.groups[0]["members"]) == 2
    assert bridge.calls.count("add") == 1


async def test_partial_inventory_and_missing_native_cluster(setup):
    bridge = Bridge("z2m", 2, native=[0, 1])
    unavailable = bridge.devices[1]["endpoints"]["11"]["clusters"]["input"]
    unavailable.remove("manuSpecificPhilips2")
    _, members, edit = await setup(bridge)
    await edit(members)
    assert not bridge.calls
    unavailable.append("manuSpecificPhilips2")
    bridge.send("devices", bridge.devices)
    await bridge.settle()
    assert bridge.calls == ["add", "options", "rename", "members/add", "members/add"]
    bridge.calls.clear()
    bridge.send("devices", bridge.devices[:1])
    await bridge.settle()
    assert not bridge.calls
    bridge.send("groups", {"malformed": True})
    await bridge.settle()
    assert not bridge.calls


async def test_restore_legacy_group_visibility(hass, setup):
    from homeassistant.helpers.storage import Store

    registry = er.async_get(hass)
    group = registry.async_get_or_create(
        "light", "mqtt", "7_light_z2m", suggested_object_id="remote"
    )
    registry.async_update_entity(
        group.entity_id, hidden_by=er.RegistryEntryHider.INTEGRATION
    )
    await Store(hass, 1, "lightflow.zigbee_groups").async_save([group.id])
    await setup(Bridge("z2m", 2), enabled=False)
    assert not registry.async_get(group.entity_id).hidden


async def test_manual_group_edits_and_deletion(setup):
    bridge = Bridge("z2m", 3)
    entry, members, edit = await setup(bridge)
    await edit(members[:2])
    group = bridge.groups[0]
    name = group["friendly_name"]
    assert name == "Lightflow: Room"
    expected = group["members"].copy()
    bridge.calls.clear()
    group["members"][1] = {"ieee_address": bridge.addresses[2], "endpoint": 11}
    bridge.send("groups", bridge.groups)
    await bridge.settle()
    assert group["members"] == expected
    assert bridge.calls == ["members/remove", "members/add"]

    group["friendly_name"] = "Temporary rename"
    bridge.send("groups", bridge.groups)
    await bridge.settle()
    assert group["friendly_name"] == name
    assert bridge.calls[-1] == "rename"

    bridge.groups.clear()
    bridge.send("groups", [])
    await bridge.settle()
    assert len(bridge.groups) == 1
    assert bridge.groups[0]["members"] == expected
    assert bridge.groups[0]["friendly_name"] == name
    assert bridge.groups[0]["description"] != group["description"]
    await edit(members[:2], next(iter(entry.subentries)), optimize_zigbee_groups=False)
    assert not bridge.groups


@pytest.mark.parametrize("native", [False, True])
async def test_manual_option_change(setup, native):
    bridge = Bridge("z2m", 2, native=[0, 1] if native else [])
    _, members, edit = await setup(bridge)
    await edit(members)
    group = bridge.groups[0]
    options = bridge.config["groups"][str(group["id"])]
    options["hue_native_control"] = not native
    bridge.calls.clear()
    bridge.send("info", {"config": bridge.config})
    await bridge.settle()
    assert options["hue_native_control"] is native
    assert bridge.calls == ["options"]


@pytest.mark.parametrize("conflict", ["id_reused", "binding", "scenes", "marker"])
async def test_no_repair_if_ownership_uncertain(setup, conflict):
    bridge = Bridge("z2m", 2)
    _, members, edit = await setup(bridge)
    await edit(members)
    group = bridge.groups[0]
    if conflict == "marker":
        group.pop("description")
    elif conflict == "id_reused":
        group["friendly_name"] = "Other group"
        group.pop("description")
    elif conflict == "binding":
        bridge.devices[0]["endpoints"]["11"]["bindings"] = [
            {"target": {"type": "group", "id": group["id"]}}
        ]
        bridge.send("devices", bridge.devices)
    else:
        group["scenes"] = [{"id": 2}]
    bridge.calls.clear()
    group["members"].pop()
    bridge.send("groups", bridge.groups)
    await bridge.settle()
    assert not bridge.calls


async def test_named_group_rename_and_shared_ownership(setup):
    bridge = Bridge("z2m", 2)
    entry, members, edit = await setup(bridge)
    await edit(members, name="Lounge")
    uid = next(iter(entry.subentries))
    group = bridge.groups[0]
    assert group["friendly_name"] == "Lightflow: Lounge"
    original = group.copy()
    bridge.calls.clear()
    await edit(members, uid, name="Küche / #1 + Dining")
    assert group == {**original, "friendly_name": "Lightflow: Küche 1 Dining"}
    assert bridge.calls == ["rename"]
    await edit(members, name="Downstairs")
    assert len(bridge.groups) == 1
    assert group["friendly_name"] == "Lightflow: Küche 1 Dining"
    await edit(members, uid, name="Küche", optimize_zigbee_groups=False)
    assert group == {**original, "friendly_name": "Lightflow: Downstairs"}
    assert bridge.calls == ["rename", "rename"]


async def test_name_conflicts(setup):
    bridge = Bridge("z2m", 4)
    bridge.devices[0]["friendly_name"] = "Lightflow: Room"
    bridge.groups.append(
        {"id": 7, "friendly_name": "Lightflow: Room (2)", "members": []}
    )
    _, members, edit = await setup(bridge)
    await edit(members[:2])
    await edit(members[2:])
    assert [g["friendly_name"] for g in bridge.groups] == [
        "Lightflow: Room (2)",
        "Lightflow: Room (3)",
        "Lightflow: Room (4)",
    ]
    assert bridge.groups[0]["members"] == []


async def test_resume_cleanup_after_offline_member(hass, setup):
    bridge = Bridge("z2m", 2)
    entry, members, edit = await setup(bridge)
    await edit(members)
    request = bridge.request

    def fail_second(action, payload):
        if len(bridge.groups[0]["members"]) == 1:
            bridge.reject = "members/remove"
        request(action, payload)

    bridge.request = fail_second
    await edit(members, next(iter(entry.subentries)), optimize_zigbee_groups=False)
    assert len(bridge.groups[0]["members"]) == 1
    bridge.reject = None
    bridge.request = request
    await hass.config_entries.async_reload(entry.entry_id)
    await bridge.settle()
    assert not bridge.groups


async def test_disabled_group_does_not_replace_managed_route(hass, setup):
    bridge = Bridge("z2m", 2)
    _, members, edit = await setup(bridge)
    await edit(members)
    registry = er.async_get(hass)
    external = registry.async_get_or_create(
        "light", "mqtt", "7_light_z2m", disabled_by=er.RegistryEntryDisabler.USER
    )
    bridge.groups.append(
        {
            "id": 7,
            "friendly_name": "remote",
            "members": bridge.groups[0]["members"].copy(),
        }
    )
    bridge.calls.clear()
    bridge.send("groups", bridge.groups)
    await bridge.settle()
    assert not bridge.calls
    registry.async_update_entity(external.entity_id, disabled_by=None)
    await hass.async_block_till_done()
    await bridge.settle()
    assert [g["id"] for g in bridge.groups] == [7]


@pytest.mark.parametrize("interrupt", ["rename", "members/add", "members/remove"])
async def test_cleanup_after_lost_reply(hass, setup, interrupt):
    bridge = Bridge("z2m", 2)
    entry, members, edit = await setup(bridge)
    if interrupt == "members/remove":
        await edit(members)
    send = bridge.send

    def drop(suffix, data):
        if suffix == "response/group/" + interrupt:
            send("state", {"state": "offline"})
        else:
            send(suffix, data)

    bridge.send = drop
    if entry.subentries:
        await edit(members, next(iter(entry.subentries)), optimize_zigbee_groups=False)
    else:
        await edit(members)
    bridge.send = send
    assert bridge.groups
    await hass.config_entries.async_remove(entry.entry_id)
    assert not bridge.groups


async def test_online_inventory_confirms_removal_after_timeout(setup):
    bridge = Bridge("z2m", 2)
    entry, members, edit = await setup(bridge)
    await edit(members)
    send = bridge.send

    def drop_first_reply(suffix, data):
        if suffix == "response/group/members/remove":
            bridge.send = send
            manager = bridge.listeners["devices"].__self__
            # The retained update arrives before the pending request times out.
            asyncio.get_running_loop().call_later(
                0.01, manager.pending[2].set_exception, TimeoutError()
            )
        else:
            send(suffix, data)

    bridge.send = drop_first_reply
    await edit(members, next(iter(entry.subentries)), optimize_zigbee_groups=False)
    assert not bridge.groups

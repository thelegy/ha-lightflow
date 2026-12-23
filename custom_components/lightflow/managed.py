"""Reconcile dedicated Zigbee2MQTT groups against composite lamp membership."""

import asyncio
import json
import logging
import re
from copy import deepcopy
from itertools import count
from secrets import randbelow
from uuid import uuid4

from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store

from .const import CONF_MEMBERS, MANAGE_GROUPS, OPTIMIZE_GROUPS

_LOGGER = logging.getLogger(__name__)
_NATIVE = "hue_native_control"


def _devices(records):
    """Only use unambiguous light endpoints. Preserve bindings to remotes."""
    if not isinstance(records, list) or not records:
        raise ValueError
    lights = {}
    bound = set()
    for device in records:
        candidates = []
        for number, endpoint in device["endpoints"].items():
            for binding in endpoint["bindings"]:
                target = binding["target"]
                if target["type"] == "group":
                    bound.add(target["id"])
            inputs = endpoint["clusters"]["input"]
            if "genGroups" in inputs and "genOnOff" in inputs:
                candidates.append(
                    (
                        int(number),
                        "manuSpecificPhilips2" in inputs,
                        "genLevelCtrl" in inputs,
                    )
                )
        if len(candidates) == 1 and not device.get("disabled"):
            lights[device["ieee_address"]] = candidates[0]
    return lights, bound


class ManagedGroups:
    """One bridge. Serialize requests and verify both responses and inventories."""

    def __init__(self, hass, topic, records, save, composites, titles, refresh):
        self.hass = hass
        self.topic = topic
        self.records = records
        self.save = save
        self.composites = composites
        self.titles = titles
        self.refresh = refresh
        self.task = None
        self.changed = asyncio.Event()
        self.pending = None
        self.reset()

    @callback
    def reset(self):
        if self.task:
            self.task.cancel()
            self.task = None
        self.online = False
        self.devices = self.config = self.groups = None
        self.device_names = set()
        self.descriptions = {}
        self.markers = {}
        self.bound = set()
        self.failed = set()

    @callback
    def receive(self, message):
        kind = message.topic.removeprefix(f"{self.topic}/bridge/")
        try:
            data = json.loads(message.payload)
            if kind.startswith("response/"):
                if self.pending and isinstance(data, dict):
                    transaction, action, future = self.pending
                    if (
                        kind == f"response/group/{action}"
                        and data.get("transaction") == transaction
                        and not future.done()
                    ):
                        future.set_result(data)
                return
            if kind == "state":
                self.online = data["state"] == "online"
                if not self.online:
                    # Wait for the bridge to republish its inventories on restart.
                    self.reset()
            elif kind == "info":
                if not isinstance(data["config"].get("devices"), dict):
                    raise ValueError
                # Keep only protocol preferences, never the full bridge config.
                self.descriptions = {
                    str(k): v.get("description")
                    for k, v in data["config"].get("groups", {}).items()
                }
                self.config = {
                    key: {
                        str(k)
                        for k, v in data["config"].get(key, {}).items()
                        if v.get(_NATIVE) is True
                    }
                    for key in ("devices", "groups")
                }
            elif kind == "devices":
                self.devices, self.bound = _devices(data)
                self.device_names = {
                    d["friendly_name"] for d in data if d.get("friendly_name")
                }
            elif kind == "groups":
                if not isinstance(data, list):
                    raise ValueError
                groups = {}
                for group in data:
                    number = group["id"]
                    if (
                        type(number) is not int
                        or number <= 0
                        or number in groups
                        or not group["friendly_name"]
                    ):
                        raise ValueError
                    members = {
                        (m["ieee_address"], int(m["endpoint"]))
                        for m in group["members"]
                    }
                    if len(members) != len(group["members"]) or any(
                        not re.fullmatch("0x[0-9a-f]{16}", address)
                        for address, _ in members
                    ):
                        raise ValueError
                    groups[number] = (
                        group["friendly_name"],
                        members,
                        bool(group.get("scenes")),
                    )
                self.markers = {g["id"]: g.get("description") for g in data}
                self.groups = groups
        except (KeyError, ValueError, TypeError, AttributeError):
            if kind == "state":
                self.online = False
            elif kind in ("groups", "devices", "info"):
                setattr(self, "config" if kind == "info" else kind, None)
            else:
                return
        self.refresh()
        self.reconcile()

    @callback
    def reconcile(self):
        self.changed.set()
        if self.ready and (not self.task or self.task.done()):
            self.task = self.hass.async_create_background_task(
                self._run(), f"Lightflow groups {self.topic}", eager_start=False
            )

    @property
    def ready(self):
        return (
            self.online
            and self.devices is not None
            and self.groups is not None
            and self.config is not None
        )

    def _protocol(self, address):
        _endpoint, capable, dimmer = self.devices[address]
        native = address in self.config["devices"]
        if native and not capable:
            return None
        return native, dimmer

    def compatible(self, number):
        if not self.ready or number not in self.groups:
            return False
        _, members, _ = self.groups[number]
        native = str(number) in self.config["groups"]
        for address, endpoint in members:
            if address not in self.devices or self.devices[address][0] != endpoint:
                return False
            protocol = self._protocol(address)
            if protocol is None or protocol[0] != native:
                return False
        return True

    def _name(self, owner, number):
        """Keep MQTT topics readable and distinct from other devices and groups."""
        uid, native, dimmer = owner.split(":")
        title = re.sub(r"[+#/\x00-\x1f\x7f-\x9f]+", " ", self.titles[uid])
        title = " ".join(title.split()) or "Lamp"
        suffix = (
            " (Hue)" if native == "True" else " (Switch)" if dimmer == "False" else ""
        )
        base = f"Lightflow: {title}{suffix}"
        taken = (
            self.device_names
            | {group[0] for key, group in self.groups.items() if key != number}
            | {name for name, record in self.records.items() if record["id"] != number}
        )
        if base not in taken:
            return base
        return next(name for i in count(2) if (name := f"{base} ({i})") not in taken)

    def _identity(self, number, name, record):
        """Only an empty, randomly named staging group may lack its marker."""
        actual, members, scenes = self.groups[number]
        if scenes or number in self.bound or number != record["id"]:
            return False
        marker = record["marker"]
        if actual == name == record.get("staging") and not members:
            return self.markers.get(number) in (None, marker)
        return (
            self.markers.get(number) == marker
            and self.descriptions.get(str(number)) == marker
            and (
                actual == name
                or not any(group[0] == name for group in self.groups.values())
            )
        )

    def owned(self, number):
        if not self.ready or number not in self.groups:
            return None
        name, members, _ = self.groups[number]
        record = self.records.get(name)
        if (
            record
            and self._identity(number, name, record)
            and sorted(map(list, members)) == record["members"]
        ):
            return record
        return None

    def _enabled(self, number):
        registry = er.async_get(self.hass)
        entity_id = registry.async_get_entity_id(
            "light", "mqtt", f"{number}_light_{self.topic}"
        )
        return entity_id and not registry.async_get(entity_id).disabled

    def desired(self):
        """Share exact subsets across composites. Reuse matching external groups."""
        wanted = {}
        for uid, addresses in self.composites.items():
            buckets = {}
            for address in addresses:
                if address in self.devices and (protocol := self._protocol(address)):
                    buckets.setdefault(protocol, set()).add(
                        (address, self.devices[address][0])
                    )
            for (native, dimmer), members in buckets.items():
                if len(members) < 2:
                    continue
                if any(
                    name not in self.records
                    and not any(r["id"] == number for r in self.records.values())
                    and current == members
                    and self.compatible(number)
                    and self._enabled(number)
                    for number, (name, current, _) in self.groups.items()
                ):
                    continue
                key = (native, tuple(sorted(members)))
                wanted.setdefault(key, []).append(f"{uid}:{native}:{dimmer}")
        return wanted

    async def _request(self, action, **payload):
        from homeassistant.components import mqtt

        transaction = uuid4().hex
        future = self.hass.loop.create_future()
        self.pending = transaction, action, future
        try:
            async with asyncio.timeout(15):
                await mqtt.async_publish(
                    self.hass,
                    f"{self.topic}/bridge/request/group/{action}",
                    json.dumps({**payload, "transaction": transaction}),
                    retain=False,
                )
                response = await future
                if response.get("status") != "ok":
                    raise HomeAssistantError(response.get("error", "Request failed"))
                return response["data"]
        finally:
            if self.pending and self.pending[0] == transaction:
                self.pending = None

    async def _wait(self, predicate):
        # A response and the corresponding retained update may arrive in either order.
        async with asyncio.timeout(15):
            while self.ready and not predicate():
                self.changed.clear()
                await self.changed.wait()

    def _assign(self):
        wanted = self.desired()
        # Match existing membership first, then reuse a composite's group on edits.
        assigned = {}
        for exact in (True, False):
            for name, record in self.records.items():
                if name in assigned:
                    continue
                for key, owners in wanted.items():
                    native, members = key
                    if record["native"] == native and (
                        record["target"] == list(map(list, members))
                        if exact
                        else record["owner"] in owners
                    ):
                        assigned[name] = (
                            key,
                            record["owner"] if record["owner"] in owners else owners[0],
                        )
                        del wanted[key]
                        break
        return assigned, wanted

    async def _step(self):
        """Apply one change, then plan again from the latest bridge inventory."""
        assigned, wanted = self._assign()
        for name, record in list(self.records.items()):
            number = record["id"]
            if number not in self.groups:
                if record["owner"] in self.failed:
                    continue
                self.failed.discard(name)
                del self.records[name]
                await self.save()
                return
            if not self._identity(number, name, record):
                _LOGGER.warning(
                    "Cannot verify ownership of %s on %s, skipping repair",
                    name,
                    self.topic,
                )
                continue
            actual, members, _ = self.groups[number]
            # After an interrupted write accept only its exact intended result.
            if actual != name and actual == record.get("renaming"):
                self.failed.discard(name)
                record.pop("renaming")
                record.pop("staging", None)
                self.records[actual] = self.records.pop(name)
                await self.save()
                return
            if sorted(map(list, members)) == record.get("pending_members"):
                self.failed.discard(name)
                record["members"] = record.pop("pending_members")
                await self.save()
                self.refresh()
                return
            if name in self.failed:
                continue
            if name not in assigned and not self.owned(number):
                continue
            # Partial device inventories are common during startup. Missing
            # capabilities must not turn a configured group into a deletion.
            if any(
                address in self.composites.get(record["owner"].split(":", 1)[0], ())
                and (address not in self.devices or self._protocol(address) is None)
                for address, _ in record["target"]
            ):
                continue
            self.current = name
            if name not in assigned:
                # Z2M bulk removal can fail midway. Checkpoint each endpoint.
                if self.groups[number][1]:
                    await self._change_member(name, record, set())
                    return
                await self._request("remove", id=name)
                del self.records[name]
                await self.save()
                await self._wait(lambda number=number: number not in self.groups)
                return
            if not await self._update(name, record, assigned[name]):
                return
        for (native, target), owners in wanted.items():
            self.current = owners[0]
            if self.current in self.failed:
                continue
            await self._create(native, target)
            return
        return True

    async def _update(self, name, record, assignment):
        """Return True when no bridge write is needed."""
        (native, target), owner = assignment
        number = record["id"]
        record.update(owner=owner, target=list(map(list, target)))
        actual, current, _ = self.groups[number]
        marker = record["marker"]
        options = {}
        if self.descriptions.get(str(number)) != marker:
            options["description"] = marker
        if native != (str(number) in self.config["groups"]):
            options[_NATIVE] = native
        if options:
            await self._request("options", id=actual, options=options)
            await self._wait(
                lambda: (
                    self.descriptions.get(str(number)) == marker
                    and (str(number) in self.config["groups"]) == native
                )
            )
            return
        desired_name = self._name(owner, number)
        if actual != desired_name:
            record["renaming"] = desired_name
            await self.save()
            if (
                not self.ready
                or self.groups.get(number, (None,))[0] != actual
                or not self._identity(number, name, record)
            ):
                return
            await self._request("rename", **{"from": actual, "to": desired_name})
            await self._wait(
                lambda: (
                    number not in self.groups or self.groups[number][0] == desired_name
                )
            )
            if not self.ready or number not in self.groups:
                return
        record.pop("renaming", None)
        if name != desired_name:
            record.pop("staging", None)
            self.records[desired_name] = self.records.pop(name)
            await self.save()
            return
        if actual != desired_name:
            return
        if current != set(target):
            await self._change_member(name, record, set(target))
            return
        # Recover an update applied by the bridge before a lost response.
        if record["members"] != record["target"]:
            record["members"] = record["target"]
            await self.save()
            self.refresh()
        return True

    async def _change_member(self, name, record, target):
        number = record["id"]
        current = self.groups[number][1]
        remove = current - target
        add = target - current
        address, endpoint = min(remove or add)
        record["pending_members"] = sorted(map(list, current ^ {(address, endpoint)}))
        await self.save()
        if (
            not self.ready
            or number not in self.groups
            or self.groups[number][:2] != (name, current)
            or not self._identity(number, name, record)
        ):
            return
        await self._request(
            "members/remove" if remove else "members/add",
            group=name,
            device=address,
            endpoint=endpoint,
            skip_disable_reporting=True,
        )
        await self._wait(
            lambda: number not in self.groups or self.groups[number][1] != current
        )

    async def _create(self, native, target):
        token = uuid4().hex
        name = f"Lightflow pending {token}"
        # Avoid IDs referenced by a remote even if absent from the group list.
        start = randbelow(0xFFF6)
        for offset in range(0xFFF6):
            number = 1 + (start + offset) % 0xFFF6
            if number not in self.bound and number not in self.groups:
                break
        else:
            raise HomeAssistantError("No free Zigbee group ID")
        # Persist the identity before publishing, so a lost response
        # or reload does not strand a newly created group.
        self.records[name] = {
            "id": number,
            "staging": name,
            "marker": f"Managed by Lightflow ({token})",
            "owner": self.current,
            "native": native,
            "members": [],
            "target": list(map(list, target)),
        }
        await self.save()
        if not self.ready or number in self.bound or number in self.groups:
            return
        data = await self._request("add", friendly_name=name, id=number)
        if (
            not isinstance(data, dict)
            or data.get("friendly_name") != name
            or data.get("id") != number
        ):
            raise HomeAssistantError("Unexpected group identity")
        await self._wait(lambda: number in self.groups)

    async def subscribe(self, on_groups):
        from homeassistant.components import mqtt

        subscriptions = []
        try:
            for suffix in ("response/group/#", "state", "info", "devices", "groups"):
                subscriptions.append(
                    await mqtt.async_subscribe(
                        self.hass,
                        f"{self.topic}/bridge/{suffix}",
                        on_groups if suffix == "groups" else self.receive,
                    )
                )
        except BaseException:
            for unsubscribe in subscriptions:
                unsubscribe()
            raise
        return subscriptions

    async def cleanup(self):
        """Use fresh inventories on hub deletion, after normal subscriptions stop."""
        subscriptions = []
        try:
            async with asyncio.timeout(20):
                subscriptions = await self.subscribe(self.receive)
                while not self.ready:
                    self.changed.clear()
                    await self.changed.wait()
                if self.task:
                    await asyncio.shield(self.task)
        except (TimeoutError, HomeAssistantError):
            _LOGGER.warning("Unable to finish Zigbee group cleanup on %s", self.topic)
        finally:
            self.reset()
            for unsubscribe in subscriptions:
                unsubscribe()

    async def _run(self):
        while self.ready:
            self.changed.clear()
            try:
                if await self._step():
                    return
                self.refresh()
            except (TimeoutError, HomeAssistantError, KeyError, TypeError) as err:
                _LOGGER.warning(
                    "Zigbee group request failed on %s for %s: %s",
                    self.topic,
                    self.current,
                    err,
                )
                self.failed.add(self.current)


async def managers(hass, entry, sources, refresh, *, remove=False):
    """Retain ownership across reloads, even when the last light is deselected."""
    store = Store(hass, 1, f"lightflow.managed_groups.{entry.entry_id}")
    records = await store.async_load() or {}
    lock = asyncio.Lock()

    async def save():
        async with lock:
            await store.async_save(
                deepcopy({topic: groups for topic, groups in records.items() if groups})
            )

    titles = {sub.subentry_id: sub.title for sub in entry.subentries.values()}
    plans = {topic: {} for topic in records}
    if not remove and entry.data.get(MANAGE_GROUPS):
        for topic, addresses in sources.items():
            plans[topic] = {
                sub.subentry_id: [
                    addresses[k] for k in sub.data[CONF_MEMBERS] if k in addresses
                ]
                for sub in entry.subentries.values()
                if sub.data.get(OPTIMIZE_GROUPS, True)
            }
    return {
        topic: ManagedGroups(
            hass, topic, records.setdefault(topic, {}), save, plan, titles, refresh
        )
        for topic, plan in plans.items()
    }

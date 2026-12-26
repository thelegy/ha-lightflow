"""Use Zigbee2MQTT group lights for matching hub outputs."""

import asyncio
import json
import logging
import re
from contextlib import suppress

from homeassistant.components import light
from homeassistant.const import EntityCapabilityAttribute
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.singleton import singleton
from homeassistant.helpers.storage import Store

from .entity_ids import physical_ids
from .managed import managers
from .output import Color, async_send, available, can_fade, is_binary

# Zigbee2MQTT discovery IDs are independent of friendly names and HA renames.
_LOGGER = logging.getLogger(__name__)
_LIGHT = re.compile(r"(0x[0-9a-f]{16}|[1-9][0-9]*)_light_([^+#\x00]+)")
_STORAGE = "lightflow.zigbee_groups"


@singleton(_STORAGE)
def _store(hass):
    """Share delayed visibility saves across hub reloads."""
    return Store(hass, 1, _STORAGE)


def is_zigbee_group(entity):
    """Recognize a group even before the retained bridge inventory arrives."""
    return bool(
        entity
        and entity.platform == "mqtt"
        and (match := _LIGHT.fullmatch(entity.unique_id))
        and match[1].isdigit()
    )


def _accepts_color(state, color):
    """Only route commands the group light can transport unchanged."""
    if color is None:
        return True
    attrs = state.attributes
    modes = attrs.get(light.ATTR_SUPPORTED_COLOR_MODES)
    if isinstance(color, int) and light.color_temp_supported(modes):
        low = attrs.get(light.ATTR_MIN_COLOR_TEMP_KELVIN, light.DEFAULT_MIN_KELVIN)
        high = attrs.get(light.ATTR_MAX_COLOR_TEMP_KELVIN, light.DEFAULT_MAX_KELVIN)
        return low <= color <= high
    return light.color_supported(modes)


class ZigbeeGroups:
    """Track complete groups and share a service call across their controllers."""

    def __init__(self, hass: HomeAssistant, members: set[str]):
        self.hass = hass
        self.registry = er.async_get(hass)
        self.members = members
        self.inventory = {}
        self.groups = {}
        self.pending = {}
        self.hidden = set()
        self.store = _store(hass)

    async def async_setup(self, entry):
        # Older releases hid every usable group, including user-created ones.
        self.hidden = set(await self.store.async_load() or ())
        self._restore()
        entry.async_on_unload(self._restore)
        entry.async_on_unload(self._close)
        sources = {}
        for key, member in physical_ids(entry).items():
            source = self.registry.async_get(member)
            if (
                source
                and source.platform == "mqtt"
                and source.domain == "light"
                and (match := _LIGHT.fullmatch(source.unique_id))
                and not match[1].isdigit()
            ):
                sources.setdefault(match[2], {})[key] = match[1]
        self.managed = await managers(self.hass, entry, sources, self._sync)
        topics = set(sources) | set(self.managed)
        if topics and "mqtt" in self.hass.config.components:
            # MQTT is optional. Its dependencies need not be installed.
            from homeassistant.components import mqtt

            async def connection(connected):
                if not connected:
                    self._close()
                    return
                # HA restores successful subscriptions on reconnect. Retry only
                # topics that were missed while the MQTT client was starting.
                for topic in topics.copy():
                    try:
                        if manager := self.managed.get(topic):
                            subscriptions = await manager.subscribe(self._received)
                        else:
                            subscriptions = [
                                await mqtt.async_subscribe(
                                    self.hass, f"{topic}/bridge/groups", self._received
                                )
                            ]
                    except HomeAssistantError as err:
                        _LOGGER.warning(
                            "Unable to subscribe to %s groups: %s", topic, err
                        )
                        continue
                    for unsubscribe in subscriptions:
                        entry.async_on_unload(unsubscribe)
                    topics.remove(topic)

            entry.async_on_unload(
                mqtt.async_subscribe_connection_status(self.hass, connection)
            )
            if await mqtt.async_wait_for_mqtt_client(self.hass):
                await connection(True)
        entry.async_on_unload(
            self.hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, self._changed)
        )
        self._sync()

    @callback
    def _restore(self):
        for uid in self.hidden:
            entity = self.registry.async_get(uid)
            if entity and entity.hidden_by is er.RegistryEntryHider.INTEGRATION:
                self.registry.async_update_entity(entity.entity_id, hidden_by=None)
        if self.hidden:
            self.hidden.clear()
            self.store.async_delay_save(lambda: sorted(self.hidden), 1)

    @callback
    def _close(self):
        for manager in self.managed.values():
            manager.reset()
        self.inventory.clear()
        self._sync()

    @callback
    def _changed(self, event):
        data = event.data
        if data["entity_id"].startswith("light.") and (
            data["action"] != "update"
            or {"entity_id", "unique_id", "disabled_by"} & data["changes"].keys()
        ):
            self._sync()
            for manager in self.managed.values():
                manager.reconcile()

    @callback
    def _received(self, message):
        topic = message.topic.removesuffix("/bridge/groups")
        groups = {}
        try:
            records = json.loads(message.payload)
            if not isinstance(records, list):
                raise TypeError
            for record in records:
                number = record["id"]
                if type(number) is not int or number <= 0 or number in groups:
                    raise ValueError
                addresses = [m["ieee_address"] for m in record["members"]]
                if not all(
                    isinstance(a, str) and re.fullmatch(r"0x[0-9a-f]{16}", a)
                    for a in addresses
                ):
                    raise ValueError
                groups[number] = addresses
        except (ValueError, KeyError, TypeError):
            groups.clear()
        self.inventory[topic] = groups
        if manager := self.managed.get(topic):
            manager.receive(message)
        else:
            self._sync()

    def _sync(self):
        routes = {}
        lookup = self.registry.async_get_entity_id
        for topic, groups in self.inventory.items():
            for number, addresses in groups.items():
                group = lookup("light", "mqtt", f"{number}_light_{topic}")
                if not group or group in self.members or not addresses:
                    continue
                members = frozenset(
                    lookup("light", "mqtt", f"{address}_light_{topic}")
                    for address in addresses
                )
                if len(members) != len(addresses) or not members <= self.members:
                    continue
                entity = self.registry.async_get(group)
                if entity.disabled:
                    continue
                if manager := self.managed.get(topic):
                    if not manager.compatible(number):
                        continue
                    if record := manager.owned(number):
                        if not entity.hidden:
                            self.registry.async_update_entity(
                                group, hidden_by=er.RegistryEntryHider.INTEGRATION
                            )
                            self.hidden.add(entity.id)
                            self.store.async_delay_save(lambda: sorted(self.hidden), 1)
                        if record["members"] != record["target"]:
                            continue
                    elif any(r["id"] == number for r in manager.records.values()):
                        continue
                routes[group] = members
        self.groups = dict(sorted(routes.items(), key=lambda item: -len(item[1])))

    def _matching_groups(self, durations, fading, binary, color):
        """Prefer the largest complete group and never send twice to a member."""
        remaining = set(durations)
        for group, members in self.groups.items():
            if len(members) < 2 or not members <= remaining:
                continue
            times = [durations[m] for m in members]
            if max(times) - min(times) >= 0.001:
                continue
            state = self.hass.states.get(group)
            if not available(state):
                continue
            reported = state.attributes.get(EntityCapabilityAttribute.GROUP_ENTITIES)
            if reported is not None and set(reported) != members:
                continue
            if (
                can_fade(self.hass, group) == fading
                and is_binary(self.hass, group) == binary
                and _accepts_color(state, color)
            ):
                remaining -= members
                yield group, members, min(times)

    async def async_send(
        self,
        member: str,
        level: int,
        color: Color | None,
        duration: float,
        context: Context,
    ):
        """Collect sibling writes for one event loop turn, never wait on a lock."""
        if not context.parent_id or not self.groups:
            return await async_send(self.hass, member, level, color, duration, context)
        # Controllers sample the same manual fade a few microseconds apart.
        fading = can_fade(self.hass, member)
        binary = is_binary(self.hass, member)
        tint = ("xy", color["x"], color["y"]) if isinstance(color, dict) else color
        key = (context.parent_id, level, tint, fading, binary)
        batch = self.pending.setdefault(key, ({}, {}))
        durations, tasks = batch
        durations[member] = duration
        try:
            await asyncio.sleep(0)
            if self.pending.get(key) is batch:
                del self.pending[key]
                for group, members, fade in self._matching_groups(
                    durations, fading, binary, color
                ):
                    task = self.hass.async_create_task(
                        async_send(self.hass, group, level, color, fade, context)
                    )
                    for sibling in members:
                        tasks[sibling] = task
            if task := tasks.get(member):
                try:
                    return await asyncio.shield(task)
                except (HomeAssistantError, TimeoutError):
                    pass
        except asyncio.CancelledError:
            # The group may already own this output, even if cancellation
            # arrived at sleep(0). Keep the controller locked until it settles.
            if task := tasks.get(member):
                drain = asyncio.gather(task, return_exceptions=True)
                while not drain.done():
                    with suppress(asyncio.CancelledError):
                        await asyncio.shield(drain)
            raise
        finally:
            durations.pop(member, None)
            if not durations and self.pending.get(key) is batch:
                del self.pending[key]
        await async_send(self.hass, member, level, color, duration, context)

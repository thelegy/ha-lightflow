"""Home Assistant light entity and subscriptions for one virtual lamp."""

import asyncio
from typing import Any

from homeassistant.components.group.light import LightGroup
from homeassistant.components.light import (
    EFFECT_OFF,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.components.light import LightServiceArgument as Arg
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import (
    Context,
    Event,
    EventStateChangedData,
    HomeAssistant,
    ServiceCall,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.restore_state import (
    ExtraStoredData,
    RestoredExtraData,
    RestoreEntity,
)

from .animations.library import LIBRARY
from .animations.playback import Playback
from .const import (
    CONF_DEFAULT_TRANSITION,
    CONF_MAPPINGS,
    CONF_MEMBERS,
    CONF_RAW_NAMES,
    DEFAULT_TRANSITION,
    DOMAIN,
    HUB,
    SCENES,
    wrapper_id,
)
from .controller import Controller
from .curves import CURVES
from .entity_ids import physical_ids
from .names import source_name
from .output import available, member_kind
from .runtime import ENGINE
from .zigbee import ZigbeeGroups

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[Controller | dict[str, Controller]],
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Each physical output has one controller, shared by all groups."""
    if entry.unique_id != HUB:
        lamp = LightflowLight(hass, entry.entry_id, entry.title, entry.data)
        entry.runtime_data = lamp.controller
        async_add_entities([lamp])
        return

    registry = er.async_get(hass)
    devices = dr.async_get(hass)
    wrappers = {}
    groups = ZigbeeGroups(hass, set(physical_ids(entry).values()))
    await groups.async_setup(entry)
    for member, physical in physical_ids(entry).items():
        source = registry.async_get(physical)
        device = (
            devices.async_get(source.device_id) if source and source.device_id else None
        )
        if device and (device.name_by_user or device.name):
            name = None
        elif source:
            name = source_name(source, member)
            if source.name and source.name != entry.data.get(CONF_RAW_NAMES, {}).get(
                source.id
            ):
                name = source.name
        else:
            state = hass.states.get(member)
            name = state.name if state else member.split(".", 1)[1].replace("_", " ")
        wrappers[member] = LightflowLight(
            hass,
            wrapper_id(entry.entry_id, member),
            name,
            {**entry.data, CONF_MEMBERS: [physical]},
        )
        wrappers[member].controller.send = groups.async_send
        wrappers[member].device_entry = device
        wrappers[member].entity_id = (
            member
            if member != physical
            else f"light.{member.split('.', 1)[1]}_lightflow"
        )
    active = {w.unique_id for w in wrappers.values()}
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if not entity.config_subentry_id and entity.unique_id not in active:
            registry.async_remove(entity.entity_id)
    entry.runtime_data = {m: w.controller for m, w in wrappers.items()}
    async_add_entities(list(wrappers.values()))
    missing = set()
    for sub in entry.subentries.values():
        members = {m: wrappers[m] for m in sub.data[CONF_MEMBERS]}
        ids = {
            m: registry.async_get_entity_id("light", DOMAIN, w.unique_id)
            for m, w in members.items()
        }
        missing.update(members[m].unique_id for m, i in ids.items() if not i)
        group = CompositeLight(
            sub,
            members,
            ids,
            entry.data.get(CONF_DEFAULT_TRANSITION, DEFAULT_TRANSITION),
        )
        async_add_entities([group], config_subentry_id=sub.subentry_id)

    @callback
    def registry_changed(event):
        data = event.data
        renamed = data["action"] == "update" and "entity_id" in data["changes"]
        if renamed or (missing and data["action"] == "create"):
            entity = registry.async_get(data["entity_id"])
            if (
                entity
                and entity.config_entry_id == entry.entry_id
                and not entity.config_subentry_id
                and (renamed or entity.unique_id in missing)
            ):
                hass.config_entries.async_schedule_reload(entry.entry_id)

    entry.async_on_unload(
        hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, registry_changed)
    )


async def async_play_animation(
    hass,
    entities,
    collection,
    animation,
    *,
    context,
    key=None,
    speed=1,
    transition=None,
    brightness=None,
):
    """Plan a single timeline in composite order, even for an effect picker call."""
    selection = {}
    for entity in sorted(entities, key=lambda e: e.entity_id):
        if isinstance(entity, CompositeLight):
            for member, wrapper in entity.wrappers.items():
                # Only lightflow.animate keeps offline members in its timeline.
                if (key is None or collection is None) and not wrapper.available:
                    continue
                if (
                    wrapper.hass
                    and member_kind(hass, wrapper.controller.members[0]) == "fade"
                ):
                    # Presets use each wrapper's own brightness, including on restore.
                    mapping = (
                        entity.mappings.get(member, {})
                        if collection and entity.mappings
                        else None
                    )
                    selection.setdefault(wrapper, mapping)
        elif any(member_kind(hass, m) == "fade" for m in entity.controller.members):
            selection.setdefault(entity, None)
    if collection is None and not selection:
        return
    if key is None:
        for wrapper in selection:
            wrapper.command_number += 1
    targets = {w.controller: mapping for w, mapping in selection.items()}
    playback = Playback(hass.data[LIBRARY], targets, key, speed)
    if brightness is not None:
        playback.levels = dict.fromkeys(targets, brightness / 255)
    await playback.start(collection, animation, context, transition=transition)


async def _select_effect(entity, effect, kwargs):
    if effect in SCENES:
        collection, animation = None, effect
    else:
        try:
            collection, animation = entity.hass.data[LIBRARY].effects[effect]
        except KeyError as err:
            raise ServiceValidationError(f"Unknown Lightflow effect: {effect}") from err
    await async_play_animation(
        entity.hass,
        [entity],
        collection,
        animation,
        context=entity._context,
        transition=kwargs.get(Arg.TRANSITION),
        brightness=kwargs.get(Arg.BRIGHTNESS),
    )


class CompositeLight(LightGroup):
    """Use HA group state and apply this group's curves to brightness commands."""

    def __init__(self, sub, members, ids, default_transition):
        self.default_transition = default_transition
        super().__init__(
            sub.subentry_id, sub.title, [i for i in ids.values() if i], False
        )
        self.wrappers = members
        self.ids = ids
        self.mappings = sub.data.get(CONF_MAPPINGS, {})
        self._ramp = None
        self._mapping_lock = asyncio.Lock()
        self._ramp_commands: dict[str, int] = {}

    async def _async_effect_command(self, *, offline_only=False, **kwargs):
        # HA skips offline members and turns Effect Off into a plain turn_on
        # for fixed lights. Only send effect controls to playback owners.
        stopping = (
            kwargs.get(Arg.EFFECT) == EFFECT_OFF or kwargs.get(Arg.BRIGHTNESS) == 0
        )
        calls = []
        for wrapper in self.wrappers.values():
            if not wrapper.hass or (offline_only and wrapper.available):
                continue
            controller = wrapper.controller
            if controller.playback or (stopping and controller.pending_animation):
                wrapper.async_set_context(self._context)
                calls.append(wrapper.async_turn_on(**kwargs))
        await asyncio.gather(*calls)
        return bool(calls)

    async def async_turn_off(self, **kwargs):
        await self._async_effect_command(offline_only=True, brightness=0, **kwargs)
        if self.mappings and kwargs.get(Arg.TRANSITION, self.default_transition):
            await self.async_turn_on(**kwargs, brightness=0)
            return
        self._ramp = None
        await super().async_turn_off(**kwargs)

    async def async_turn_on(self, **kwargs):
        effect = kwargs.get(Arg.EFFECT)
        if effect == EFFECT_OFF:
            if kwargs.keys() <= {Arg.EFFECT, Arg.TRANSITION}:
                self._ramp = None
                await self._async_effect_command(**kwargs)
                return
            await self._async_effect_command(offline_only=True, effect=EFFECT_OFF)
        elif effect is not None:
            # One timeline for every fading member. An explicit brightness
            # alongside a preset still controls the other members.
            if effect in SCENES and Arg.BRIGHTNESS in kwargs:
                fixed = {
                    m: i
                    for m, i in self.ids.items()
                    if not self.wrappers[m].effect_list
                }
                if fixed:
                    kwargs.pop(Arg.EFFECT)
                    await asyncio.gather(
                        self._async_brightness(fixed, kwargs.copy()),
                        _select_effect(self, effect, kwargs),
                    )
                    return
            self._ramp = None
            await _select_effect(self, effect, kwargs)
            return
        # Adjust the effect before any custom scene mapping. A mapped
        # zero here would stop playback on a temporarily dark member.
        elif (
            kwargs.get(Arg.BRIGHTNESS)
            and kwargs.keys() <= {Arg.BRIGHTNESS, Arg.TRANSITION}
            and await self._async_effect_command(**kwargs)
        ):
            self._ramp = None
            return
        if not self.mappings or Arg.BRIGHTNESS not in kwargs:
            self._ramp = None
            await super().async_turn_on(**kwargs)
            return
        await self._async_brightness(self.ids, kwargs)

    async def _async_brightness(self, ids, kwargs):
        start = self.hass.loop.time()
        async with self._mapping_lock:
            duration = kwargs.get(Arg.TRANSITION, self.default_transition)
            numbers = {m: w.command_number for m, w in self.wrappers.items()}
            # Reuse the logical ramp only while every wrapper still follows it.
            plan = await self.hass.data[ENGINE].request(
                {
                    "type": "map",
                    "mappings": [self.mappings.get(m, {}) for m in ids],
                    "now": start,
                    "from": (self.brightness or 0) / 255 if self.is_on else 0,
                    "to": kwargs[Arg.BRIGHTNESS] / 255,
                    "duration": duration,
                    "previous": self._ramp if numbers == self._ramp_commands else None,
                }
            )
            self._ramp = plan["ramp"]
            self._ramp_commands = {m: n + 1 for m, n in numbers.items()}
            # Keep wrapper fades aligned with the absolute switch deadlines.
            kwargs[Arg.TRANSITION] = max(0, duration - (self.hass.loop.time() - start))
            calls = []
            for (m, entity_id), target in zip(
                ids.items(), plan["targets"], strict=True
            ):
                wrapper = self.wrappers[m]
                if not entity_id or wrapper.command_number != numbers[m]:
                    continue
                brightness = target["brightness"]
                crossing = target["switchAt"]
                if crossing is not None and wrapper.hass and wrapper.available:
                    wrapper.async_set_context(self._context)
                    calls.append(wrapper.async_switch_at(brightness, crossing))
                    continue
                # HA rewrites zero brightness as turn_off, dropping Effect Off.
                if (
                    not brightness
                    and kwargs.get(Arg.EFFECT) == EFFECT_OFF
                    and wrapper.hass
                    and wrapper.available
                    and wrapper.effect_list
                ):
                    wrapper.async_set_context(self._context)
                    calls.append(wrapper.async_turn_on(**{**kwargs, Arg.BRIGHTNESS: 0}))
                    continue
                calls.append(
                    self.hass.services.async_call(
                        "light",
                        "turn_on",
                        {**kwargs, "brightness": brightness, "entity_id": entity_id},
                        blocking=True,
                        context=self._context,
                    )
                )
            await asyncio.gather(*calls)


class LightflowLight(LightEntity, RestoreEntity):
    """Report logical light state independently of physical transition echoes."""

    _attr_should_poll = False

    def __init__(self, hass, unique_id, name, data):
        self._attr_unique_id = unique_id
        self._attr_has_entity_name = name is None
        self._attr_name = name
        self.command_number = 0
        self.controller = Controller(hass, data, self._publish)
        self._update_capabilities(hass)

    def _update_capabilities(self, hass: HomeAssistant) -> None:
        self._attr_supported_features = LightEntityFeature.TRANSITION
        self._attr_effect_list = None
        (
            outputs,
            self._attr_supported_color_modes,
            self._attr_min_color_temp_kelvin,
            self._attr_max_color_temp_kelvin,
        ) = self.controller.observations()
        if any(m["kind"] == "fade" for m in outputs):
            self._attr_supported_features |= LightEntityFeature.EFFECT
            self._attr_effect_list = [EFFECT_OFF, *SCENES, *hass.data[LIBRARY].effects]

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        controller = self.controller
        self.async_on_remove(
            async_dispatcher_connect(self.hass, LIBRARY, self._effects_changed)
        )
        self._update_capabilities(self.hass)
        stored = await self.async_get_last_extra_data()
        data = stored.as_dict() if stored else None
        scene = data.get("scene") if data else None
        resume = bool(scene and scene["preset"] in SCENES)
        if any(controller.curve_ids):
            self.async_on_remove(
                async_dispatcher_connect(
                    self.hass, CURVES, controller.async_curve_changed
                )
            )
        watched = list(controller.members)
        if controller.circadian:
            watched.append("sun.sun")
        self.async_on_remove(
            async_track_state_change_event(self.hass, watched, self._state_changed)
        )
        controller.engine.controllers.add(controller)
        try:
            event = {"type": "refresh"}
            if data is not None:
                event = controller.restore(data, resume)
            await controller.async_update(event)
        except BaseException:
            await controller.async_close()
            raise
        if resume:
            library = self.hass.data[LIBRARY]
            runs = library.restoring.get(self.platform.config_entry.entry_id)
            group = (scene["key"], scene["preset"], scene["start"])
            if runs is None or (run := runs.get(group)) is None:
                run = Playback(library, {}, scene["key"], 1)
                if runs is not None:
                    runs[group] = run
            run.mappings[controller] = None
            if "level" in scene:
                run.levels[controller] = scene["level"]
            controller.pending_animation = run
            if runs is None:
                await run.async_restore(group)

    @callback
    def _effects_changed(self):
        self._update_capabilities(self.hass)
        self.async_write_ha_state()

    async def async_will_remove_from_hass(self) -> None:
        await self.controller.async_close()
        await super().async_will_remove_from_hass()

    @property
    def extra_restore_state_data(self) -> ExtraStoredData | None:
        data = self.controller.stored
        return RestoredExtraData(data) if data is not None else None

    async def _state_changed(self, event: Event[EventStateChangedData]) -> None:
        controller = self.controller
        member = event.data["entity_id"]
        old, new = event.data["old_state"], event.data["new_state"]
        if member == "sun.sun":
            await controller.async_update({"type": "sun"})
            return
        if available(old) != available(new):
            self._update_capabilities(self.hass)
            reason = "availability"
        elif new is None:
            return
        else:
            reason = "direct" if new.context.user_id else "report"
        await controller.async_update(
            {
                "type": "observe",
                "reason": reason,
                "id": str(controller.members.index(member)),
            }
        )

    def _publish(self, display, context: Context | None) -> None:
        if context is not None:
            self.async_set_context(context)
        controller = self.controller
        state = controller.state
        self._attr_available = any(
            available(self.hass.states.get(member)) for member in controller.members
        )
        scene = state["intent"]["scene"]
        self._attr_effect = scene["effect"] if scene else EFFECT_OFF
        level = display["level"]
        self._attr_brightness = max(1, round(255 * level)) if level else 0
        self._attr_is_on = bool(self._attr_brightness)
        self._attr_color_mode = ColorMode(display["mode"])
        color = display.get("color")
        if self._attr_color_mode == ColorMode.HS:
            self._attr_hs_color = tuple(color) if color else None
        elif self._attr_color_mode == ColorMode.COLOR_TEMP:
            self._attr_color_temp_kelvin = color
        self.async_write_ha_state()

    async def async_switch_at(self, brightness: int, crossing: float) -> None:
        """Keep the deadline on this manual request so later commands replace it."""
        self.command_number += 1
        self.controller.manual_version += 1
        await self.controller.async_update(
            {"type": "manual", "level": brightness / 255, "switchAt": crossing},
            self._context,
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        effect = kwargs.get(Arg.EFFECT)
        if effect is not None and effect != EFFECT_OFF:
            await _select_effect(self, effect, kwargs)
            return
        controller = self.controller
        self.command_number += 1
        controller.manual_version += 1
        pending = controller.pending_animation
        stop = effect == EFFECT_OFF or kwargs.get(Arg.BRIGHTNESS) == 0
        if stop or (pending and pending.dashboard):
            controller.pending_animation = None
        event = {"type": "manual", "stopScene": stop}
        if Arg.BRIGHTNESS in kwargs:
            event["level"] = kwargs[Arg.BRIGHTNESS] / 255
        if Arg.TRANSITION in kwargs:
            event["transition"] = kwargs[Arg.TRANSITION]
        if (
            color := kwargs.get(Arg.HS_COLOR) or kwargs.get(Arg.COLOR_TEMP_KELVIN)
        ) is not None:
            event["color"] = color
        await controller.async_update(event, self._context)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.async_turn_on(**kwargs, brightness=0)

    async def async_action(self, call: ServiceCall, now: float) -> None:
        """Translate the validated HA action into a single engine event."""
        if call.service == "play" and not self._attr_effect_list:
            return
        controller = self.controller
        data = call.data
        key = data["key"]
        if (pending := controller.pending_animation) and key == pending.key:
            controller.pending_animation = None
        if key == "manual":
            controller.manual_version += 1
        event = {
            "type": "pulse" if call.service == "play" else call.service,
            "key": key,
        }
        for field in ("source", "ttl", "sources", "wake"):
            if field in data:
                event[field] = data[field]
        if "brightness_pct" in data:
            event["level"] = data["brightness_pct"] / 100
        if "color_temp_kelvin" in data:
            event["color"] = data["color_temp_kelvin"]
        await controller.async_update(event, call.context, now=now)

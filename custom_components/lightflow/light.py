"""Home Assistant light entity and subscriptions for one virtual lamp."""

import asyncio
from math import isfinite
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
from homeassistant.util.color import color_temperature_to_hs, color_xy_to_hs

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
from .controller import Controller, sun_elevation
from .curves import CURVES
from .engine import XY, Frame, Layout, Track
from .entity_ids import physical_ids
from .names import source_name
from .output import available, can_fade, capabilities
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
    hass, entities, collection, animation, *, context, key=None, speed=1, seed=None
):
    """Plan a single timeline in composite order, even for an effect picker call."""
    selection = {}
    for entity in sorted(entities, key=lambda e: e.entity_id):
        if isinstance(entity, CompositeLight):
            for member, wrapper in entity.wrappers.items():
                # Only lightflow.animate keeps offline members in its timeline.
                if (key is None or collection is None) and not wrapper.available:
                    continue
                if wrapper.hass and can_fade(hass, wrapper.controller.members[0]):
                    # Presets use each wrapper's own brightness, including on restore.
                    mapping = (
                        (entity.layout, member)
                        if collection and entity.mappings
                        else None
                    )
                    selection.setdefault(wrapper, mapping)
        elif any(can_fade(hass, m) for m in entity.controller.members):
            selection.setdefault(entity, None)
    if collection is None and not selection:
        return
    if key is None:
        for wrapper in selection:
            wrapper.command_number += 1
    targets = {w.controller: mapping for w, mapping in selection.items()}
    playback = Playback(hass.data[LIBRARY], targets, key, speed)
    await playback.start(collection, animation, context, seed=seed)


async def _select_effect(entity, effect):
    if effect in SCENES:
        collection, animation = None, effect
    else:
        try:
            collection, animation = entity.hass.data[LIBRARY].effects[effect]
        except KeyError as err:
            raise ServiceValidationError(f"Unknown Lightflow effect: {effect}") from err
    await async_play_animation(
        entity.hass, [entity], collection, animation, context=entity._context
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
        self.layout = Layout(members, self.mappings)
        self._ramp: Track[float] | None = None
        self._ramp_commands: dict[str, int] = {}

    async def async_turn_off(self, **kwargs):
        if self.mappings and kwargs.get(Arg.TRANSITION, self.default_transition):
            await self.async_turn_on(**kwargs, brightness=0)
            return
        self._ramp = None
        await super().async_turn_off(**kwargs)

    async def async_turn_on(self, **kwargs):
        effect = kwargs.get(Arg.EFFECT)
        if effect == EFFECT_OFF:
            # HA skips offline entities when forwarding Off. Freeze their
            # current brightness just as we do for connected bulbs.
            for wrapper in self.wrappers.values():
                if wrapper.hass and not wrapper.available:
                    controller = wrapper.controller
                    if (
                        pending := controller.pending_animation
                    ) and pending.key == "scene":
                        controller.pending_animation = None
                    if controller.lamp.detach and controller.lamp.scene_key == "scene":
                        controller.lamp.manual(self.hass.loop.time(), effect=EFFECT_OFF)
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
                        self._async_brightness(fixed, kwargs),
                        _select_effect(self, effect),
                    )
                    return
            self._ramp = None
            await _select_effect(self, effect)
            return
        if not self.mappings or Arg.BRIGHTNESS not in kwargs:
            self._ramp = None
            await super().async_turn_on(**kwargs)
            return
        await self._async_brightness(self.ids, kwargs)

    async def _async_brightness(self, ids, kwargs):
        level = kwargs[Arg.BRIGHTNESS] / 255
        now = self.hass.loop.time()
        duration = kwargs.setdefault(Arg.TRANSITION, self.default_transition)
        start = (self.brightness or 0) / 255 if self.is_on else 0
        # HA reports the destination during a fade. Retarget from the current
        # group level so the relay still waits for the threshold crossing.
        if (
            self._ramp
            and now < self._ramp.start + self._ramp.duration
            and all(
                w.command_number == self._ramp_commands[m]
                for m, w in self.wrappers.items()
            )
        ):
            start, _ = self._ramp.sample(now)
        self._ramp = (
            Track(now, ((0, start), (duration, level)), loop=False)
            if duration
            else None
        )
        # Each forwarded command advances its wrapper once. A direct command
        # or another group supersedes this ramp, even during dispatch.
        if self._ramp:
            self._ramp_commands = {
                m: w.command_number + 1 for m, w in self.wrappers.items()
            }
        calls = []
        for m, entity_id in ids.items():
            if not entity_id:
                continue
            if "threshold" in self.mappings.get(m, {}):
                brightness, _ = self.layout.binary(m, now, level)
                if self._ramp:
                    _, crossing = self.layout.binary(m, now, self._ramp)
                    wrapper = self.wrappers[m]
                    if isfinite(crossing) and wrapper.hass and wrapper.available:
                        wrapper.async_set_context(self._context)
                        calls.append(wrapper.async_switch_at(brightness, crossing))
                        continue
            else:
                brightness = self.layout.brightness(m, level)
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
        self.default_transition = data.get(CONF_DEFAULT_TRANSITION, DEFAULT_TRANSITION)
        self.command_number = 0
        self.controller = Controller(hass, data, self._publish)
        self._update_capabilities(hass)

    def _update_capabilities(self, hass: HomeAssistant) -> None:
        self._attr_supported_features = LightEntityFeature.TRANSITION
        self._attr_effect_list = None
        if any(can_fade(hass, m) for m in self.controller.members):
            self._attr_supported_features |= LightEntityFeature.EFFECT
            self._attr_effect_list = [EFFECT_OFF, *SCENES, *hass.data[LIBRARY].effects]
        (
            self._attr_supported_color_modes,
            self._attr_min_color_temp_kelvin,
            self._attr_max_color_temp_kelvin,
        ) = capabilities(hass, self.controller.members)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        controller = self.controller
        self.async_on_remove(
            async_dispatcher_connect(self.hass, LIBRARY, self._effects_changed)
        )
        self._update_capabilities(self.hass)
        scene = None
        if stored := await self.async_get_last_extra_data():
            data = stored.as_dict()
            controller.lamp.restore(data, adaptive=controller.adaptive)
            controller.managed = True
            scene = data.get("scene")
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
        if scene and scene["preset"] in SCENES:
            library = self.hass.data[LIBRARY]
            runs = library.restoring.get(self.platform.config_entry.entry_id)
            group = (scene["key"], scene["preset"], scene["start"])
            if runs is None or (run := runs.get(group)) is None:
                run = Playback(library, {}, scene["key"], 1)
                if runs is not None:
                    runs[group] = run
            run.mappings[controller] = None
            controller.pending_animation = run
            if runs is None:
                await run.async_restore(group)
            return
        await controller.async_refresh()

    @callback
    def _effects_changed(self):
        self._update_capabilities(self.hass)
        self.async_write_ha_state()

    async def async_will_remove_from_hass(self) -> None:
        await self.controller.async_close()
        await super().async_will_remove_from_hass()

    @property
    def extra_restore_state_data(self) -> ExtraStoredData | None:
        if not self.controller.managed:
            return None
        return RestoredExtraData(self.controller.lamp.dump())

    async def _state_changed(self, event: Event[EventStateChangedData]) -> None:
        controller = self.controller
        member = event.data["entity_id"]
        old, new = event.data["old_state"], event.data["new_state"]
        if member == "sun.sun":
            # An active segment already targets its future solar position.
            # Re-anchor at its deadline unless the sun source disappears or returns.
            if not controller.managed or (
                controller.following_sun
                and sun_elevation(old) is not None
                and sun_elevation(new) is not None
            ):
                return
        elif available(old) != available(new):
            controller.forget(member)
            self._update_capabilities(self.hass)
        elif controller.managed:
            # Honor direct HA user control without guessing from device echoes.
            if new is None:
                return
            if not new.context.user_id:
                controller.observe(new)
                return
            controller.yielded.add(member)
            controller.forget(member)
        await controller.async_refresh(replay=member != "sun.sun" and available(new))

    def _publish(self, frame: Frame, context: Context | None) -> None:
        if context is not None:
            self.async_set_context(context)
        controller = self.controller
        modes = self._attr_supported_color_modes or set()
        low, high = self.min_color_temp_kelvin, self.max_color_temp_kelvin
        self._attr_available = any(
            available(self.hass.states.get(member)) for member in controller.members
        )
        self._attr_effect = controller.lamp.scene or EFFECT_OFF
        # HA calculates relative brightness steps from the published level.
        level = (
            controller.lamp.manual_target if frame.owner == "manual" else frame.level
        )
        self._attr_is_on = bool(level)
        self._attr_brightness = max(1, round(level * 255)) if level else 0
        kelvin = (
            frame.color
            if isinstance(frame.color, int)
            and (controller.adaptive or frame.color_owner)
            else None
        )
        if isinstance(frame.color, XY) and ColorMode.HS in modes:
            self._attr_color_mode = ColorMode.HS
            self._attr_hs_color = color_xy_to_hs(frame.color.x, frame.color.y)
        elif isinstance(frame.color, tuple) and ColorMode.HS in modes:
            self._attr_color_mode = ColorMode.HS
            self._attr_hs_color = frame.color
        elif ColorMode.COLOR_TEMP in modes:
            self._attr_color_mode = ColorMode.COLOR_TEMP
            self._attr_color_temp_kelvin = (
                max(low, min(high, kelvin)) if kelvin is not None else None
            )
        elif ColorMode.HS in modes:
            self._attr_color_mode = ColorMode.HS
            self._attr_hs_color = (
                color_temperature_to_hs(kelvin) if kelvin is not None else None
            )
        else:
            self._attr_color_mode = ColorMode.BRIGHTNESS
        self.async_write_ha_state()

    async def async_switch_at(self, brightness: int, crossing: float) -> None:
        """Keep the deadline on this manual request so later commands replace it."""
        controller = self.controller
        self.command_number += 1
        controller.lamp.manual(self.hass.loop.time(), brightness / 255)
        controller.switch_deadline = (controller.lamp.requests["manual"], crossing)
        controller.managed = True
        controller.yielded.clear()
        await controller.async_refresh(self._context)

    async def async_turn_on(self, **kwargs: Any) -> None:
        effect = kwargs.get(Arg.EFFECT)
        if effect is not None and effect != EFFECT_OFF:
            await _select_effect(self, effect)
            return
        level = kwargs[Arg.BRIGHTNESS] / 255 if Arg.BRIGHTNESS in kwargs else None
        color = (
            tuple(hs)
            if (hs := kwargs.get(Arg.HS_COLOR))
            else kwargs.get(Arg.COLOR_TEMP_KELVIN)
        )
        controller = self.controller
        self.command_number += 1
        pending = controller.pending_animation
        if effect is not None or (pending and pending.dashboard):
            controller.pending_animation = None
        if effect == EFFECT_OFF and level is None and color is None:
            # Freeze a running scene at its current brightness.
            kwargs.setdefault(Arg.TRANSITION, 0)
        transition = controller.lamp.manual(
            self.hass.loop.time(),
            level,
            color,
            effect,
            kwargs.get(Arg.TRANSITION, self.default_transition),
        )
        controller.managed = True
        controller.yielded.clear()
        await controller.async_refresh(
            self._context,
            transition=transition,
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.async_turn_on(**kwargs, brightness=0)

    async def async_action(self, call: ServiceCall, now: float) -> None:
        """Handle a keyed request, inhibitor, effect or release from an automation."""
        if call.service == "play" and not self._attr_effect_list:
            return
        controller = self.controller
        pending = controller.pending_animation
        if pending and call.data["key"] == pending.key:
            controller.pending_animation = None
        try:
            controller.lamp.apply(call.service, now, **call.data)
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        controller.managed = controller.managed or any(
            demand.source != "base" for demand in controller.lamp.active(now)
        )
        await controller.async_refresh(call.context, replay=call.service == "play")

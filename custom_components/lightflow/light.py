"""Home Assistant light entity and subscriptions for one virtual lamp."""

from time import time
from typing import Any

from homeassistant.components.light import (
    EFFECT_OFF,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.components.light import LightServiceArgument as Arg
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.restore_state import (
    ExtraStoredData,
    RestoredExtraData,
    RestoreEntity,
)
from homeassistant.util.color import color_temperature_to_hs

from .const import SCENES
from .controller import Controller, sun_elevation
from .engine import Frame
from .output import available, can_fade, capabilities

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[Controller],
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Expose the entry as a regular Home Assistant light."""
    async_add_entities([LightflowLight(hass, entry)])


class LightflowLight(LightEntity, RestoreEntity):
    """Report logical light state independently of physical transition echoes."""

    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry[Controller]) -> None:
        self._attr_unique_id = entry.entry_id
        self._attr_name = entry.title
        self.controller = entry.runtime_data = Controller(
            hass, entry.data, self._publish
        )
        self._update_capabilities(hass)

    def _update_capabilities(self, hass: HomeAssistant) -> None:
        self._attr_supported_features = LightEntityFeature.TRANSITION
        self._attr_effect_list = None
        if any(can_fade(hass, m) for m in self.controller.members):
            self._attr_supported_features |= LightEntityFeature.EFFECT
            self._attr_effect_list = [EFFECT_OFF, *SCENES]
        (
            self._attr_supported_color_modes,
            self._attr_min_color_temp_kelvin,
            self._attr_max_color_temp_kelvin,
        ) = capabilities(hass, self.controller.members)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        controller = self.controller
        if stored := await self.async_get_last_extra_data():
            controller.lamp.restore(
                stored.as_dict(),
                self.hass.loop.time(),
                time(),
                adaptive=controller.adaptive,
            )
            controller.managed = True
        watched = list(controller.members)
        if controller.circadian:
            watched.append("sun.sun")
        self.async_on_remove(
            async_track_state_change_event(self.hass, watched, self._state_changed)
        )
        await controller.async_refresh()

    async def async_will_remove_from_hass(self) -> None:
        await self.controller.async_close()
        await super().async_will_remove_from_hass()

    @property
    def extra_restore_state_data(self) -> ExtraStoredData | None:
        if not self.controller.managed:
            return None
        return RestoredExtraData(
            self.controller.lamp.dump(self.hass.loop.time(), time())
        )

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

    def _publish(self, frame: Frame) -> None:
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
        if isinstance(frame.color, tuple) and ColorMode.HS in modes:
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

    async def async_turn_on(self, **kwargs: Any) -> None:
        effect = kwargs.get(Arg.EFFECT)
        if effect is not None and effect != EFFECT_OFF and effect not in SCENES:
            raise ServiceValidationError(f"Unknown Lightflow effect: {effect}")
        level = kwargs[Arg.BRIGHTNESS] / 255 if Arg.BRIGHTNESS in kwargs else None
        color = (
            tuple(hs)
            if (hs := kwargs.get(Arg.HS_COLOR))
            else kwargs.get(Arg.COLOR_TEMP_KELVIN)
        )
        controller = self.controller
        transition = controller.lamp.manual(
            self.hass.loop.time(), level, color, effect, kwargs.get(Arg.TRANSITION, 0)
        )
        controller.managed = True
        controller.yielded.clear()
        await controller.async_refresh(
            self._context,
            transition=transition,
            replay=effect in SCENES,
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.async_turn_on(**kwargs, brightness=0)

    async def async_action(self, call: ServiceCall, now: float) -> None:
        """Handle a keyed request, inhibitor, effect or release from an automation."""
        if call.service == "play" and not self._attr_effect_list:
            return
        controller = self.controller
        try:
            controller.lamp.apply(call.service, now, **call.data)
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        controller.managed = controller.managed or any(
            demand.source != "base" for demand in controller.lamp.active(now)
        )
        self.async_set_context(call.context)
        await controller.async_refresh(call.context, replay=call.service == "play")

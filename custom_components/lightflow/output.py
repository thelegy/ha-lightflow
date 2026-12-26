"""Read HA capabilities and observations, and dispatch planned hardware commands."""

from collections.abc import Mapping
from math import isfinite
from typing import Any

from homeassistant.components import light
from homeassistant.components.light import ColorMode
from homeassistant.components.light import LightServiceArgument as Arg
from homeassistant.const import (
    ATTR_SUPPORTED_FEATURES,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    Platform,
    TargetKey,
)
from homeassistant.core import Context, HomeAssistant, State
from homeassistant.helpers import entity_registry as er

type Color = int | tuple[float, float] | dict[str, float]


def available(state: State | None) -> bool:
    return state is not None and state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)


def _light_attrs(hass: HomeAssistant, member: str) -> Mapping[str, Any]:
    """Prefer live capabilities and fill gaps for offline members from the registry."""
    if not member.startswith("light."):
        return {}
    state = hass.states.get(member)
    attrs = state.attributes if state else {}
    if light.ATTR_SUPPORTED_COLOR_MODES in attrs and ATTR_SUPPORTED_FEATURES in attrs:
        return attrs
    if entry := er.async_get(hass).async_get(member):
        return {
            ATTR_SUPPORTED_FEATURES: entry.supported_features,
            **(entry.capabilities or {}),
            **attrs,
        }
    return attrs


def is_binary(hass: HomeAssistant, member: str) -> bool:
    """Switches and on/off lights have no brightness channel."""
    attrs = _light_attrs(hass, member)
    return not light.brightness_supported(attrs.get(light.ATTR_SUPPORTED_COLOR_MODES))


def can_fade(hass: HomeAssistant, member: str) -> bool:
    """Only animate dimmers that advertise native transitions."""
    attrs = _light_attrs(hass, member)
    return light.brightness_supported(
        attrs.get(light.ATTR_SUPPORTED_COLOR_MODES)
    ) and bool(
        attrs.get(ATTR_SUPPORTED_FEATURES, 0) & light.LightEntityFeature.TRANSITION
    )


def observed(hass: HomeAssistant, member: str, index: int, mapping) -> dict[str, Any]:
    """Only send whitelisted, JSON-safe fields and a lamp-local member index."""
    state = hass.states.get(member)
    attrs = state.attributes if state else {}
    modes = attrs.get(light.ATTR_SUPPORTED_COLOR_MODES)
    result = {
        "id": str(index),
        "kind": "fade"
        if can_fade(hass, member)
        else "binary"
        if is_binary(hass, member)
        else "dimmer",
        "on": bool(state and state.state == STATE_ON),
        "available": available(state),
        "chromatic": light.color_supported(modes),
        "mapping": mapping,
    }
    if light.color_temp_supported(modes):
        result["kelvin"] = [
            attrs.get(light.ATTR_MIN_COLOR_TEMP_KELVIN, light.DEFAULT_MIN_KELVIN),
            attrs.get(light.ATTR_MAX_COLOR_TEMP_KELVIN, light.DEFAULT_MAX_KELVIN),
        ]
    value = attrs.get("brightness")
    if type(value) in (float, int) and 0 <= value <= 255:
        result["brightness"] = value
    white = attrs.get("color_temp_kelvin")
    hs = attrs.get("hs_color")
    if type(white) in (float, int) and white > 0 and isfinite(white):
        result["color"] = int(white)
    elif (
        isinstance(hs, (list, tuple))
        and len(hs) == 2
        and all(type(n) in (int, float) and isfinite(n) for n in hs)
    ):
        result["color"] = hs
    return result


async def async_send(
    hass: HomeAssistant,
    entity_id: str,
    brightness: int,
    color: Color | None,
    transition: float,
    context: Context,
) -> None:
    """Send only the fields supported by this member, including on turn-off."""
    domain = Platform.SWITCH if entity_id.startswith("switch.") else light.DOMAIN
    data: dict[str, Any] = {TargetKey.ENTITY_ID: entity_id}
    if can_fade(hass, entity_id):
        data[Arg.TRANSITION] = transition
    if brightness and not is_binary(hass, entity_id):
        data[Arg.BRIGHTNESS] = brightness
        if isinstance(color, int):
            data[Arg.COLOR_TEMP_KELVIN] = color
        elif isinstance(color, dict):
            data[Arg.XY_COLOR] = (color["x"], color["y"])
        elif color is not None:
            data[Arg.HS_COLOR] = color
    service = SERVICE_TURN_ON if brightness else SERVICE_TURN_OFF
    await hass.services.async_call(
        domain, service, data, blocking=True, context=context
    )


def capabilities(
    hass: HomeAssistant, members: list[str]
) -> tuple[set[ColorMode], int, int]:
    """Offer the union of capabilities, including bulbs temporarily offline."""
    modes: set[ColorMode] = set()
    lows, highs = [], []
    for member in members:
        attrs = _light_attrs(hass, member)
        supported = attrs.get(light.ATTR_SUPPORTED_COLOR_MODES)
        if light.color_supported(supported):
            modes.add(ColorMode.HS)
        if light.color_temp_supported(supported):
            modes.add(ColorMode.COLOR_TEMP)
            lows.append(
                attrs.get(light.ATTR_MIN_COLOR_TEMP_KELVIN, light.DEFAULT_MIN_KELVIN)
            )
            highs.append(
                attrs.get(light.ATTR_MAX_COLOR_TEMP_KELVIN, light.DEFAULT_MAX_KELVIN)
            )
    return (
        modes or {ColorMode.BRIGHTNESS},
        min(lows, default=light.DEFAULT_MIN_KELVIN),
        max(highs, default=light.DEFAULT_MAX_KELVIN),
    )

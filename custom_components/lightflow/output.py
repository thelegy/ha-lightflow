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


def _light_attrs(
    hass: HomeAssistant, member: str, state: State | None
) -> Mapping[str, Any]:
    """Prefer live capabilities and fill gaps for offline members from the registry."""
    if not member.startswith("light."):
        return {}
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


def _kind(attrs: Mapping[str, Any]) -> str:
    if not light.brightness_supported(attrs.get(light.ATTR_SUPPORTED_COLOR_MODES)):
        return "binary"
    if attrs.get(ATTR_SUPPORTED_FEATURES, 0) & light.LightEntityFeature.TRANSITION:
        return "fade"
    return "dimmer"


def member_kind(hass: HomeAssistant, member: str) -> str:
    return _kind(_light_attrs(hass, member, hass.states.get(member)))


def _observed(state: State | None, kind: str, index: int, mapping) -> dict[str, Any]:
    """Only send whitelisted, JSON-safe fields and a lamp-local member index."""
    attrs = state.attributes if state else {}
    modes = attrs.get(light.ATTR_SUPPORTED_COLOR_MODES)
    result = {
        "id": str(index),
        "kind": kind,
        "on": bool(state and state.state == STATE_ON),
        "available": available(state),
        "chromatic": light.color_supported(modes),
        "xy": ColorMode.XY in (modes or ()),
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
    xy = attrs.get("xy_color")
    hs = attrs.get("hs_color")
    if type(white) in (float, int) and white > 0 and isfinite(white):
        result["color"] = int(white)
    elif (
        result["xy"]
        and isinstance(xy, (list, tuple))
        and len(xy) == 2
        and all(type(n) in (int, float) and isfinite(n) for n in xy)
        and xy[0] >= 0
        and xy[1] > 0
        and sum(xy) <= 1
    ):
        result["color"] = {"x": xy[0], "y": xy[1]}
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
    kind = member_kind(hass, entity_id)
    if kind == "fade":
        data[Arg.TRANSITION] = transition
    if brightness and kind != "binary":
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


def observe(hass: HomeAssistant, members: list[str], mappings):
    """Use registry fallbacks for the dashboard, live color support for commands."""
    outputs = []
    modes: set[ColorMode] = set()
    lows, highs = [], []
    for i, member in enumerate(members):
        state = hass.states.get(member)
        attrs = _light_attrs(hass, member, state)
        outputs.append(_observed(state, _kind(attrs), i, mappings.get(member, {})))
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
        outputs,
        modes or {ColorMode.BRIGHTNESS},
        min(lows, default=light.DEFAULT_MIN_KELVIN),
        max(highs, default=light.DEFAULT_MAX_KELVIN),
    )

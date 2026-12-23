"""Adapt logical targets to each physical light before comparing or sending them."""

from collections.abc import Mapping
from colorsys import hsv_to_rgb, rgb_to_hsv
from typing import Any

from homeassistant.components import light
from homeassistant.components.light import ColorMode
from homeassistant.components.light import LightServiceArgument as Arg
from homeassistant.const import (
    ATTR_SUPPORTED_FEATURES,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    Platform,
    TargetKey,
)
from homeassistant.core import Context, HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from homeassistant.util.color import (
    color_hs_to_xy,
    color_RGB_to_xy,
    color_temperature_to_rgb,
    color_xy_to_hs,
)

from .engine import DEFAULT_WHITE, XY, Color

_REFERENCE_RGB = color_temperature_to_rgb(DEFAULT_WHITE)


def as_xy(color: Color) -> XY:
    if isinstance(color, XY):
        return color
    if isinstance(color, int):
        return XY(*color_RGB_to_xy(*color_temperature_to_rgb(color)))
    return XY(*color_hs_to_xy(*color))


def adjust_color(color: Color, daylight: float, level: float) -> Color:
    """Apply white balance once to the composite target, before bulb limits."""
    white = 2700 + 2300 * daylight
    if isinstance(color, int):
        if color <= 2000:
            return color
        # A reciprocal-temperature offset keeps different base whites distinct.
        shifted = 1 / (1 / color + (1 / white - 1 / DEFAULT_WHITE))
        return round(2000 + max(0, shifted - 2000) * level)

    original = color
    if isinstance(color, XY):
        color = color_xy_to_hs(color.x, color.y)
    hue, saturation = color
    warmth = (1 - level) * (1 - saturation / 100) ** 2
    white -= (white - 2000) * warmth
    if white == DEFAULT_WHITE:
        return original
    rgb = hsv_to_rgb(hue / 360, saturation / 100, 1)
    # Relative RGB gains adjust the tint. Brightness belongs to the layout.
    gains = color_temperature_to_rgb(white)
    balanced = [
        channel * gain / reference
        for channel, gain, reference in zip(rgb, gains, _REFERENCE_RGB, strict=True)
    ]
    h, s, _ = rgb_to_hsv(*balanced)
    return round(h * 360, 3), round(s * 100, 3)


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


def member_color(state: State | None, color: Color | None) -> Color | None:
    """HA converts Kelvin and HS to native color modes, including RGB and XY."""
    if state is None or state.domain != light.DOMAIN or color is None:
        return None
    attrs = state.attributes
    modes = attrs.get(light.ATTR_SUPPORTED_COLOR_MODES)
    if isinstance(color, int) and light.color_temp_supported(modes):
        low = attrs.get(light.ATTR_MIN_COLOR_TEMP_KELVIN, light.DEFAULT_MIN_KELVIN)
        high = attrs.get(light.ATTR_MAX_COLOR_TEMP_KELVIN, light.DEFAULT_MAX_KELVIN)
        return max(low, min(high, color))
    return color if light.color_supported(modes) else None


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
        elif isinstance(color, XY):
            data[Arg.XY_COLOR] = (color.x, color.y)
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

"""Lightflow virtual lamps."""

from itertools import accumulate, pairwise
from math import sumprod
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.typing import ConfigType

from .const import CONF_MAPPINGS, CONF_MEMBERS, CONF_OVERLAP, CONF_WEIGHTS
from .services import async_setup_services

PLATFORMS = [Platform.LIGHT]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register actions once for all lamps."""
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up one independently configured virtual lamp."""
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload the lamp and its subscriptions."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Convert v1's ordered, weighted layout to independent brightness curves."""
    if entry.version != 1:
        return entry.version == 2

    data = dict(entry.data)
    members = data[CONF_MEMBERS]
    ratings = data.pop(CONF_WEIGHTS, {})
    overlap = data.pop(CONF_OVERLAP, 0) / 100
    if len(members) > 1 and overlap < 1:
        weights = [ratings.get(m, 1) for m in members]
        edges = list(accumulate(weights, initial=0.0))
        total = edges[-1]
        ramps = [
            (a * (1 - overlap), b * (1 - overlap) + total * overlap)
            for a, b in pairwise(edges)
        ]
        # V1 measured lamp brightness by total rated output. Between any two
        # ramp edges every member is linear in that coordinate, even with overlap.
        curves: dict[str, list[tuple[float, float]]] = {m: [] for m in members}
        for step in sorted({x for ramp in ramps for x in ramp}):
            levels = [100 * min(1.0, max(0.0, (step - a) / (b - a))) for a, b in ramps]
            percent = min(100.0, sumprod(weights, levels) / total)
            for member, (a, b), value in zip(members, ramps, levels, strict=True):
                if a <= step <= b:
                    curves[member].append((percent, value))
        mappings: dict[str, dict[str, Any]] = {}
        for member, curve in curves.items():
            mappings[member] = {
                "start": curve[0][0],
                "end": curve[-1][0],
                "maximum": 100,
            }
            if len(curve) > 2:
                mappings[member]["points"] = curve[1:-1]
        data[CONF_MAPPINGS] = mappings
    hass.config_entries.async_update_entry(entry, data=data, version=2)
    return True

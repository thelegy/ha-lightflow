"""Explain the current plan without exposing names, entity IDs or custom keys."""

from math import isfinite
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant

from .controller import Controller
from .output import available


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry[Controller | dict[str, Controller]]
) -> dict[str, Any]:
    """Identify members by their position in the setup form."""
    if entry.state is not ConfigEntryState.LOADED:
        return {"state": entry.state.value}
    if isinstance(entry.runtime_data, dict):
        return {
            "wrappers": [_describe(hass, c) for c in entry.runtime_data.values()],
            "composites": len(entry.subentries),
        }
    return _describe(hass, entry.runtime_data)


def _describe(hass: HomeAssistant, controller: Controller):
    lamp = controller.lamp
    now = hass.loop.time()
    frame = controller.frame

    def remaining(deadline: float) -> float | None:
        return round(max(0, deadline - now), 2) if isfinite(deadline) else None

    return {
        "managed": controller.managed,
        "scene": lamp.scene,
        "inhibited_sources": sorted(set().union(*lamp.inhibitors.values())),
        "next_wake_seconds": remaining(controller.next_wake),
        "requests": [
            {
                "source": demand.source,
                "owns_level": bool(frame and frame.owner == key),
                "owns_color": bool(frame and frame.color_owner == key),
                "expires_in_seconds": remaining(demand.until),
            }
            for key, demand in lamp.requests.items()
            if now < demand.until
        ],
        "members": [
            {
                "available": available(hass.states.get(member)),
                "yielded": member in controller.yielded,
                "command_failed": member in controller.faults,
            }
            for member in controller.members
        ],
    }

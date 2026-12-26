"""Explain the current plan without exposing names, entity IDs or custom keys."""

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
    state = controller.state
    if not state:
        return {"managed": False}
    intent, frame = state["intent"], state["frame"]
    now = hass.loop.time()

    def remaining(deadline):
        return round(max(0, deadline - now), 2) if deadline is not None else None

    return {
        "managed": state["managed"],
        "scene": intent["scene"]["effect"] if intent["scene"] else None,
        "inhibited_sources": sorted(
            {source for mask in intent["inhibitors"] for source in mask["sources"]}
        ),
        "next_wake_seconds": remaining(state["wake"]),
        "requests": [
            {
                "source": demand["source"],
                "owns_level": frame["owner"] == demand["key"],
                "owns_color": frame["colorOwner"] == demand["key"],
                "expires_in_seconds": remaining(demand.get("until")),
            }
            for demand in intent["requests"]
            if "until" not in demand or now < demand["until"]
        ],
        "members": [
            {
                "available": available(hass.states.get(member)),
                "yielded": str(i) in state["yielded"],
                "command_failed": str(i) in controller.faults,
            }
            for i, member in enumerate(controller.members)
        ],
    }

"""Display names for hub wrappers and their physical sources."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

from .const import CONF_RAW_NAMES


def source_name(source: er.RegistryEntry, key: str) -> str | None:
    """Return the source's own name without a device prefix or our override."""
    if source.device_id:
        if source.original_name_unprefixed is not None:
            return source.original_name_unprefixed or None
        return source.original_name
    return source.original_name or key.split(".", 1)[1].replace("_", " ")


@callback
def async_sync_raw_names(
    hass: HomeAssistant, entry: ConfigEntry, members: dict[str, str]
) -> dict[str, str | None]:
    """Track our overrides by registry ID, respecting edits and manual resets."""
    registry = er.async_get(hass)
    previous = entry.data.get(CONF_RAW_NAMES, {})
    names = {}
    for key, member in members.items():
        source = registry.async_get(member)
        if source is None:
            continue
        # A null record leaves naming to the user until this source is removed.
        if source.name != previous.get(source.id) or (
            source.id in previous and previous[source.id] is None
        ):
            names[source.id] = None
            continue
        base = source_name(source, key)
        raw = f"{base} Raw" if base else "Raw"
        if source.name != raw:
            registry.async_update_entity(member, name=raw)
        names[source.id] = raw

    for uid, raw in previous.items():
        if (
            uid not in names
            and raw
            and (source := registry.async_get(uid))
            and source.name == raw
        ):
            registry.async_update_entity(source.entity_id, name=None)
    return names
